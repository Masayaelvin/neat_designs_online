from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import requests
from django.conf import settings
import hashlib
import hmac


class PaystackError(Exception):
    """Raised when a Paystack request cannot be completed."""


def _to_smallest_currency_unit(amount):
    try:
        amount = Decimal(str(amount))
        smallest_unit_amount = amount * 100
        if (
            not amount.is_finite()
            or amount <= 0
            or smallest_unit_amount
            != smallest_unit_amount.to_integral_value()
        ):
            raise PaystackError("Invalid payment amount.")
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise PaystackError("Invalid payment amount.") from exc

    return int(smallest_unit_amount)


def _authorization_headers():
    secret_key = settings.PAYSTACK_SECRET_KEY
    if not secret_key:
        raise PaystackError("Paystack secret key is not configured.")

    return {"Authorization": f"Bearer {secret_key}"}


def verify_webhook_signature(*, payload, signature):
    """
    Verify a Paystack webhook signature using HMAC SHA512.

    The payload must be the original raw request body.
    """
    secret_key = settings.PAYSTACK_SECRET_KEY

    if not secret_key or not signature:
        return False

    expected_signature = hmac.new(
        secret_key.encode("utf-8"),
        payload,
        hashlib.sha512,
    ).hexdigest()

    return hmac.compare_digest(
        expected_signature,
        signature,
    )


def _request_data(response, failure_message):
    response.raise_for_status()

    try:
        result = response.json()
    except ValueError as exc:
        raise PaystackError(failure_message) from exc

    if not isinstance(result, dict) or not result.get("status"):
        message = result.get("message") if isinstance(result, dict) else None
        raise PaystackError(message or failure_message)

    data = result.get("data")
    if not isinstance(data, dict):
        raise PaystackError(failure_message)

    return data


def initialize_transaction(
    *,
    email,
    amount,
    currency,
    reference,
    callback_url,
):
    amount_in_smallest_unit = _to_smallest_currency_unit(amount)
    base_url = settings.PAYSTACK_BASE_URL.rstrip("/")

    try:
        response = requests.post(
            f"{base_url}/transaction/initialize",
            json={
                "email": email,
                "amount": amount_in_smallest_unit,
                "currency": currency,
                "reference": reference,
                "callback_url": callback_url,
                "channels": ["card"],
            },
            headers=_authorization_headers(),
            timeout=10,
        )
        data = _request_data(
            response,
            "Could not initialize the transaction with Paystack.",
        )
    except requests.RequestException as exc:
        raise PaystackError(
            "Could not connect to Paystack. Please try again."
        ) from exc

    required_fields = ("authorization_url", "access_code", "reference")
    if not all(data.get(field) for field in required_fields):
        raise PaystackError("Paystack returned an invalid transaction.")

    return data


def verify_transaction(*, reference):
    if not reference or not str(reference).strip():
        raise PaystackError("A transaction reference is required.")

    base_url = settings.PAYSTACK_BASE_URL.rstrip("/")
    encoded_reference = quote(str(reference), safe="")

    try:
        response = requests.get(
            f"{base_url}/transaction/verify/{encoded_reference}",
            headers=_authorization_headers(),
            timeout=10,
        )
        return _request_data(
            response,
            "Could not verify the transaction with Paystack.",
        )
    except requests.RequestException as exc:
        raise PaystackError(
            "Could not verify the transaction with Paystack."
        ) from exc
