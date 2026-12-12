
import logging

from apps.notifications.services.order_email_service import (
    send_order_confirmation_email,
)

logger = logging.getLogger(__name__)


def notify_order_received(order):
    """
    Send an order-received notification.

    Email delivery failures must not interrupt order creation.
    """
    try:
        send_order_confirmation_email(order)
    except Exception:
        logger.exception(
            "Failed to send confirmation email for order %s",
            order.order_number,
        )
        return False

    return True
