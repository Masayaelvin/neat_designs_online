import logging

from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.orders.payment_choices import PaymentMethod, PaymentStatus
from apps.orders.providers.paystack_provider import (
    PaystackError,
    initialize_transaction,
    verify_transaction,
)
from apps.orders.services.payment_service import initiate_payment

from apps.orders.models import Payment
from apps.orders.services.payment_service import (
    initiate_payment,
    process_verified_payment,
)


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
    Verify a Paystack transaction and delegate payment completion
    to the shared payment service.
    """
    try:
        payment = Payment.objects.get(
            provider_reference=reference,
        )
    except Payment.DoesNotExist as exc:
        raise ValidationError(
            "Payment reference was not found."
        ) from exc

    verified_data = verify_transaction(reference=reference)
    _validate_verified_transaction(payment, verified_data)

    return process_verified_payment(
        payment=payment,
        provider_transaction_id=verified_data.get("id", ""),
    )
