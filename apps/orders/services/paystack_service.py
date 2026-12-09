import logging

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.catalogue.models import ProductVariant
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, OrderItem, Payment
from apps.orders.payment_choices import PaymentMethod, PaymentStatus
from apps.orders.providers.paystack_provider import (
    PaystackError,
    initialize_transaction,
    verify_transaction,
)
from apps.orders.services.payment_service import initiate_payment


logger = logging.getLogger(__name__)


def start_card_payment(*, order_id, user, request):
    """
    Create a local card payment attempt and initialize Paystack checkout.

    The local payment reference is saved before contacting Paystack.
    """
    payment = initiate_payment(
        order_id=order_id,
        user=user,
        method=PaymentMethod.CARD,
    )

    callback_url = request.build_absolute_uri(
        reverse("orders:paystack_callback")
    )

    try:
        transaction_data = initialize_transaction(
            email=payment.order.customer_email,
            amount=payment.amount,
            currency=payment.currency,
            reference=payment.provider_reference,
            callback_url=callback_url,
        )

    except PaystackError:
        logger.exception(
            "Paystack initialization failed for payment %s",
            payment.pk,
        )
        raise

    return {
        "payment": payment,
        "authorization_url": transaction_data["authorization_url"],
    }


def _validate_verified_transaction(payment, data):
    if data.get("reference") != payment.provider_reference:
        raise ValidationError("Payment reference does not match.")

    if data.get("status") != "success":
        raise ValidationError("Paystack has not confirmed successful payment.")

    if data.get("currency") != payment.currency:
        raise ValidationError("Payment currency does not match.")

    try:
        verified_amount = int(data["amount"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValidationError("Invalid verified payment amount.") from exc

    expected_amount = int(payment.amount * 100)
    if verified_amount != expected_amount:
        raise ValidationError("Payment amount does not match the order.")


def verify_and_process_payment(*, reference):
    """
    Verify a Paystack transaction and safely process its local payment.

    Physical stock is deducted only after successful verification.
    Duplicate callbacks cannot deduct stock twice.
    """
    try:
        payment = Payment.objects.select_related("order").get(
            provider_reference=reference,
        )
    except Payment.DoesNotExist as exc:
        raise ValidationError("Payment reference was not found.") from exc

    verified_data = verify_transaction(reference=reference)
    _validate_verified_transaction(payment, verified_data)

    with transaction.atomic():
        order = Order.objects.select_for_update().get(
            pk=payment.order_id
        )
        payment = Payment.objects.select_for_update().get(
            pk=payment.pk
        )

        if payment.status == PaymentStatus.SUCCESSFUL:
            return payment

        payment.status = PaymentStatus.SUCCESSFUL
        payment.provider_transaction_id = str(
            verified_data.get("id", "")
        )
        payment.failure_reason = ""
        payment.save(
            update_fields=[
                "status",
                "provider_transaction_id",
                "failure_reason",
                "updated_at",
            ]
        )

        if order.status == OrderStatus.PAID:
            logger.warning(
                "Additional successful payment %s for already-paid order %s",
                payment.pk,
                order.order_number,
            )
            return payment

        if (
            order.status != OrderStatus.PENDING_PAYMENT
            or order.reservation_expires_at is None
            or order.reservation_expires_at <= timezone.now()
        ):
            order.status = OrderStatus.PAYMENT_REVIEW
            order.save(update_fields=["status", "updated_at"])
            return payment

        order_items = list(
            OrderItem.objects.filter(order=order).order_by("pk")
        )
        variant_ids = sorted({
            item.variant_id
            for item in order_items
            if item.variant_id is not None
        })
        variants = list(
            ProductVariant.objects.select_for_update()
            .filter(pk__in=variant_ids)
            .order_by("pk")
        )
        variants_by_id = {variant.pk: variant for variant in variants}

        stock_is_available = bool(order_items)
        for item in order_items:
            variant = variants_by_id.get(item.variant_id)
            if variant is None or variant.stock_quantity < item.quantity:
                stock_is_available = False
                break

        if not stock_is_available:
            order.status = OrderStatus.PAYMENT_REVIEW
            order.save(update_fields=["status", "updated_at"])
            return payment

        for item in order_items:
            variant = variants_by_id[item.variant_id]
            variant.stock_quantity -= item.quantity
            variant.save(update_fields=["stock_quantity", "updated_at"])

        order.status = OrderStatus.PAID
        order.reservation_expires_at = None
        order.save(
            update_fields=[
                "status",
                "reservation_expires_at",
                "updated_at",
            ]
        )

    return payment