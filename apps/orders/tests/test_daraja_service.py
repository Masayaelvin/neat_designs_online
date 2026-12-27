from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch
import json

from django.utils import timezone
from django.urls import reverse
from django.test import Client
from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.cart.models import Cart, CartItem
from apps.catalogue.models import Product, ProductVariant
from apps.customers.models import Address
from apps.delivery.choices import DeliveryMethod
from apps.orders.choices import OrderStatus
from apps.orders.models import Payment
from apps.orders.payment_choices import PaymentMethod, PaymentStatus
from apps.orders.services import create_order_from_cart
from apps.orders.services.daraja_service import (
    DARAJA_QUERY_MAX_ATTEMPTS,
    _claim_daraja_query,
    _clear_daraja_query_lease,
    _defer_daraja_query,
    _parse_daraja_query_timestamp,
    process_daraja_callback,
)
from apps.orders.services.payment_service import initiate_payment
from apps.orders.providers.daraja_provider import DarajaError

User = get_user_model()


class DarajaCallbackReconciliationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="daraja-customer@example.com",
            password="TestPassword123!",
        )

        self.profile = self.user.customer_profile

        self.address = Address.objects.create(
            customer=self.profile,
            recipient_name="Daraja Customer",
            recipient_phone="+254712345678",
            county="Kiambu",
            town="Ruiru",
            estate="Gwa Kairo",
        )

        self.product = Product.objects.create(
            name="Daraja Test Handbag",
            brand="Neat Designs",
            base_price=Decimal("1500.00"),
            status=Product.Status.ACTIVE,
        )

        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="ND-DARAJA-001",
            price_override=Decimal("1800.00"),
            stock_quantity=10,
            is_active=True,
        )

        self.cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=self.cart,
            variant=self.variant,
            quantity=2,
            unit_price=Decimal("1500.00"),
        )

        self.order = create_order_from_cart(
            user=self.user,
            address_id=self.address.pk,
            delivery_method=DeliveryMethod.SHOP_COLLECTION,
        )

        self.payment = initiate_payment(
            order_id=self.order.pk,
            user=self.user,
            method=PaymentMethod.MPESA,
        )

        self.checkout_request_id = "ws_CO_TEST_123456"
        self.merchant_request_id = "29115-123456-1"

        self.payment.status = PaymentStatus.PROCESSING
        self.payment.provider_request_id = self.checkout_request_id
        self.payment.provider_phone_number = "254712345678"
        self.payment.provider_metadata = {
            "merchant_request_id": self.merchant_request_id,
            "checkout_request_id": self.checkout_request_id,
        }
        self.payment.save()

    def callback_payload(
        self,
        result_code=0,
        amount=None,
        phone="254712345678",
        receipt="TESTRECEIPT123",
        merchant_request_id=None,
    ):
        if amount is None:
            amount = int(self.payment.amount)
        elif isinstance(amount, Decimal):
            amount = float(amount)

        if merchant_request_id is None:
            merchant_request_id = self.merchant_request_id

        items = [
            {"Name": "MpesaReceiptNumber", "Value": receipt},
            {"Name": "Amount", "Value": amount},
            {"Name": "PhoneNumber", "Value": phone},
        ]

        return {
            "Body": {
                "stkCallback": {
                    "MerchantRequestID": merchant_request_id,
                    "CheckoutRequestID": self.checkout_request_id,
                    "ResultCode": result_code,
                    "ResultDesc": (
                        "The service request is successful"
                        if str(result_code) == "0"
                        else "The request was cancelled"
                    ),
                    "CallbackMetadata": {"Item": items},
                }
            }
        }

    def successful_query_result(self):
        return {
            "merchant_request_id": self.merchant_request_id,
            "checkout_request_id": self.checkout_request_id,
            "result_code": 0,
            "result_description": "The service request is successful",
            "raw_response": {"ResultCode": 0},
        }

    def set_query_control(self, **control):
        metadata = dict(self.payment.provider_metadata or {})
        metadata["daraja_query_control"] = control
        self.payment.provider_metadata = metadata
        self.payment.save(update_fields=["provider_metadata"])

    def test_claim_generates_unique_stored_lease_tokens(self):
        first = _claim_daraja_query(self.payment.pk)
        self.assertEqual(first["status"], "claimed")

        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        first_token = first["token"]
        self.assertEqual(control["lease_token"], first_token)

        metadata = dict(self.payment.provider_metadata or {})
        control = dict(metadata["daraja_query_control"])
        control["lease_until"] = (
            timezone.now() - timedelta(seconds=1)
        ).isoformat()
        control["next_allowed_at"] = None
        metadata["daraja_query_control"] = control
        self.payment.provider_metadata = metadata
        self.payment.save(update_fields=["provider_metadata"])

        second = _claim_daraja_query(self.payment.pk)
        self.assertEqual(second["status"], "claimed")
        self.assertNotEqual(first_token, second["token"])

        self.payment.refresh_from_db()
        self.assertEqual(
            self.payment.provider_metadata["daraja_query_control"]["lease_token"],
            second["token"],
        )

    def test_valid_owner_can_defer_and_finalize(self):
        claim = _claim_daraja_query(self.payment.pk)
        token = claim["token"]

        self.assertEqual(
            _defer_daraja_query(self.payment.pk, token, "test_defer"),
            "deferred",
        )
        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertIsNone(control["lease_token"])
        self.assertIsNone(control["lease_until"])
        self.assertIsNotNone(control["next_allowed_at"])

        metadata = dict(self.payment.provider_metadata or {})
        control = dict(metadata["daraja_query_control"])
        control["next_allowed_at"] = None
        metadata["daraja_query_control"] = control
        self.payment.provider_metadata = metadata
        self.payment.save(update_fields=["provider_metadata"])

        claim = _claim_daraja_query(self.payment.pk)
        token = claim["token"]
        self.assertEqual(
            _clear_daraja_query_lease(
                self.payment.pk, token, "test_final"
            ),
            "finalized",
        )
        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertEqual(control["state"], "final")
        self.assertIsNone(control["lease_token"])

    def test_stale_owner_cannot_defer_or_finalize_newer_lease(self):
        old_claim = _claim_daraja_query(self.payment.pk)
        old_token = old_claim["token"]

        self.payment.refresh_from_db()
        metadata = dict(self.payment.provider_metadata or {})
        control = dict(metadata["daraja_query_control"])
        control["lease_token"] = "newer-token"
        control["lease_until"] = (
            timezone.now() + timedelta(seconds=60)
        ).isoformat()
        control["state"] = "querying"
        metadata["daraja_query_control"] = control
        self.payment.provider_metadata = metadata
        self.payment.save(update_fields=["provider_metadata"])

        self.assertEqual(
            _defer_daraja_query(
                self.payment.pk, old_token, "stale_defer"
            ),
            "ownership_lost",
        )
        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertEqual(control["lease_token"], "newer-token")
        self.assertEqual(control["state"], "querying")

        self.assertEqual(
            _clear_daraja_query_lease(
                self.payment.pk, old_token, "stale_final"
            ),
            "ownership_lost",
        )
        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertEqual(control["lease_token"], "newer-token")
        self.assertEqual(control["state"], "querying")

    @patch("apps.orders.services.daraja_service.process_verified_payment")
    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_stale_successful_query_does_not_process_payment(
        self, mock_query, mock_process
    ):
        def become_stale(*args, **kwargs):
            self.payment.refresh_from_db()
            metadata = dict(self.payment.provider_metadata or {})
            control = dict(metadata["daraja_query_control"])
            control["lease_token"] = "newer-token"
            metadata["daraja_query_control"] = control
            self.payment.provider_metadata = metadata
            self.payment.save(update_fields=["provider_metadata"])
            return self.successful_query_result()

        mock_query.side_effect = become_stale

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "pending")
        mock_process.assert_not_called()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_stale_failed_query_does_not_fail_payment(self, mock_query):
        def become_stale(*args, **kwargs):
            self.payment.refresh_from_db()
            metadata = dict(self.payment.provider_metadata or {})
            control = dict(metadata["daraja_query_control"])
            control["lease_token"] = "newer-token"
            metadata["daraja_query_control"] = control
            self.payment.provider_metadata = metadata
            self.payment.save(update_fields=["provider_metadata"])
            return {
                **self.successful_query_result(),
                "result_code": 1032,
                "result_description": "Request cancelled",
            }

        mock_query.side_effect = become_stale

        result = process_daraja_callback(
            self.callback_payload(result_code=1032)
        )

        self.assertEqual(result, "pending")
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_duplicate_callback_during_active_lease_does_not_query(
        self, mock_query
    ):
        now = timezone.now()
        self.set_query_control(
            attempts=1,
            state="querying",
            lease_until=(now + timedelta(seconds=60)).isoformat(),
        )

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "pending")
        mock_query.assert_not_called()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_invalid_query_control_timestamps_do_not_crash_claim(
        self, mock_query
    ):
        self.set_query_control(
            attempts=0,
            state="waiting",
            lease_until="not-a-timestamp",
            next_allowed_at="",
        )
        mock_query.return_value = self.successful_query_result()

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "successful")
        mock_query.assert_called_once()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_naive_query_control_timestamp_is_treated_as_current_timezone(
        self, mock_query
    ):
        current_timezone = timezone.get_current_timezone()
        naive_future = (
            timezone.now().astimezone(current_timezone).replace(tzinfo=None)
            + timedelta(seconds=60)
        )
        self.set_query_control(
            attempts=1,
            state="querying",
            lease_until=naive_future.isoformat(),
        )

        parsed = _parse_daraja_query_timestamp(
            naive_future.isoformat()
        )

        self.assertFalse(timezone.is_naive(parsed))
        result = process_daraja_callback(self.callback_payload())
        self.assertEqual(result, "pending")
        mock_query.assert_not_called()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_query_error_defers_duplicate_and_records_cooldown(
        self, mock_query
    ):
        mock_query.side_effect = DarajaError("Temporary Daraja error")

        first = process_daraja_callback(self.callback_payload())
        second = process_daraja_callback(self.callback_payload())

        self.assertEqual(first, "pending")
        self.assertEqual(second, "pending")
        mock_query.assert_called_once()

        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertEqual(control["attempts"], 1)
        self.assertIsNotNone(control["next_allowed_at"])
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_expired_cooldown_allows_another_claim(self, mock_query):
        mock_query.side_effect = DarajaError("Temporary Daraja error")
        process_daraja_callback(self.callback_payload())

        now = timezone.now()
        self.set_query_control(
            attempts=1,
            state="waiting",
            lease_until=None,
            next_allowed_at=(now - timedelta(seconds=1)).isoformat(),
        )
        mock_query.side_effect = None
        mock_query.return_value = self.successful_query_result()

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "successful")
        self.assertEqual(mock_query.call_count, 2)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_automatic_attempt_limit_is_not_exceeded(self, mock_query):
        self.set_query_control(attempts=DARAJA_QUERY_MAX_ATTEMPTS)

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "pending")
        mock_query.assert_not_called()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_final_query_state_is_ignored_without_another_claim(
        self, mock_query
    ):
        self.set_query_control(
            attempts=1,
            state="final",
            lease_until=None,
            next_allowed_at=None,
        )

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "ignored")
        mock_query.assert_not_called()
        self.payment.refresh_from_db()
        self.assertEqual(
            self.payment.provider_metadata["daraja_query_control"]["attempts"],
            1,
        )

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_manual_review_payment_does_not_query(self, mock_query):
        self.payment.reconciliation_status = "manual_review"
        self.payment.save(update_fields=["reconciliation_status"])

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "manual_review")
        mock_query.assert_not_called()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_non_dictionary_query_response_applies_cooldown(
        self, mock_query
    ):
        mock_query.return_value = "not a dictionary"

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "pending")
        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertEqual(control["state"], "waiting")
        self.assertIsNotNone(control["next_allowed_at"])

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_expired_lease_is_reclaimed_without_resetting_attempts(
        self, mock_query
    ):
        now = timezone.now()
        self.set_query_control(
            attempts=1,
            state="querying",
            lease_until=(now - timedelta(seconds=1)).isoformat(),
            next_allowed_at=None,
        )
        mock_query.return_value = self.successful_query_result()

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "successful")
        mock_query.assert_called_once()
        self.payment.refresh_from_db()
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertEqual(control["attempts"], 2)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_successful_callback_and_query_process_payment(self, mock_query):
        mock_query.return_value = self.successful_query_result()

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "successful")

        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(self.payment.status, PaymentStatus.SUCCESSFUL)
        self.assertEqual(
            self.payment.provider_transaction_id,
            "TESTRECEIPT123",
        )
        self.assertEqual(self.payment.reconciliation_status, "resolved")
        self.assertEqual(self.order.status, OrderStatus.PAID)
        self.assertEqual(self.variant.stock_quantity, 8)
        mock_query.assert_called_once_with(
            checkout_request_id=self.checkout_request_id,
        )

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_query_without_final_result_keeps_payment_pending(self, mock_query):
        mock_query.return_value = {
            "checkout_request_id": self.checkout_request_id,
            "merchant_request_id": self.merchant_request_id,
            "result_code": None,
            "raw_response": {},
        }

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "pending")

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)
        self.assertEqual(self.variant.stock_quantity, 10)
        control = self.payment.provider_metadata["daraja_query_control"]
        self.assertEqual(control["state"], "waiting")
        self.assertIsNotNone(control["next_allowed_at"])

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_query_error_keeps_payment_pending(self, mock_query):
        mock_query.side_effect = DarajaError("Temporary Daraja error")

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "pending")

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_confirmed_failed_payment_is_marked_failed(self, mock_query):
        mock_query.return_value = {
            **self.successful_query_result(),
            "result_code": 1032,
            "result_description": "Request cancelled by user",
        }

        result = process_daraja_callback(
            self.callback_payload(result_code=1032)
        )

        self.assertEqual(result, "failed")

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(self.payment.status, PaymentStatus.FAILED)
        self.assertEqual(self.payment.reconciliation_status, "resolved")
        self.assertEqual(self.variant.stock_quantity, 10)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_callback_and_query_result_mismatch_requires_review(self, mock_query):
        mock_query.return_value = {
            **self.successful_query_result(),
            "result_code": 1032,
        }

        result = process_daraja_callback(
            self.callback_payload(result_code=0)
        )

        self.assertEqual(result, "manual_review")

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)
        self.assertEqual(
            self.payment.reconciliation_status,
            "manual_review",
        )

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_amount_mismatch_requires_manual_review(self, mock_query):
        mock_query.return_value = self.successful_query_result()

        result = process_daraja_callback(
            self.callback_payload(amount=Decimal("1.00"))
        )

        self.assertEqual(result, "manual_review")

        self.payment.refresh_from_db()
        self.variant.refresh_from_db()

        self.assertEqual(
            self.payment.reconciliation_status,
            "manual_review",
        )
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)
        self.assertEqual(self.variant.stock_quantity, 10)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_phone_mismatch_requires_manual_review(self, mock_query):
        mock_query.return_value = self.successful_query_result()

        result = process_daraja_callback(
            self.callback_payload(phone="254700000000")
        )

        self.assertEqual(result, "manual_review")

        self.payment.refresh_from_db()
        self.assertEqual(
            self.payment.reconciliation_status,
            "manual_review",
        )
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_duplicate_successful_callback_is_ignored(self, mock_query):
        self.payment.status = PaymentStatus.SUCCESSFUL
        self.payment.save(update_fields=["status"])

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "duplicate")
        mock_query.assert_not_called()

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 10)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_unknown_checkout_request_is_ignored(self, mock_query):
        payload = self.callback_payload()
        payload["Body"]["stkCallback"]["CheckoutRequestID"] = "UNKNOWN"

        result = process_daraja_callback(payload)

        self.assertEqual(result, "unknown")
        mock_query.assert_not_called()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_mismatched_callback_merchant_id_is_rejected(self, mock_query):
        payload = self.callback_payload(
            merchant_request_id="WRONG-MERCHANT-ID"
        )

        result = process_daraja_callback(payload)

        self.assertEqual(result, "invalid")
        mock_query.assert_not_called()

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_mismatched_query_checkout_id_requires_review(self, mock_query):
        mock_query.return_value = {
            **self.successful_query_result(),
            "checkout_request_id": "DIFFERENT-CHECKOUT-ID",
        }

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "manual_review")

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)

    @patch("apps.orders.services.daraja_service.query_stk_push")
    def test_mismatched_query_merchant_id_requires_review(self, mock_query):
        mock_query.return_value = {
            **self.successful_query_result(),
            "merchant_request_id": "DIFFERENT-MERCHANT-ID",
        }

        result = process_daraja_callback(self.callback_payload())

        self.assertEqual(result, "manual_review")

        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, PaymentStatus.PROCESSING)

    def test_rejects_malformed_callback_payloads(self):
        self.assertEqual(process_daraja_callback(None), "invalid")
        self.assertEqual(process_daraja_callback([]), "invalid")
        self.assertEqual(process_daraja_callback({"Body": "invalid"}), "invalid")
        self.assertEqual(
            process_daraja_callback({"Body": {"stkCallback": "invalid"}}),
            "invalid",
        )
        self.assertEqual(
            process_daraja_callback(
                {"Body": {"stkCallback": {"CheckoutRequestID": ""}}}
            ),
            "invalid",
        )


class DarajaCallbackViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.callback_url = reverse("orders:daraja_callback")

    @patch("apps.orders.views.process_daraja_callback")
    def test_valid_callback_is_accepted(self, mock_process):
        mock_process.return_value = "successful"

        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "CHECKOUT123",
                    "ResultCode": 0,
                    "ResultDesc": "The service request is processed successfully.",
                }
            }
        }

        response = self.client.post(
            self.callback_url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ResultCode"], 0)
        mock_process.assert_called_once_with(payload)

    def test_malformed_json_returns_400(self):
        response = self.client.post(
            self.callback_url,
            data="{invalid-json",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)

    @patch("apps.orders.views.process_daraja_callback")
    def test_invalid_callback_structure_returns_400(self, mock_process):
        mock_process.return_value = "invalid"

        response = self.client.post(
            self.callback_url,
            data=json.dumps({"unexpected": "payload"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        mock_process.assert_called_once()

    @patch("apps.orders.views.process_daraja_callback")
    def test_unknown_callback_is_acknowledged(self, mock_process):
        mock_process.return_value = "unknown"

        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "UNKNOWN-CHECKOUT",
                    "ResultCode": 0,
                }
            }
        }

        response = self.client.post(
            self.callback_url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["ResultCode"], 0)

    @patch("apps.orders.views.process_daraja_callback")
    def test_callback_does_not_require_customer_authentication(
        self,
        mock_process,
    ):
        mock_process.return_value = "pending"

        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "CHECKOUT123",
                    "ResultCode": 0,
                }
            }
        }

        response = self.client.post(
            self.callback_url,
            data=json.dumps(payload),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        mock_process.assert_called_once_with(payload)

    def test_callback_rejects_get_requests(self):
        response = self.client.get(self.callback_url)

        self.assertEqual(response.status_code, 405)