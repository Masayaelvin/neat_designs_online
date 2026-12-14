import uuid
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.orders.choices import OrderStatus
from apps.orders.models import Order, Payment
from apps.orders.payment_choices import (
    PaymentMethod,
    PaymentStatus,
)
from apps.notifications.services.notification_service import (
    notify_order_expired,
)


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
