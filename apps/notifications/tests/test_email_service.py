from decimal import Decimal
from types import SimpleNamespace

from django.core import mail
from django.test import TestCase, override_settings

from apps.delivery.choices import DeliveryMethod
from apps.orders.models import Order

from apps.notifications.services.order_email_service import (
    send_order_confirmation_email,
)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="Neat Designs <hello@neatdesigns.co.ke>",
)
class OrderConfirmationEmailTests(TestCase):

    def setUp(self):
        self.order = Order.objects.create(
            customer_name="Test Customer",
            customer_email="customer@example.com",
            customer_phone="+254712345678",
            delivery_method=DeliveryMethod.SHOP_COLLECTION,
            subtotal=Decimal("1800.00"),
            total=Decimal("1800.00"),
        )

        self.order.items.create(
            product_name="Classic Ladies Handbag",
            product_brand="Neat Designs",
            sku="ND-BAG-001",
            quantity=1,
            unit_price=Decimal("1800.00"),
            line_total=Decimal("1800.00"),
        )

    def test_sends_confirmation_email_to_customer(self):
        result = send_order_confirmation_email(self.order)

        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)

        email = mail.outbox[0]

        self.assertEqual(
            email.to,
            ["customer@example.com"],
        )
        self.assertEqual(
            email.from_email,
            "Neat Designs <hello@neatdesigns.co.ke>",
        )
        self.assertIn(self.order.order_number, email.subject)

    def test_includes_plain_text_and_html_alternatives(self):
        send_order_confirmation_email(self.order)

        email = mail.outbox[0]

        self.assertTrue(email.body)
        self.assertEqual(len(email.alternatives), 1)

        html_body, content_type = email.alternatives[0]

        self.assertEqual(content_type, "text/html")
        self.assertTrue(html_body)

    def test_rejects_order_without_customer_email(self):
        order_without_email = SimpleNamespace(
            customer_email="",
        )

        with self.assertRaisesMessage(
            ValueError,
            "The order has no customer email address.",
        ):
            send_order_confirmation_email(order_without_email)

        self.assertEqual(len(mail.outbox), 0)
