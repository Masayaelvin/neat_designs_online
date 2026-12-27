
import base64
import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import requests

from django.conf import settings


logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 15
NAIROBI_TIMEZONE = ZoneInfo("Africa/Nairobi")


class DarajaError(Exception):
    """Raised when a Daraja API operation fails."""

    def __init__(
        self,
        message,
        *,
        request_may_have_been_sent=False,
        provider_result_description=None,
    ):
        super().__init__(message)
        self.request_may_have_been_sent = request_may_have_been_sent
        self.provider_result_description = provider_result_description


def normalize_phone_number(phone_number):
    """Normalize Kenyan mobile numbers to 254XXXXXXXXX format."""
    phone = re.sub(r"[\s+\-()]", "", str(phone_number or ""))

    if phone.startswith("0"):
        phone = "254" + phone[1:]
    elif phone.startswith(("7", "1")):
        phone = "254" + phone

    if not re.fullmatch(r"254[17]\d{8}", phone):
        raise DarajaError(
            "Please enter a valid Kenyan mobile phone number."
        )

    return phone


def _get_timestamp():
    """Return the Daraja timestamp in East Africa Time."""
    return datetime.now(NAIROBI_TIMEZONE).strftime("%Y%m%d%H%M%S")


def generate_stk_password(*, shortcode, passkey, timestamp):
    """Generate the base64 password required by the STK Push API."""
    raw_password = f"{shortcode}{passkey}{timestamp}"

    return base64.b64encode(
        raw_password.encode("utf-8")
    ).decode("utf-8")


def _get_base_url():
    return settings.DARAJA_BASE_URL.rstrip("/")


