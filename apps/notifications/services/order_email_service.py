import logging
import mimetypes
import uuid
from email import encoders
from email.mime.base import MIMEBase
from pathlib import Path

from django.core.files.storage import default_storage
from django.template.loader import render_to_string

from apps.notifications.services.email_service import send_email

logger = logging.getLogger(__name__)


def send_order_confirmation_email(order):
    """Send an order confirmation email with inline product images."""

    if not order.customer_email:
        raise ValueError("The order has no customer email address.")

    email_items = []
    image_cids = {}
    image_attachments = []

    for item in order.items.all():
        image_cid = None
        image_path = item.product_image

        if image_path and default_storage.exists(image_path):
            if image_path not in image_cids:
                content_type, _ = mimetypes.guess_type(image_path)

                if content_type and content_type.startswith("image/"):
                    maintype, subtype = content_type.split("/", 1)

                    try:
                        with default_storage.open(image_path, "rb") as image:
                            attachment = MIMEBase(maintype, subtype)
                            attachment.set_payload(image.read())

                        encoders.encode_base64(attachment)

                        image_cid = f"product-{uuid.uuid4().hex}@neatdesigns"

                        attachment.add_header(
                            "Content-ID",
                            f"<{image_cid}>",
                        )
                        attachment.add_header(
                            "Content-Disposition",
                            "inline",
                            filename=Path(image_path).name,
                        )

                        image_attachments.append(attachment)
                        image_cids[image_path] = image_cid

                    except OSError:
                        logger.exception(
                            "Could not read product image %s for order %s",
                            image_path,
                            order.order_number,
                        )

            image_cid = image_cids.get(image_path)

        email_items.append(
            {
                "item": item,
                "image_cid": image_cid,
            }
        )

    context = {
        "order": order,
        "email_items": email_items,
    }

    subject = f"Order received: {order.order_number} | Neat Designs"

    text_body = render_to_string(
        "emails/orders/order_confirmation.txt",
        context,
    )

    html_body = render_to_string(
        "emails/orders/order_confirmation.html",
        context,
    )

    send_email(
        subject=subject,
        recipients=[order.customer_email],
        text_body=text_body,
        html_body=html_body,
        attachments=image_attachments,
    )

    return True


def _send_lifecycle_email(*, order, event_name, subject, text_template, html_template):
    if not order.customer_email:
        raise ValueError("The order has no customer email address.")

    context = {"order": order, "event_name": event_name}
    text_body = render_to_string(text_template, context)
    html_body = render_to_string(html_template, context)

    send_email(
        subject=subject,
        recipients=[order.customer_email],
        text_body=text_body,
        html_body=html_body,
    )
    return True


def send_order_cancelled_email(order):
    return _send_lifecycle_email(
        order=order,
        event_name="cancelled",
        subject=f"Order cancelled: {order.order_number} | Neat Designs",
        text_template="emails/orders/order_cancelled.txt",
        html_template="emails/orders/order_cancelled.html",
    )


def send_order_expired_email(order):
    return _send_lifecycle_email(
        order=order,
        event_name="expired",
        subject=f"Order expired: {order.order_number} | Neat Designs",
        text_template="emails/orders/order_expired.txt",
        html_template="emails/orders/order_expired.html",
    )


def send_fulfilment_email(order):
    status_templates = {
        "processing": (
            "Order processing",
            "emails/orders/order_processing.txt",
            "emails/orders/order_processing.html",
        ),
        "dispatched": (
            "Order dispatched",
            "emails/orders/order_dispatched.txt",
            "emails/orders/order_dispatched.html",
        ),
        "delivered": (
            "Order delivered",
            "emails/orders/order_delivered.txt",
            "emails/orders/order_delivered.html",
        ),
    }
    if order.status not in status_templates:
        raise ValueError("The order is not in a supported fulfilment state.")

    label, text_template, html_template = status_templates[order.status]
    return _send_lifecycle_email(
        order=order,
        event_name=order.status,
        subject=f"{label}: {order.order_number} | Neat Designs",
        text_template=text_template,
        html_template=html_template,
    )
