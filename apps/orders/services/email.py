
import logging
import mimetypes
import uuid
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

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

                        image_cid = (
                            f"product-{uuid.uuid4().hex}@neatdesigns"
                        )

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

        email_items.append({
            "item": item,
            "image_cid": image_cid,
        })

    context = {
        "order": order,
        "email_items": email_items,
    }

    subject = (
        f"Order received: {order.order_number} | Neat Designs"
    )

    text_body = render_to_string(
        "emails/orders/order_confirmation.txt",
        context,
    )

    html_body = render_to_string(
        "emails/orders/order_confirmation.html",
        context,
    )

    email = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[order.customer_email],
    )

    email.attach_alternative(html_body, "text/html")

    for attachment in image_attachments:
        email.attach(attachment)

    email.send(fail_silently=False)

    return True