def get_access_token():
    """Obtain an OAuth access token from Safaricom Daraja."""
    consumer_key = settings.DARAJA_CONSUMER_KEY
    consumer_secret = settings.DARAJA_CONSUMER_SECRET

    if not consumer_key or not consumer_secret:
        raise DarajaError(
            "Daraja API credentials are not configured."
        )

    url = (
        f"{_get_base_url()}"
        "/oauth/v1/generate?grant_type=client_credentials"
    )

    try:
        response = requests.get(
            url,
            auth=(consumer_key, consumer_secret),
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()

    except requests.RequestException as exc:
        logger.exception("Daraja OAuth request failed.")
        raise DarajaError(
            "Could not connect to M-Pesa. Please try again."
        ) from exc

    except ValueError as exc:
        raise DarajaError(
            "Daraja returned an invalid authentication response."
        ) from exc

    if not isinstance(data, dict):
        raise DarajaError(
            "Daraja returned an invalid authentication response."
        )

    access_token = data.get("access_token")

    if not access_token:
        raise DarajaError(
            "Could not obtain a Daraja access token."
        )

    return access_token


def _validate_amount(amount):
    """Accept positive whole-KSh amounts without silently truncating."""
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise DarajaError("Invalid M-Pesa payment amount.") from exc

    if not value.is_finite() or value <= 0:
        raise DarajaError(
            "M-Pesa payment amount must be greater than zero."
        )

    if value != value.to_integral_value():
        raise DarajaError(
            "M-Pesa payments must be in whole Kenyan shillings."
        )

    return int(value)


def initiate_stk_push(
    *,
    phone_number,
    amount,
    account_reference,
    callback_url,
    transaction_description="Neat Designs order payment",
):
    """
    Initiate an M-Pesa STK Push using the Buy Goods Online flow.

    This only initiates the request. It does not confirm payment.
    """
    shortcode = settings.DARAJA_BUSINESS_SHORTCODE
    till_number = settings.DARAJA_TILL_NUMBER
    passkey = settings.DARAJA_PASSKEY
    transaction_type = settings.DARAJA_TRANSACTION_TYPE
    party_b = settings.DARAJA_PARTY_B or till_number

    if not all((shortcode, passkey, transaction_type, party_b)):
        raise DarajaError(
            "Daraja business configuration is incomplete, check settings."
        )

    if (
        transaction_type == "CustomerBuyGoodsOnline"
        and not till_number
    ):
        raise DarajaError(
            "Daraja Till configuration is incomplete, check settings."
        )

    amount = _validate_amount(amount)
    phone = normalize_phone_number(phone_number)
    timestamp = _get_timestamp()

    password = generate_stk_password(
        shortcode=shortcode,
        passkey=passkey,
        timestamp=timestamp,
    )

    access_token = get_access_token()

    url = f"{_get_base_url()}/mpesa/stkpush/v1/processrequest"

    payload = {
        "BusinessShortCode": shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": transaction_type,
        "Amount": amount,
        "PartyA": phone,
        "PartyB": party_b,
        "PhoneNumber": phone,
        "CallBackURL": callback_url,
        "AccountReference": str(account_reference)[:12],
        "TransactionDesc": transaction_description[:13],
    }

    try:
        response = requests.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()

    except requests.RequestException as exc:
        provider_response = getattr(exc, "response", None)

        if provider_response is not None:
            logger.error(
                "Daraja STK Push HTTP error. Status: %s. Response: %s",
                provider_response.status_code,
                provider_response.text[:1000],
            )

            rejected = 400 <= provider_response.status_code < 500

            raise DarajaError(
                (
                    "M-Pesa rejected the payment request. "
                    "Please check the payment details."
                    if rejected
                    else
                    "We could not confirm whether M-Pesa received the request. "
                    "Please wait while we check its status."
                ),
                request_may_have_been_sent=not rejected,
            ) from exc

        logger.exception("Daraja STK Push network request failed.")

        raise DarajaError(
            "We could not confirm whether M-Pesa received the request. "
            "Please wait while we check its status.",
            request_may_have_been_sent=True,
        ) from exc

    except ValueError as exc:
        raise DarajaError(
            "Daraja returned an invalid STK Push response.",
            request_may_have_been_sent=True,
        ) from exc

    if not isinstance(data, dict):
        raise DarajaError(
            "Daraja returned an invalid STK Push response.",
            request_may_have_been_sent=True,
        )

    if str(data.get("ResponseCode")) != "0":
        provider_description = (
            data.get("ResponseDescription")
            or data.get("errorMessage")
        )
        description = provider_description or "M-Pesa payment request was rejected."
        logger.warning("Daraja rejected STK Push: %s", description)
        raise DarajaError(
            description,
            provider_result_description=provider_description,
        )

    checkout_request_id = data.get("CheckoutRequestID")

    if not checkout_request_id:
        raise DarajaError(
            "Daraja accepted the request but did not return a checkout ID. "
            "The request requires reconciliation.",
            request_may_have_been_sent=True,
        )

    return {
        "merchant_request_id": data.get("MerchantRequestID", ""),
        "checkout_request_id": checkout_request_id,
        "customer_message": data.get(
            "CustomerMessage",
            "Check your phone to complete the M-Pesa payment.",
        ),
    }


def query_stk_push(*, checkout_request_id):
    """
    Query Safaricom for the final status of an existing STK Push.

    ResponseCode indicates whether the query request was accepted.
    ResultCode, when present, contains the actual STK transaction result.
    """
    shortcode = settings.DARAJA_BUSINESS_SHORTCODE
    passkey = settings.DARAJA_PASSKEY

    if not shortcode or not passkey:
        raise DarajaError(
            "Daraja business configuration is incomplete."
        )

    if (
        not isinstance(checkout_request_id, str)
        or not checkout_request_id.strip()
    ):
        raise DarajaError("A valid checkout request ID is required.")

    timestamp = _get_timestamp()

    password = generate_stk_password(
        shortcode=shortcode,
        passkey=passkey,
        timestamp=timestamp,
    )

    access_token = get_access_token()

    url = (
        f"{_get_base_url()}"
        "/mpesa/stkpushquery/v1/query"
    )

    payload = {
        "BusinessShortCode": shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "CheckoutRequestID": checkout_request_id,
    }

    try:
        response = requests.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()

    except requests.RequestException as exc:
        logger.exception("Daraja STK Query request failed.")
        raise DarajaError(
            "Could not retrieve the M-Pesa payment status."
        ) from exc

    except ValueError as exc:
        raise DarajaError(
            "Daraja returned an invalid STK Query response."
        ) from exc

    if not isinstance(data, dict):
        raise DarajaError(
            "Daraja returned an invalid STK Query response."
        )

    if str(data.get("ResponseCode")) != "0":
        description = (
            data.get("ResponseDescription")
            or data.get("errorMessage")
            or "Daraja could not process the payment query."
        )
        raise DarajaError(description)

    return {
        "merchant_request_id": data.get("MerchantRequestID", ""),
        "checkout_request_id": data.get("CheckoutRequestID", ""),
        "result_code": data.get("ResultCode"),
        "result_description": data.get("ResultDesc", ""),
        "raw_response": data,
    }