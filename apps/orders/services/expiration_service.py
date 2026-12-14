
from django.db import transaction
from django.utils import timezone

from apps.orders.choices import OrderStatus
from apps.orders.models import Order, Payment
from apps.orders.payment_choices import PaymentStatus
from apps.notifications.services.notification_service import (
    notify_order_expired,
)


ACTIVE_PAYMENT_STATUSES = (
    PaymentStatus.PENDING,
    PaymentStatus.PROCESSING,
)


@transaction.atomic
def expire_order(order_id, *, now=None):
    """
    Expire an unpaid order after its stock reservation has elapsed.

    Any active payment attempts associated with the order are also
    expired. Returns True if the order was expired, otherwise False.
    """
    now = now or timezone.now()

    try:
        order = Order.objects.select_for_update().get(
            pk=order_id,
        )
    except Order.DoesNotExist:
        return False

    if order.status != OrderStatus.PENDING_PAYMENT:
        return False

    if (
        order.reservation_expires_at is None
        or order.reservation_expires_at > now
    ):
        return False

    active_payments = list(
        Payment.objects.select_for_update().filter(
            order=order,
            status__in=ACTIVE_PAYMENT_STATUSES,
        )
    )

    # Protect against inconsistent deadlines. Never expire an order
    # while an associated payment attempt still has time remaining.
    future_expiries = [
        payment.expires_at
        for payment in active_payments
        if (
            payment.expires_at is not None
            and payment.expires_at > now
        )
    ]

    if future_expiries:
        order.reservation_expires_at = max(future_expiries)
        order.save(
            update_fields=[
                "reservation_expires_at",
                "updated_at",
            ]
        )
        return False

    for payment in active_payments:
        payment.status = PaymentStatus.EXPIRED
        payment.save(
            update_fields=["status", "updated_at"]
        )

    order.status = OrderStatus.EXPIRED
    order.save(update_fields=["status", "updated_at"])
    transaction.on_commit(lambda: notify_order_expired(order))

    return True


@transaction.atomic
def expire_pending_orders(*, now=None, batch_size=100):
    """
    Expire a batch of unpaid orders with elapsed reservations.

    Returns the number of orders expired.
    """
    now = now or timezone.now()

    expired_count = 0

    expired_order_ids = list(
        Order.objects.select_for_update()
        .filter(
            status=OrderStatus.PENDING_PAYMENT,
            reservation_expires_at__lte=now,
        )
        .order_by("reservation_expires_at")
        .values_list("pk", flat=True)[:batch_size]
    )

    for order_id in expired_order_ids:
        if expire_order(order_id, now=now):
            expired_count += 1

    return expired_count
