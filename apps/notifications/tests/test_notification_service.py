from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.notifications.services.notification_service import (
    notify_order_received,
)


class OrderNotificationServiceTests(SimpleTestCase):

    @patch(
        "apps.notifications.services.notification_service."
        "send_order_confirmation_email"
    )
    def test_returns_true_when_email_succeeds(self, mock_send):
        order = SimpleNamespace(order_number="ND-20261212-12345678")

        result = notify_order_received(order)

        self.assertTrue(result)
        mock_send.assert_called_once_with(order)

    @patch(
        "apps.notifications.services.notification_service."
        "send_order_confirmation_email"
    )
    def test_returns_false_when_email_fails(self, mock_send):
        order = SimpleNamespace(order_number="ND-20261212-12345678")
        mock_send.side_effect = RuntimeError("Email provider unavailable")

        result = notify_order_received(order)

        self.assertFalse(result)
        mock_send.assert_called_once_with(order)

    @patch(
        "apps.notifications.services.notification_service."
        "send_order_confirmation_email"
    )
    def test_does_not_propagate_email_failure(self, mock_send):
        order = SimpleNamespace(order_number="ND-20261212-12345678")
        mock_send.side_effect = Exception("Unexpected email error")

        try:
            result = notify_order_received(order)
        except Exception:
            self.fail("Email failure should not propagate to checkout.")

        self.assertFalse(result)
