
import logging

from apps.notifications.services.order_email_service import (
    send_order_confirmation_email,
    send_order_cancelled_email,
    send_order_expired_email,
    send_fulfilment_email,
)

logger = logging.getLogger(__name__)


def send_account_notification(send_function, user, event_name):
    """Centralized, non-blocking account notification delivery."""
    try:
        send_function(user)
    except Exception:
        logger.exception(
            "Failed to send %s account email for %s",
            event_name,
            getattr(user, "email", "unknown"),
        )
        return False
    return True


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


def notify_order_cancelled(order):
    """Send an order-cancelled notification after cancellation succeeds."""
    try:
        send_order_cancelled_email(order)
    except Exception:
        logger.exception(
            "Failed to send cancellation email for order %s",
            getattr(order, "order_number", "unknown"),
        )
        return False
    return True


def notify_order_expired(order):
    """Send an expiration notification after an order actually expires."""
    try:
        send_order_expired_email(order)
    except Exception:
        logger.exception(
            "Failed to send expiration email for order %s",
            getattr(order, "order_number", "unknown"),
        )
        return False
    return True


def notify_fulfilment_status(order):
    """Send a notification for a valid fulfilment status transition."""
    try:
        send_fulfilment_email(order)
    except Exception:
        logger.exception(
            "Failed to send fulfilment email for order %s",
            getattr(order, "order_number", "unknown"),
        )
        return False
    return True
