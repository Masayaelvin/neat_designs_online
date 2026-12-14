
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.orders.choices import OrderStatus
from apps.orders.models import Order
from apps.notifications.services.notification_service import (
    notify_fulfilment_status,
)


ALLOWED_TRANSITIONS = {
    OrderStatus.PAID: OrderStatus.PROCESSING,
    OrderStatus.PROCESSING: OrderStatus.DISPATCHED,
    OrderStatus.DISPATCHED: OrderStatus.DELIVERED,
}


@transaction.atomic
def transition_order_status(order_id, *, target_status):
    """
    Safely advance an order through the staff fulfilment workflow.

    Payment verification remains responsible for moving an order
    from pending payment to paid.
    """
    try:
        order = Order.objects.select_for_update().get(pk=order_id)
    except Order.DoesNotExist:
        raise ValidationError("The requested order does not exist.")

    expected_target = ALLOWED_TRANSITIONS.get(order.status)

    if expected_target is None:
        raise ValidationError(
            f"An order with status '{order.status}' "
            "cannot enter the fulfilment workflow."
        )

    if target_status != expected_target:
        raise ValidationError(
            f"Invalid transition from '{order.status}' "
            f"to '{target_status}'. "
            f"The next permitted status is '{expected_target}'."
        )

    order.status = target_status
    order.save(update_fields=["status", "updated_at"])
    transaction.on_commit(lambda: notify_fulfilment_status(order))

    return order
