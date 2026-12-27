import logging
import uuid
from decimal import Decimal, InvalidOperation
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.orders.payment_choices import PaymentMethod, PaymentStatus
from apps.orders.models import Payment
from apps.orders.providers.daraja_provider import (
    DarajaError,
    query_stk_push,
)
from apps.orders.services.payment_service import process_verified_payment


logger = logging.getLogger(__name__)

# Daraja-specific STK Query protection.
DARAJA_QUERY_MAX_ATTEMPTS = 3
DARAJA_QUERY_COOLDOWN_SECONDS = 60
DARAJA_QUERY_LEASE_SECONDS = 60


def _parse_daraja_query_timestamp(value):
    """Parse a stored query-control timestamp as a timezone-aware datetime."""
    if not isinstance(value, str) or not value.strip():
        return None

    try:
        parsed = parse_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None

    if parsed is None:
        return None

    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())

    return parsed


def _claim_daraja_query(payment_id):
    """
    Atomically claim permission to make one automatic Daraja STK Query.

    The lease prevents concurrent callbacks from querying the same
    payment. Its expiry allows recovery if a request process crashes.
    """
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)

        if payment.status not in (
            PaymentStatus.PROCESSING,
            PaymentStatus.PENDING,
        ):
            return "ignored"

        if payment.reconciliation_status == "manual_review":
            return "manual_review"

        metadata = dict(payment.provider_metadata or {})
        control = metadata.get("daraja_query_control", {})

        if not isinstance(control, dict):
            control = {}

        if control.get("state") == "final":
            return "ignored"

        now = timezone.now()

        lease_until = _parse_daraja_query_timestamp(
            control.get("lease_until")
        )
        if lease_until and lease_until > now:
            return "busy"

        next_allowed_at = _parse_daraja_query_timestamp(
            control.get("next_allowed_at")
        )
        if next_allowed_at and next_allowed_at > now:
            return "cooldown"

        try:
            attempts = int(control.get("attempts", 0))
        except (TypeError, ValueError):
            attempts = 0

        if attempts >= DARAJA_QUERY_MAX_ATTEMPTS:
            return "limit_reached"

        lease_token = uuid.uuid4().hex
        control.update({
            "attempts": attempts + 1,
            "state": "querying",
            "lease_token": lease_token,
            "last_attempt_at": now.isoformat(),
            "lease_until": (
                now + timedelta(
                    seconds=DARAJA_QUERY_LEASE_SECONDS
                )
            ).isoformat(),
            "next_allowed_at": None,
        })

        metadata["daraja_query_control"] = control
        payment.provider_metadata = metadata
        payment.save(
            update_fields=["provider_metadata", "updated_at"]
        )

    return {"status": "claimed", "token": lease_token}


def _defer_daraja_query(payment_id, lease_token, outcome):
    """
    Release a query lease and apply the cooldown after a non-final result.
    """
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)

        metadata = dict(payment.provider_metadata or {})
        control = metadata.get("daraja_query_control", {})

        if not isinstance(control, dict):
            return "ownership_lost"

        if control.get("lease_token") != lease_token:
            logger.warning(
                "Daraja query lease ownership lost for payment %s.",
                payment_id,
            )
            return "ownership_lost"

        now = timezone.now()

        control.update({
            "state": "waiting",
            "lease_until": None,
            "lease_token": None,
            "next_allowed_at": (
                now + timedelta(
                    seconds=DARAJA_QUERY_COOLDOWN_SECONDS
                )
            ).isoformat(),
            "last_outcome": outcome,
        })

        metadata["daraja_query_control"] = control
        payment.provider_metadata = metadata
        payment.save(
            update_fields=["provider_metadata", "updated_at"]
        )

    return "deferred"


def _clear_daraja_query_lease(
    payment_id, lease_token, outcome="final"
):
    """
    Clear an active Daraja query lease after a final provider response.

    Attempt history is retained so duplicate callbacks cannot reset or
    exceed the automatic-query limit.
    """
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)

        metadata = dict(payment.provider_metadata or {})
        control = metadata.get("daraja_query_control", {})

        if not isinstance(control, dict):
            return "ownership_lost"

        if control.get("lease_token") != lease_token:
            logger.warning(
                "Daraja query lease ownership lost for payment %s.",
                payment_id,
            )
            return "ownership_lost"

        control.update({
            "state": "final",
            "lease_until": None,
            "lease_token": None,
            "next_allowed_at": None,
            "last_outcome": outcome,
        })

        metadata["daraja_query_control"] = control
        payment.provider_metadata = metadata
        payment.save(
            update_fields=["provider_metadata", "updated_at"]
        )

    return "finalized"


