
from decimal import Decimal
from unittest.mock import Mock, patch

import hashlib
import hmac

from django.conf import settings

from apps.orders.providers.paystack_provider import verify_webhook_signature

from django.test import SimpleTestCase, override_settings, TestCase

from apps.orders.providers.paystack_provider import (
    PaystackError,
    _to_smallest_currency_unit,
    initialize_transaction,
)

from apps.orders.providers.paystack_provider import (
    PaystackError,
    _to_smallest_currency_unit,
    initialize_transaction,
    verify_transaction,
)




@override_settings(
    PAYSTACK_SECRET_KEY="sk_test_example",
    PAYSTACK_BASE_URL="https://api.paystack.co",
)
class PaystackProviderTests(SimpleTestCase):

    def setUp(self):
        self.transaction_data = {
            "status": True,
            "message": "Authorization URL created",
            "data": {
                "authorization_url": (
                    "https://checkout.paystack.com/example"
                ),
                "access_code": "example_access_code",
                "reference": "ND-TEST-REFERENCE",
            },
        }

        self.request_data = {
            "email": "customer@example.com",
            "amount": Decimal("1250.50"),
            "currency": "KES",
            "reference": "ND-TEST-REFERENCE",
            "callback_url": "https://example.com/checkout/callback/",
        }

    def test_converts_amount_to_smallest_currency_unit(self):
        amount = _to_smallest_currency_unit(Decimal("1250.50"))

        self.assertEqual(amount, 125050)

    def test_rejects_invalid_amount(self):
        invalid_amounts = [
            Decimal("0"),
            Decimal("-100"),
            Decimal("10.555"),
            "invalid",
        ]

        for amount in invalid_amounts:
            with self.subTest(amount=amount):
                with self.assertRaises(PaystackError):
                    _to_smallest_currency_unit(amount)

    @patch("apps.orders.providers.paystack_provider.requests.post")
    def test_initializes_transaction_successfully(self, mock_post):
        response = Mock()
        response.json.return_value = self.transaction_data
        response.raise_for_status.return_value = None
        mock_post.return_value = response

        result = initialize_transaction(**self.request_data)

        self.assertEqual(
            result["authorization_url"],
            "https://checkout.paystack.com/example",
        )
        self.assertEqual(
            result["access_code"],
            "example_access_code",
        )
        self.assertEqual(
            result["reference"],
            "ND-TEST-REFERENCE",
        )

        mock_post.assert_called_once()

        args, kwargs = mock_post.call_args

        self.assertEqual(
            args[0],
            "https://api.paystack.co/transaction/initialize",
        )
        self.assertEqual(
            kwargs["json"]["amount"],
            125050,
        )
        self.assertEqual(
            kwargs["json"]["channels"],
            ["card"],
        )
        self.assertEqual(
            kwargs["headers"]["Authorization"],
            "Bearer sk_test_example",
        )

    @patch("apps.orders.providers.paystack_provider.requests.post")
    def test_rejects_invalid_amount_before_api_request(self, mock_post):
        request_data = {
            **self.request_data,
            "amount": Decimal("0"),
        }

        with self.assertRaises(PaystackError):
            initialize_transaction(**request_data)

        mock_post.assert_not_called()

    @patch("apps.orders.providers.paystack_provider.requests.post")
    def test_handles_paystack_api_error(self, mock_post):
        response = Mock()
        response.json.return_value = {
            "status": False,
            "message": "Invalid transaction amount",
        }
        response.raise_for_status.return_value = None
        mock_post.return_value = response

        with self.assertRaisesMessage(
            PaystackError,
            "Invalid transaction amount",
        ):
            initialize_transaction(**self.request_data)

    @patch("apps.orders.providers.paystack_provider.requests.post")
    def test_handles_network_error(self, mock_post):
        import requests

        mock_post.side_effect = requests.Timeout()

        with self.assertRaisesMessage(
            PaystackError,
            "Could not connect to Paystack. Please try again.",
        ):
            initialize_transaction(**self.request_data)



@override_settings(
    PAYSTACK_SECRET_KEY="sk_test_example",
    PAYSTACK_BASE_URL="https://api.paystack.co",
)
class PaystackVerificationTests(SimpleTestCase):

    def setUp(self):
        self.reference = "ND-TEST-REFERENCE"

        self.transaction_data = {
            "status": True,
            "message": "Verification successful",
            "data": {
                "reference": self.reference,
                "status": "success",
                "amount": 125050,
                "currency": "KES",
            },
        }

    @patch("apps.orders.providers.paystack_provider.requests.get")
    def test_verifies_transaction_successfully(self, mock_get):
        response = Mock()
        response.json.return_value = self.transaction_data
        response.raise_for_status.return_value = None
        mock_get.return_value = response

        result = verify_transaction(reference=self.reference)

        self.assertEqual(
            result["reference"],
            self.reference,
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["amount"], 125050)
        self.assertEqual(result["currency"], "KES")

        mock_get.assert_called_once()

        args, kwargs = mock_get.call_args

        self.assertEqual(
            args[0],
            "https://api.paystack.co/transaction/verify/"
            "ND-TEST-REFERENCE",
        )
        self.assertEqual(
            kwargs["headers"]["Authorization"],
            "Bearer sk_test_example",
        )

    @patch("apps.orders.providers.paystack_provider.requests.get")
    def test_handles_failed_verification(self, mock_get):
        response = Mock()
        response.json.return_value = {
            "status": False,
            "message": "Transaction not found",
        }
        response.raise_for_status.return_value = None
        mock_get.return_value = response

        with self.assertRaisesMessage(
            PaystackError,
            "Transaction not found",
        ):
            verify_transaction(reference=self.reference)

    @patch("apps.orders.providers.paystack_provider.requests.get")
    def test_handles_network_error(self, mock_get):
        import requests

        mock_get.side_effect = requests.Timeout()

        with self.assertRaisesMessage(
            PaystackError,
            "Could not verify the transaction with Paystack.",
        ):
            verify_transaction(reference=self.reference)

    @patch("apps.orders.providers.paystack_provider.requests.get")
    def test_rejects_missing_reference(self, mock_get):
        with self.assertRaisesMessage(
            PaystackError,
            "A transaction reference is required.",
        ):
            verify_transaction(reference="")

        mock_get.assert_not_called()

class PaystackWebhookSignatureTests(TestCase):

    def test_valid_webhook_signature_is_accepted(self):
        payload = b'{"event":"charge.success"}'

        expected_signature = hmac.new(
            settings.PAYSTACK_SECRET_KEY.encode("utf-8"),
            payload,
            hashlib.sha512,
        ).hexdigest()

        self.assertTrue(
            verify_webhook_signature(
                payload=payload,
                signature=expected_signature,
            )
        )

    def test_invalid_webhook_signature_is_rejected(self):
        payload = b'{"event":"charge.success"}'

        self.assertFalse(
            verify_webhook_signature(
                payload=payload,
                signature="invalid-signature",
            )
        )

    def test_missing_webhook_signature_is_rejected(self):
        payload = b'{"event":"charge.success"}'

        self.assertFalse(
            verify_webhook_signature(
                payload=payload,
                signature="",
            )
        )