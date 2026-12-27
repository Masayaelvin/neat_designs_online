
import base64
from unittest.mock import Mock, patch

import requests
from django.conf import settings
from django.test import SimpleTestCase, override_settings

from apps.orders.providers.daraja_provider import (
    DarajaError,
    generate_stk_password,
    get_access_token,
    initiate_stk_push,
    normalize_phone_number,
    query_stk_push,
)

@override_settings(
    DARAJA_BASE_URL="https://sandbox.safaricom.co.ke",
    DARAJA_CONSUMER_KEY="test-daraja-consumer-key",
    DARAJA_CONSUMER_SECRET="test-daraja-consumer-secret",
    DARAJA_BUSINESS_SHORTCODE="174379",
    DARAJA_TILL_NUMBER="600000",
    DARAJA_PASSKEY="test-daraja-passkey",
    DARAJA_TRANSACTION_TYPE="CustomerPayBillOnline",
    DARAJA_PARTY_B="174379",
)
class DarajaProviderTests(SimpleTestCase):

    def test_normalize_phone_number_from_local_format(self):
        self.assertEqual(
            normalize_phone_number("0712345678"),
            "254712345678",
        )

    def test_normalize_phone_number_from_country_format(self):
        self.assertEqual(
            normalize_phone_number("+254712345678"),
            "254712345678",
        )

    def test_normalize_phone_number_accepts_airtel_prefix(self):
        self.assertEqual(
            normalize_phone_number("0112345678"),
            "254112345678",
        )

    def test_normalize_phone_number_removes_separators(self):
        self.assertEqual(
            normalize_phone_number("+254 712-345-678"),
            "254712345678",
        )

    def test_normalize_phone_number_rejects_invalid_number(self):
        with self.assertRaises(DarajaError):
            normalize_phone_number("071234")

    def test_generate_stk_password(self):
        shortcode = "174379"
        passkey = "test-passkey"
        timestamp = "20261219165900"

        expected = base64.b64encode(
            f"{shortcode}{passkey}{timestamp}".encode()
        ).decode("utf-8")

        self.assertEqual(
            generate_stk_password(
                shortcode=shortcode,
                passkey=passkey,
                timestamp=timestamp,
            ),
            expected,
        )

    @patch("apps.orders.providers.daraja_provider.requests.get")
    def test_get_access_token(self, mock_get):
        response = Mock()
        response.json.return_value = {
            "access_token": "test-access-token",
            "expires_in": "3599",
        }
        mock_get.return_value = response

        token = get_access_token()

        self.assertEqual(token, "test-access-token")
        mock_get.assert_called_once_with(
            "https://sandbox.safaricom.co.ke/oauth/v1/generate"
            "?grant_type=client_credentials",
            auth=(settings.DARAJA_CONSUMER_KEY, settings.DARAJA_CONSUMER_SECRET),
            timeout=15,
        )

    @patch("apps.orders.providers.daraja_provider.requests.post")
    @patch("apps.orders.providers.daraja_provider.get_access_token")
    @patch("apps.orders.providers.daraja_provider._get_timestamp")
    def test_initiate_stk_push_sends_correct_payload(
        self,
        mock_timestamp,
        mock_access_token,
        mock_post,
    ):
        mock_timestamp.return_value = "20261219165900"
        mock_access_token.return_value = "test-access-token"

        response = Mock()
        response.json.return_value = {
            "ResponseCode": "0",
            "MerchantRequestID": "merchant-request-123",
            "CheckoutRequestID": "ws_CO_123456789",
            "CustomerMessage": "Success. Request accepted for processing",
        }
        mock_post.return_value = response

        result = initiate_stk_push(
            phone_number="0712345678",
            amount=250,
            account_reference="ND-ORDER-123",
            callback_url="https://example.ngrok-free.dev/orders/daraja/callback/",
        )

        self.assertEqual(
            result["checkout_request_id"],
            "ws_CO_123456789",
        )
        self.assertEqual(
            result["merchant_request_id"],
            "merchant-request-123",
        )

        mock_post.assert_called_once()

        call_args = mock_post.call_args
        payload = call_args.kwargs["json"]
        headers = call_args.kwargs["headers"]

        self.assertEqual(
            call_args.args[0],
            "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest",
        )
        self.assertEqual(payload["BusinessShortCode"], "174379")
        self.assertEqual(payload["PartyB"], "174379")
        self.assertEqual(payload["TransactionType"], "CustomerPayBillOnline")
        self.assertEqual(payload["Amount"], 250)
        self.assertEqual(payload["PartyA"], "254712345678")
        self.assertEqual(payload["PhoneNumber"], "254712345678")
        self.assertEqual(payload["TransactionType"], "CustomerPayBillOnline")
        self.assertEqual(
            payload["CallBackURL"],
            "https://example.ngrok-free.dev/orders/daraja/callback/",
        )
        self.assertEqual(payload["AccountReference"], "ND-ORDER-123")
        self.assertEqual(headers["Authorization"], "Bearer test-access-token")

    @override_settings(
        DARAJA_TRANSACTION_TYPE="CustomerBuyGoodsOnline",
        DARAJA_PARTY_B="600000",
    )

    @patch("apps.orders.providers.daraja_provider.requests.post")
    @patch("apps.orders.providers.daraja_provider.get_access_token")
    @patch("apps.orders.providers.daraja_provider._get_timestamp")
    def test_initiate_stk_push_supports_production_buy_goods(
        self,
        mock_timestamp,
        mock_access_token,
        mock_post,
    ):
        mock_timestamp.return_value = "20261219165900"
        mock_access_token.return_value = "test-access-token"

        response = Mock()
        response.json.return_value = {
            "ResponseCode": "0",
            "MerchantRequestID": "merchant-production-123",
            "CheckoutRequestID": "ws_CO_PRODUCTION_123",
            "CustomerMessage": "Success",
        }
        mock_post.return_value = response

        initiate_stk_push(
            phone_number="0712345678",
            amount=250,
            account_reference="ND-ORDER-123",
            callback_url="https://example.ngrok-free.dev/callback/",
        )

        payload = mock_post.call_args.kwargs["json"]

        self.assertEqual(
            payload["TransactionType"],
            "CustomerBuyGoodsOnline",
        )
        self.assertEqual(payload["PartyB"], "600000")
        self.assertEqual(payload["BusinessShortCode"], "174379")


    @patch("apps.orders.providers.daraja_provider.requests.post")
    @patch("apps.orders.providers.daraja_provider.get_access_token")
    @patch("apps.orders.providers.daraja_provider._get_timestamp")
    def test_initiate_stk_push_raises_error_when_rejected(
        self,
        mock_timestamp,
        mock_access_token,
        mock_post,
    ):
        mock_timestamp.return_value = "20261219165900"
        mock_access_token.return_value = "test-access-token"

        response = Mock()
        response.json.return_value = {
            "ResponseCode": "1",
            "ResponseDescription": "Request rejected",
        }
        mock_post.return_value = response

        with self.assertRaises(DarajaError):
            initiate_stk_push(
                phone_number="0712345678",
                amount=250,
                account_reference="ND-ORDER-123",
                callback_url="https://example.ngrok-free.dev/callback/",
            )

    @patch("apps.orders.providers.daraja_provider.requests.post")
    @patch("apps.orders.providers.daraja_provider.get_access_token")
    @patch("apps.orders.providers.daraja_provider._get_timestamp")
    def test_initiate_stk_push_handles_network_error(
        self,
        mock_timestamp,
        mock_access_token,
        mock_post,
    ):
        mock_timestamp.return_value = "20261219165900"
        mock_access_token.return_value = "test-access-token"
        mock_post.side_effect = requests.Timeout("Request timed out")

        with self.assertRaises(DarajaError):
            initiate_stk_push(
                phone_number="0712345678",
                amount=250,
                account_reference="ND-ORDER-123",
                callback_url="https://example.ngrok-free.dev/callback/",
            )

    @patch("apps.orders.providers.daraja_provider.requests.post")
    @patch("apps.orders.providers.daraja_provider.get_access_token")
    @patch("apps.orders.providers.daraja_provider._get_timestamp")
    def test_initiate_stk_push_treats_http_400_as_definite_rejection(
        self,
        mock_timestamp,
        mock_access_token,
        mock_post,
    ):
        mock_timestamp.return_value = "20261219165900"
        mock_access_token.return_value = "test-access-token"

        response = Mock()
        response.status_code = 400
        response.text = '{"errorMessage": "Invalid test request"}'

        error = requests.HTTPError("400 Client Error")
        error.response = response
        response.raise_for_status.side_effect = error
        mock_post.return_value = response

        with self.assertRaises(DarajaError) as context:
            initiate_stk_push(
                phone_number="0712345678",
                amount=250,
                account_reference="ND-ORDER-123",
                callback_url="https://example.ngrok-free.dev/callback/",
            )

        self.assertFalse(
            context.exception.request_may_have_been_sent
        )
        self.assertIn(
            "rejected",
            str(context.exception).lower(),
        )

    @patch("apps.orders.providers.daraja_provider.requests.post")
    @patch("apps.orders.providers.daraja_provider.get_access_token")
    @patch("apps.orders.providers.daraja_provider._get_timestamp")
    def test_query_stk_push_returns_final_result(
        self,
        mock_timestamp,
        mock_access_token,
        mock_post,
    ):
        mock_timestamp.return_value = "20261219165900"
        mock_access_token.return_value = "test-access-token"

        response = Mock()
        response.json.return_value = {
            "ResponseCode": "0",
            "MerchantRequestID": "merchant-123",
            "CheckoutRequestID": "ws_CO_123",
            "ResultCode": "0",
            "ResultDesc": "The service request is processed successfully.",
        }
        mock_post.return_value = response

        result = query_stk_push(
            checkout_request_id="ws_CO_123",
        )

        self.assertEqual(result["result_code"], "0")
        self.assertEqual(
            result["checkout_request_id"],
            "ws_CO_123",
        )

        call_args = mock_post.call_args

        self.assertEqual(
            call_args.args[0],
            "https://sandbox.safaricom.co.ke/mpesa/stkpushquery/v1/query",
        )
        self.assertEqual(
            call_args.kwargs["json"]["CheckoutRequestID"],
            "ws_CO_123",
        )
        self.assertEqual(
            call_args.kwargs["headers"]["Authorization"],
            "Bearer test-access-token",
        )

    @patch("apps.orders.providers.daraja_provider.requests.post")
    @patch("apps.orders.providers.daraja_provider.get_access_token")
    @patch("apps.orders.providers.daraja_provider._get_timestamp")
    def test_query_stk_push_can_return_pending_result(
        self,
        mock_timestamp,
        mock_access_token,
        mock_post,
    ):
        mock_timestamp.return_value = "20261219165900"
        mock_access_token.return_value = "test-access-token"

        response = Mock()
        response.json.return_value = {
            "ResponseCode": "0",
            "CheckoutRequestID": "ws_CO_123",
        }
        mock_post.return_value = response

        result = query_stk_push(
            checkout_request_id="ws_CO_123",
        )

        self.assertIsNone(result["result_code"])

    def test_query_stk_push_rejects_empty_checkout_id(self):
        with self.assertRaises(DarajaError):
            query_stk_push(checkout_request_id="")