def _append_audit_event(metadata, section, event):
    """
    Append a timestamped provider event without overwriting history.
    """
    metadata = dict(metadata or {})

    events = metadata.get(section, [])
    if not isinstance(events, list):
        events = []

    events.append({
        "recorded_at": timezone.now().isoformat(),
        **event,
    })

    metadata[section] = events
    return metadata


def _extract_callback_metadata(callback):
    """Extract named values from Daraja callback metadata."""
    metadata = callback.get("CallbackMetadata", {})

    if not isinstance(metadata, dict):
        return {}

    items = metadata.get("Item", [])

    if not isinstance(items, list):
        return {}

    result = {}

    for item in items:
        if not isinstance(item, dict):
            continue

        name = item.get("Name")
        if isinstance(name, str):
            result[name] = item.get("Value")

    return result


def _save_manual_review(payment, reason):
    _update_reconciliation(
        payment,
        decision="manual_review_required",
        outcome="manual_review",
        reason=reason,
        reconciliation_status="manual_review",
        failure_reason=reason,
    )
    return "manual_review"


def _update_reconciliation(
    payment,
    *,
    decision,
    outcome,
    reason,
    evidence=None,
    reconciliation_status=None,
    failure_reason=None,
    status=None,
):
    with transaction.atomic():
        locked_payment = Payment.objects.select_for_update().get(
            pk=payment.pk
        )
        metadata = _append_audit_event(
            locked_payment.provider_metadata,
            "reconciliation",
            {
                "decision": decision,
                "outcome": outcome,
                "reason": reason,
                **({"evidence": evidence} if evidence is not None else {}),
            },
        )
        locked_payment.provider_metadata = metadata

        update_fields = ["provider_metadata", "updated_at"]
        if reconciliation_status is not None:
            locked_payment.reconciliation_status = reconciliation_status
            update_fields.append("reconciliation_status")
        if failure_reason is not None:
            locked_payment.failure_reason = failure_reason
            update_fields.append("failure_reason")
        if status is not None:
            locked_payment.status = status
            update_fields.append("status")

        locked_payment.save(update_fields=update_fields)

    return locked_payment


