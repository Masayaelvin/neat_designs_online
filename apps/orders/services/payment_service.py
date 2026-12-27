import uuid
import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.conf import settings

from apps.catalogue.models import ProductVariant
from apps.orders.models import OrderItem

from django.urls import reverse
from apps.orders.providers.daraja_provider import (
    DarajaError,
    initiate_stk_push,
    normalize_phone_number,
)

from apps.orders.choices import OrderStatus
from apps.orders.models import Order, Payment
from apps.orders.payment_choices import (
    PaymentMethod,
    PaymentStatus,
)
from apps.notifications.services.notification_service import (
    notify_order_expired,
)

logger = logging.getLogger(__name__)

PAYMENT_WINDOW_MINUTES = 10

ACTIVE_PAYMENT_STATUSES = (
    PaymentStatus.PENDING,
    PaymentStatus.PROCESSING,
)


def initiate_payment(*, order_id, user, method):
    """
    Create a local payment attempt for an eligible customer order.

    Extend the stock reservation to ten minutes from payment initiation.
    This function does not contact a payment provider or confirm payment.
    """
    valid_methods = {
        choice[0] for choice in PaymentMethod.choices
    }

    if method not in valid_methods:
        raise ValidationError("Please select a valid payment method.")

    payment = None
    reservation_expired = False

    with transaction.atomic():
        try:
            order = Order.objects.select_for_update().get(
                pk=order_id,
                customer=user,
            )
        except Order.DoesNotExist as exc:
            raise ValidationError(
                "The requested order could not be found."
            ) from exc

        if order.status != OrderStatus.PENDING_PAYMENT:
            raise ValidationError(
                "This order is not awaiting payment."
            )

        now = timezone.now()

        if (
            order.reservation_expires_at is None
            or order.reservation_expires_at <= now
        ):
            order.status = OrderStatus.EXPIRED
            order.save(update_fields=["status", "updated_at"])
            transaction.on_commit(lambda: notify_order_expired(order))
            reservation_expired = True

        else:
            existing_payment = Payment.objects.filter(
                order=order,
                status__in=ACTIVE_PAYMENT_STATUSES,
            ).exists()

            if existing_payment:
                raise ValidationError(
                    "There is already an active payment attempt "
                    "for this order."
                )

            payment_expires_at = (
                now + timedelta(minutes=PAYMENT_WINDOW_MINUTES)
            )

            order.reservation_expires_at = payment_expires_at
            order.save(
                update_fields=[
                    "reservation_expires_at",
                    "updated_at",
                ]
            )

            payment = Payment.objects.create(
                order=order,
                method=method,
                status=PaymentStatus.PENDING,
                amount=order.total,
                currency=order.currency,
                expires_at=payment_expires_at,
                # prefix ND for Neat Designs to avoid collisions with other providers
                provider_reference=f"ND-{uuid.uuid4().hex}"
            )

    # Raise outside the transaction so the EXPIRED status is committed.
    if reservation_expired:
        raise ValidationError(
            "This order's reservation has expired. "
            "Please place a new order."
        )

    return payment


def start_mpesa_payment(*, order_id, user, phone_number, request):
    """
    Create a local M-Pesa payment attempt and initiate an STK Push.

    An accepted STK Push is not proof of payment. The callback
    must verify the final result before the order is marked paid.
    """
    # Validate and normalize before creating a payment attempt.
    # Validate inputs and callback configuration before creating
    # a payment attempt.
    normalized_phone = normalize_phone_number(phone_number)

    callback_url = (
        settings.DARAJA_CALLBACK_URL.strip()
        or request.build_absolute_uri(
            reverse("orders:daraja_callback")
        )
    )

    if not callback_url.startswith("https://"):
        raise ValidationError(
            "M-Pesa payments require a publicly accessible HTTPS callback URL."
        )

    payment = initiate_payment(
        order_id=order_id,
        user=user,
        method=PaymentMethod.MPESA,
    )

    payment.provider_phone_number = normalized_phone

    try:
        stk_data = initiate_stk_push(
            phone_number=normalized_phone,
            amount=payment.amount,
            account_reference=payment.provider_reference,
            callback_url=callback_url,
        )

    except DarajaError as exc:
        if exc.request_may_have_been_sent:
            # Safaricom may have received the request. Its outcome
            # cannot safely be treated as a definite failure.
            payment.status = PaymentStatus.PROCESSING
            payment.reconciliation_status = "manual_review"
            payment.failure_reason = str(exc)
            payment.provider_metadata = {
                **(payment.provider_metadata or {}),
                "initiation_outcome": "uncertain",
                "error": str(exc),
            }

            payment.save(
                update_fields=[
                    "provider_phone_number",
                    "provider_metadata",
                    "reconciliation_status",
                    "status",
                    "failure_reason",
                    "updated_at",
                ]
            )

            logger.warning(
                "M-Pesa initiation outcome is uncertain for payment %s.",
                payment.pk,
            )

            return {
                "payment": payment,
                "customer_message": (
                    "Your payment request may have been received. "
                    "Please wait while we confirm its status. "
                    "Do not retry yet."
                ),
                "pending_confirmation": True,
            }

        # A definite rejection is safe to retry.
        payment.status = PaymentStatus.FAILED
        payment.failure_reason = str(exc)
        payment.provider_metadata = {
            **(payment.provider_metadata or {}),
            "initiation_outcome": "rejected",
            "error": str(exc),
        }

        payment.save(
            update_fields=[
                "provider_phone_number",
                "provider_metadata",
                "status",
                "failure_reason",
                "updated_at",
            ]
        )

        logger.warning(
            "M-Pesa STK Push rejected for payment %s: %s",
            payment.pk,
            exc,
        )
        raise

    payment.status = PaymentStatus.PROCESSING
    payment.provider_request_id = stk_data["checkout_request_id"]
    payment.reconciliation_status = "pending"
    payment.failure_reason = ""
    payment.provider_metadata = {
        **(payment.provider_metadata or {}),
        "merchant_request_id": stk_data["merchant_request_id"],
        "checkout_request_id": stk_data["checkout_request_id"],
        "customer_message": stk_data["customer_message"],
        "initiation_outcome": "accepted",
    }

    payment.save(
        update_fields=[
            "provider_phone_number",
            "provider_request_id",
            "provider_metadata",
            "reconciliation_status",
            "status",
            "failure_reason",
            "updated_at",
        ]
    )

    return {
        "payment": payment,
        "customer_message": stk_data["customer_message"],
        "pending_confirmation": False,
    }

def process_verified_payment(*, payment, provider_transaction_id):
    """
    Complete a provider-verified payment and safely update the order.

    Provider verification happens before this function is called.
    Duplicate processing cannot deduct stock twice.
    """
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
            provider_transaction_id or ""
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
        variants_by_id = {
            variant.pk: variant for variant in variants
        }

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
            variant.save(
                update_fields=["stock_quantity", "updated_at"]
            )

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


