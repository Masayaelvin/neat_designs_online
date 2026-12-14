from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.template.loader import render_to_string

from apps.notifications.services.order_email_service import (
    send_fulfilment_email,
    send_order_expired_email,
)
from apps.notifications.services.payment_email_service import (
    send_payment_notification,
)
from apps.notifications.services.account_email_service import (
    send_welcome_email,
)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="Neat Designs <hello@neatdesigns.co.ke>",
)
class LifecycleNotificationTests(TestCase):
    def setUp(self):
        self.order = SimpleNamespace(
            customer_email="customer@example.com",
            customer_name="Test Customer",
            order_number="ND-TEST-0001",
            status="processing",
        )

    def test_processing_template_renders(self):
        self.assertTrue(send_fulfilment_email(self.order))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("confirmed", mail.outbox[0].body)
        self.assertIn("processing", mail.outbox[0].subject.lower())

    def test_expiration_template_renders(self):
        self.order.status = "expired"
        self.assertTrue(send_order_expired_email(self.order))
        self.assertIn(self.order.order_number, mail.outbox[0].body)

    def test_dispatched_template_renders(self):
        self.order.status = "dispatched"
        self.assertTrue(send_fulfilment_email(self.order))
        self.assertIn("dispatched", mail.outbox[0].body.lower())

    def test_delivered_template_renders(self):
        self.order.status = "delivered"
        self.assertTrue(send_fulfilment_email(self.order))
        self.assertIn("delivered", mail.outbox[0].body.lower())


class DisabledPaymentNotificationTests(SimpleTestCase):
    def test_payment_notifications_are_disabled_by_default(self):
        order = SimpleNamespace(
            customer_email="customer@example.com",
            order_number="ND-TEST-0001",
        )
        payment = SimpleNamespace(
            amount=Decimal("1500.00"),
            status="successful",
        )

        result = send_payment_notification(
            order=order,
            payment=payment,
            event_name="successful",
        )

        self.assertFalse(result)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    @patch(
        "apps.notifications.services.payment_email_service."
        "PAYMENT_NOTIFICATIONS_ENABLED",
        True,
    )
    def test_payment_template_can_render_when_explicitly_enabled(self):
        order = SimpleNamespace(
            customer_email="customer@example.com",
            order_number="ND-TEST-0001",
        )
        payment = SimpleNamespace(status="successful")

        result = send_payment_notification(
            order=order,
            payment=payment,
            event_name="successful",
        )

        self.assertTrue(result)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("successful", mail.outbox[0].subject.lower())


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class AccountNotificationTests(TestCase):
    def test_welcome_email_template_renders(self):
        user = SimpleNamespace(email="customer@example.com")

        self.assertTrue(send_welcome_email(user))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Welcome", mail.outbox[0].subject)

    def test_allauth_email_templates_render_from_notifications_app(self):
        text_body = render_to_string(
            "account/email/password_reset_key_message.txt",
            {"password_reset_url": "https://example.com/reset"},
        )
        html_body = render_to_string(
            "account/email/password_reset_key_message.html",
            {"password_reset_url": "https://example.com/reset"},
        )

        self.assertIn("https://example.com/reset", text_body)
        self.assertIn("https://example.com/reset", html_body)
        self.assertIn("NEAT DESIGNS", html_body)