def process_daraja_callback(payload):
    """
    Reconcile an STK callback against Daraja's STK Query result.

    STK Query independently confirms the checkout request's result.
    Callback metadata is retained for audit and cross-checked against
    the expected payment, but is not treated as cryptographically
    authenticated by STK Query.
    """
    if not isinstance(payload, dict):
        return "invalid"

    body = payload.get("Body")
    if not isinstance(body, dict):
        return "invalid"

    stk_callback = body.get("stkCallback")
    if not isinstance(stk_callback, dict):
        return "invalid"

    checkout_request_id = stk_callback.get("CheckoutRequestID")
    merchant_request_id = stk_callback.get("MerchantRequestID")
    callback_result_code = stk_callback.get("ResultCode")

    if (
        not isinstance(checkout_request_id, str)
        or not checkout_request_id.strip()
    ):
        return "invalid"

    try:
        payment = Payment.objects.get(
            method=PaymentMethod.MPESA,
            provider_request_id=checkout_request_id,
        )
    except Payment.DoesNotExist:
        logger.warning(
            "Daraja callback received for unknown checkout request %s.",
            checkout_request_id,
        )
        return "unknown"
    except Payment.MultipleObjectsReturned:
        logger.error(
            "Multiple M-Pesa payments found for checkout request %s.",
            checkout_request_id,
        )
        return "manual_review"

    if payment.status == PaymentStatus.SUCCESSFUL:
        return "duplicate"

    if payment.status not in (
        PaymentStatus.PROCESSING,
        PaymentStatus.PENDING,
    ):
        return "ignored"

    callback_metadata = _extract_callback_metadata(stk_callback)

    # Preserve the callback for auditing before making the provider query.
    with transaction.atomic():
        locked_payment = Payment.objects.select_for_update().get(
            pk=payment.pk
        )

        if locked_payment.status == PaymentStatus.SUCCESSFUL:
            return "duplicate"

        if locked_payment.status not in (
            PaymentStatus.PROCESSING,
            PaymentStatus.PENDING,
        ):
            return "ignored"

        stored_metadata = locked_payment.provider_metadata or {}

        stored_metadata = _append_audit_event(
            stored_metadata,
            "callbacks",
            {
                "checkout_request_id": checkout_request_id,
                "merchant_request_id": merchant_request_id,
                "result_code": callback_result_code,
                "result_description": stk_callback.get("ResultDesc", ""),
                "callback_metadata": callback_metadata,
                "raw_payload": payload,
            },
        )

        # Keep the latest callback fields for existing application logic.
        stored_metadata["callback_result_code"] = callback_result_code
        stored_metadata["callback_result_description"] = (
            stk_callback.get("ResultDesc", "")
        )
        stored_metadata["callback_metadata"] = callback_metadata
        stored_metadata = _append_audit_event(
            stored_metadata,
            "reconciliation",
            {
                "decision": "callback_received",
                "outcome": "received",
                "reason": "Daraja callback received for the checkout request.",
                "evidence": {
                    "checkout_request_id": checkout_request_id,
                    "merchant_request_id": merchant_request_id,
                    "callback_result_code": callback_result_code,
                },
            },
        )

        locked_payment.provider_metadata = stored_metadata
        locked_payment.save(
            update_fields=["provider_metadata", "updated_at"]
        )

    payment.refresh_from_db()
    metadata = payment.provider_metadata or {}
    expected_merchant_id = metadata.get("merchant_request_id")

    if expected_merchant_id and (
        merchant_request_id != expected_merchant_id
    ):
        logger.warning(
            "Daraja callback merchant ID mismatch for payment %s.",
            payment.pk,
        )
        _update_reconciliation(
            payment,
            decision="merchant_id_mismatch",
            outcome="manual_review",
            reason="Daraja callback merchant request ID does not match the initiation.",
            evidence={
                "callback_merchant_request_id": merchant_request_id,
                "expected_merchant_request_id": expected_merchant_id,
            },
            reconciliation_status="manual_review",
            failure_reason="Daraja callback merchant request ID mismatch.",
        )
        return "invalid"

    claim_result = _claim_daraja_query(payment.pk)
    if isinstance(claim_result, str) and (
        claim_result in ("busy", "cooldown", "limit_reached")
    ):
        return "pending"
    if claim_result == "manual_review":
        return "manual_review"
    if claim_result == "ignored":
        return "ignored"
    if (
        not isinstance(claim_result, dict)
        or claim_result.get("status") != "claimed"
        or not claim_result.get("token")
    ):
        return "pending"
    lease_token = claim_result["token"]

    # Do not hold a database transaction open during a network request.
    try:
        query_result = query_stk_push(
            checkout_request_id=checkout_request_id,
        )
    except DarajaError:
        logger.exception(
            "Could not reconcile Daraja payment %s.",
            payment.pk,
        )
        defer_result = _defer_daraja_query(
            payment.pk, lease_token, "query_error"
        )
        if defer_result == "ownership_lost":
            return "pending"
        _update_reconciliation(
            payment,
            decision="query_result_pending",
            outcome="pending",
            reason="Daraja STK Query could not be completed.",
            evidence={"checkout_request_id": checkout_request_id},
        )
        return "pending"

    if not isinstance(query_result, dict):
        defer_result = _defer_daraja_query(
            payment.pk, lease_token, "invalid_response"
        )
        if defer_result == "ownership_lost":
            return "pending"
        _update_reconciliation(
            payment,
            decision="query_result_pending",
            outcome="pending",
            reason="Daraja STK Query did not return a dictionary response.",
            evidence={"checkout_request_id": checkout_request_id},
        )
        return "pending"

    if query_result.get("result_code") is None:
        defer_result = _defer_daraja_query(
            payment.pk, lease_token, "non_final"
        )
        if defer_result == "ownership_lost":
            return "pending"
    else:
        finalize_result = _clear_daraja_query_lease(
            payment.pk, lease_token, "final"
        )
        if finalize_result == "ownership_lost":
            return "pending"

    with transaction.atomic():
        locked_payment = Payment.objects.select_for_update().get(
            pk=payment.pk
        )
        locked_payment.provider_metadata = _append_audit_event(
            locked_payment.provider_metadata,
            "queries",
            {
                "checkout_request_id": checkout_request_id,
                "merchant_request_id": query_result.get(
                    "merchant_request_id"
                ),
                "result_code": query_result.get("result_code"),
                "result_description": query_result.get(
                    "result_description", ""
                ),
                "raw_response": query_result.get("raw_response", {}),
            },
        )
        locked_payment.provider_metadata = _append_audit_event(
            locked_payment.provider_metadata,
            "reconciliation",
            {
                "decision": "query_completed",
                "outcome": "completed",
                "reason": "Daraja STK Query completed.",
                "evidence": {
                    "checkout_request_id": query_result.get(
                        "checkout_request_id"
                    ),
                    "merchant_request_id": query_result.get(
                        "merchant_request_id"
                    ),
                    "result_code": query_result.get("result_code"),
                },
            },
        )
        locked_payment.save(
            update_fields=["provider_metadata", "updated_at"]
        )
        payment = locked_payment

    if query_result.get("result_code") is None:
        _update_reconciliation(
            payment,
            decision="query_result_still_pending",
            outcome="pending",
            reason="Daraja STK Query did not supply a final result code.",
            evidence={"query_result": query_result.get("raw_response", {})},
        )
        return "pending"

    payment.refresh_from_db()

    if query_result.get("checkout_request_id") != checkout_request_id:
        logger.error(
            "Daraja query returned a mismatched checkout ID for payment %s.",
            payment.pk,
        )
        _update_reconciliation(
            payment,
            decision="checkout_id_mismatch",
            outcome="manual_review",
            reason="Daraja query returned a mismatched checkout request ID.",
            evidence={
                "query_checkout_request_id": query_result.get(
                    "checkout_request_id"
                ),
                "expected_checkout_request_id": checkout_request_id,
            },
            reconciliation_status="manual_review",
            failure_reason="Daraja query returned a mismatched checkout request ID.",
        )
        return "manual_review"

    query_merchant_id = query_result.get("merchant_request_id")

    if expected_merchant_id and (
        query_merchant_id != expected_merchant_id
    ):
        logger.error(
            "Daraja query returned a mismatched merchant ID for payment %s.",
            payment.pk,
        )
        _update_reconciliation(
            payment,
            decision="merchant_id_mismatch",
            outcome="manual_review",
            reason="Daraja query returned a mismatched merchant request ID.",
            evidence={
                "query_merchant_request_id": query_merchant_id,
                "expected_merchant_request_id": expected_merchant_id,
            },
            reconciliation_status="manual_review",
            failure_reason="Daraja query returned a mismatched merchant request ID.",
        )
        return "manual_review"

    query_result_code = query_result.get("result_code")

    if callback_result_code is None:
        _update_reconciliation(
            payment,
            decision="missing_transaction_details",
            outcome="manual_review",
            reason="Daraja callback did not include a result code.",
            evidence={
                "callback_result_code": callback_result_code,
                "callback_metadata": callback_metadata,
            },
            reconciliation_status="manual_review",
            failure_reason="Daraja callback did not include a result code.",
        )
        return "manual_review"

    # A query and callback that disagree must not trigger automatic
    # success or failure processing.
    if str(query_result_code) != str(callback_result_code):
        logger.warning(
            "Daraja callback/query result mismatch for payment %s.",
            payment.pk,
        )
        _update_reconciliation(
            payment,
            decision="callback_query_mismatch",
            outcome="manual_review",
            reason="Daraja callback and STK Query returned different result codes.",
            evidence={
                "callback_result_code": callback_result_code,
                "query_result_code": query_result_code,
            },
            reconciliation_status="manual_review",
            failure_reason="Daraja callback and STK Query returned different result codes.",
        )
        return "manual_review"

    if str(query_result_code) != "0":
        failure_reason = (
            query_result.get("result_description")
            or stk_callback.get("ResultDesc")
            or "M-Pesa payment was not completed."
        )
        with transaction.atomic():
            locked_payment = Payment.objects.select_for_update().get(
                pk=payment.pk
            )
            provider_metadata = dict(
                locked_payment.provider_metadata or {}
            )
            provider_metadata["query_result"] = query_result.get(
                "raw_response", {}
            )
            provider_metadata = _append_audit_event(
                provider_metadata,
                "reconciliation",
                {
                    "decision": "confirmed_provider_failure",
                    "outcome": "failed",
                    "reason": "Callback and STK Query confirmed a provider failure.",
                    "evidence": {
                        "callback_result_code": callback_result_code,
                        "query_result_code": query_result_code,
                        "callback_result_description": stk_callback.get(
                            "ResultDesc", ""
                        ),
                        "query_result_description": query_result.get(
                            "result_description", ""
                        ),
                    },
                },
            )
            locked_payment.provider_metadata = provider_metadata
            locked_payment.status = PaymentStatus.FAILED
            locked_payment.reconciliation_status = "resolved"
            locked_payment.failure_reason = failure_reason
            locked_payment.save(
                update_fields=[
                    "status",
                    "reconciliation_status",
                    "failure_reason",
                    "provider_metadata",
                    "updated_at",
                ]
            )
        return "failed"

    # Both sources report success. Validate callback metadata against
    # the expected payment values before invoking shared payment logic.
    receipt_number = callback_metadata.get("MpesaReceiptNumber")
    callback_amount = callback_metadata.get("Amount")
    callback_phone = callback_metadata.get("PhoneNumber")

    if not receipt_number or callback_amount is None or callback_phone is None:
        _update_reconciliation(
            payment,
            decision="missing_transaction_details",
            outcome="manual_review",
            reason="Successful STK Query, but required callback transaction metadata is missing.",
            evidence={
                "has_receipt": bool(receipt_number),
                "has_amount": callback_amount is not None,
                "has_phone": callback_phone is not None,
            },
            reconciliation_status="manual_review",
            failure_reason="Successful STK Query, but required callback transaction metadata is missing.",
        )
        return "manual_review"

    try:
        received_amount = Decimal(str(callback_amount))
        amount_matches = (
            received_amount.is_finite()
            and received_amount == payment.amount
        )
    except (InvalidOperation, TypeError, ValueError):
        amount_matches = False

    if not amount_matches:
        _update_reconciliation(
            payment,
            decision="amount_mismatch",
            outcome="manual_review",
            reason="M-Pesa callback amount does not match the payment amount.",
            evidence={
                "callback_amount": callback_amount,
                "expected_amount": str(payment.amount),
            },
            reconciliation_status="manual_review",
            failure_reason="M-Pesa callback amount does not match the payment amount.",
        )
        return "manual_review"

    if str(callback_phone) != payment.provider_phone_number:
        _update_reconciliation(
            payment,
            decision="phone_mismatch",
            outcome="manual_review",
            reason="M-Pesa callback phone number does not match the phone number used for the STK Push.",
            evidence={
                "callback_phone_number": str(callback_phone),
                "expected_phone_number": payment.provider_phone_number,
            },
            reconciliation_status="manual_review",
            failure_reason="M-Pesa callback phone number does not match the phone number used for the STK Push.",
        )
        return "manual_review"

    payment.refresh_from_db()

    if payment.status == PaymentStatus.SUCCESSFUL:
        return "duplicate"

    if payment.status not in (
        PaymentStatus.PROCESSING,
        PaymentStatus.PENDING,
    ):
        return "ignored"

    receipt_number = str(receipt_number)

    # The shared processor handles stock deduction and order transitions
    # atomically, including duplicate-payment protection.
    process_verified_payment(
        payment=payment,
        provider_transaction_id=receipt_number,
    )

    with transaction.atomic():
        locked_payment = Payment.objects.select_for_update().get(
            pk=payment.pk
        )
        provider_metadata = dict(
            locked_payment.provider_metadata or {}
        )
        provider_metadata["query_result"] = query_result.get(
            "raw_response", {}
        )
        provider_metadata["mpesa_receipt_number"] = receipt_number
        provider_metadata["callback_amount"] = str(callback_amount)
        provider_metadata["callback_phone_number"] = str(callback_phone)
        provider_metadata = _append_audit_event(
            provider_metadata,
            "reconciliation",
            {
                "decision": "verified_successful_payment",
                "outcome": "successful",
                "reason": "STK Query and callback transaction details were verified.",
                "evidence": {
                    "receipt_number": receipt_number,
                    "callback_amount": str(callback_amount),
                    "callback_phone_number": str(callback_phone),
                    "query_result_code": query_result_code,
                },
            },
        )
        locked_payment.provider_metadata = provider_metadata
        locked_payment.reconciliation_status = "resolved"
        locked_payment.save(
            update_fields=[
                "provider_metadata",
                "reconciliation_status",
                "updated_at",
            ]
        )

    return "successful"
