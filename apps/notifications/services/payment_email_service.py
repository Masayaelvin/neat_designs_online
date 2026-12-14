from django.template.loader import render_to_string

from apps.notifications.services.email_service import send_email


PAYMENT_NOTIFICATIONS_ENABLED = False


def send_payment_notification(*, order, payment, event_name):
    """
    Render and send a payment notification explicitly.

    Sending is deliberately disabled until a caller opts in. This function
    does not hook into Paystack verification or webhook processing.
    """
    if not PAYMENT_NOTIFICATIONS_ENABLED:
        return False

    templates = {
        "successful": ("Payment successful", "payment_successful"),
        "failed": ("Payment failed", "payment_failed"),
        "under_review": ("Payment under review", "payment_under_review"),
        "refunded": ("Payment refunded", "payment_refunded"),
    }
    if event_name not in templates:
        raise ValueError("Unsupported payment notification event.")
    if not order.customer_email:
        raise ValueError("The order has no customer email address.")

    label, template_name = templates[event_name]
    context = {"order": order, "payment": payment}
    text_body = render_to_string(
        f"emails/payments/{template_name}.txt",
        context,
    )
    html_body = render_to_string(
        f"emails/payments/{template_name}.html",
        context,
    )
    send_email(
        subject=f"{label}: {order.order_number} | Neat Designs",
        recipients=[order.customer_email],
        text_body=text_body,
        html_body=html_body,
    )
    return True
