import json
import logging
import uuid
from decimal import Decimal
from typing import cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.cart.models import Cart
from apps.catalogue.models import ProductImage, VariantOptionValue
from apps.customers.models import Address
from apps.delivery.choices import DeliveryMethod
from apps.delivery.services.delivery_service import (
    get_delivery_options,
    get_destination_delivery_fee,
    get_shop_collection_fee,
)
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, Payment
from apps.orders.providers.daraja_provider import DarajaError
from apps.orders.providers.paystack_provider import (
    PaystackError,
    verify_webhook_signature,
)
from apps.orders.services import create_order_from_cart
from apps.orders.services.daraja_service import process_daraja_callback
from apps.orders.services.payment_service import start_mpesa_payment
from apps.orders.services.paystack_service import (
    start_card_payment,
    verify_and_process_payment,
)

logger = logging.getLogger(__name__)


def _mpesa_customer_error(exc: DarajaError) -> str:
    provider_description = getattr(
        exc,
        "provider_result_description",
        None,
    )
    if provider_description:
        return str(provider_description)

    return (
        "We could not start your M-Pesa payment. "
        "Please try again. If you received an M-Pesa prompt "
        "or may have been charged, contact us before retrying."
    )


@login_required
def checkout(request: HttpRequest) -> HttpResponse:
    """Display checkout and process order submissions."""

    user_id = request.user.pk
    if user_id is None:
        return redirect("accounts:login")

    cart = Cart.objects.filter(
        user_id=user_id,
    ).first()

    if cart is None or not cart.items.exists():
        messages.info(
            request,
            "Your shopping bag is empty. Add some items before checkout.",
        )
        return redirect("cart:detail")

    cart_items = cart.items.select_related(
        "variant",
        "variant__product",
    ).prefetch_related(
        Prefetch(
            "variant__option_values",
            queryset=VariantOptionValue.objects.select_related(
                "option_value",
                "option_value__option",
            ),
        ),
        Prefetch(
            "variant__product__images",
            queryset=ProductImage.objects.order_by(
                "-is_primary",
                "display_order",
            ),
            to_attr="checkout_images",
        ),
    )

    checkout_items = []
    subtotal = Decimal("0.00")
    has_unavailable_items = False

    for item in cart_items:
        variant = item.variant
        product = variant.product

        # Prefer the image assigned to the selected variant.
        product_images = cast(
            list[ProductImage], getattr(product, "checkout_images", [])
        )

        variant_image = next(
            (image for image in product_images if image.variant_id == variant.pk),
            None,
        )

        # Fall back to the product's primary image.
        product_images_only = [
            image for image in product_images if image.variant_id is None
        ]

        primary_product_image = next(
            (image for image in product_images_only if image.is_primary),
            None,
        )

        selected_image = (
            variant_image
            or primary_product_image
            or (product_images_only[0] if product_images_only else None)
            or (product_images[0] if product_images else None)
        )

        image_url = ""

        if selected_image:
            image_file = (
                selected_image.thumbnail_image
                if selected_image.thumbnail_image
                else selected_image.image
            )
            image_url = image_file.url

        available = (
            variant.is_active
            and product.status == "active"
            and variant.stock_quantity >= item.quantity
        )

        current_price = variant.effective_price
        line_total = current_price * item.quantity if available else Decimal("0.00")

        if not available:
            has_unavailable_items = True

            if not variant.is_active or product.status != "active":
                status_message = "This product is no longer available."
            else:
                status_message = (
                    f"Only {variant.stock_quantity} unit(s) are currently available."
                )
        else:
            status_message = ""

        checkout_items.append(
            {
                "product": product,
                "variant": variant,
                "quantity": item.quantity,
                "unit_price": current_price,
                "line_total": line_total,
                "available": available,
                "status_message": status_message,
                "image_url": image_url,
            }
        )

        subtotal += line_total

    addresses = Address.objects.filter(
        customer__user_id=user_id,
    ).order_by("-is_default", "-created_at")

    delivery_options = get_delivery_options()
    courier_options = [
        {
            **option,
            "choice": f"courier:{option['courier_id']}",
            "description": f"Choose an active {option['name']} destination.",
        }
        for option in delivery_options
        if option["code"] == DeliveryMethod.COURIER_DELIVERY
    ]
    courier_options_by_choice = {option["choice"]: option for option in courier_options}

    selected_address = addresses.filter(is_default=True).first() or addresses.first()
    selected_method = ""
    selected_delivery_option = ""
    selected_courier = None
    selected_destination = None
    delivery_fee = None
    estimated_total = None
    errors = []

    if request.method == "POST":
        action = request.POST.get("action", "estimate")
        selected_delivery_option = request.POST.get("delivery_option", "")
        address_id = request.POST.get("address_id", "")
        destination_id = request.POST.get("destination_id", "")

        # Validate the selected saved address.
        try:
            selected_address = addresses.filter(
                pk=address_id,
            ).first()
        except (ValidationError, ValueError):
            selected_address = None

        if selected_address is None:
            errors.append("Please select a valid saved address.")

        # Validate the delivery method and calculate its fee.
        selected_courier = courier_options_by_choice.get(selected_delivery_option)
        if selected_delivery_option == DeliveryMethod.SHOP_COLLECTION:
            selected_method = DeliveryMethod.SHOP_COLLECTION
            delivery_fee = get_shop_collection_fee()
        elif selected_courier:
            selected_method = DeliveryMethod.COURIER_DELIVERY
            selected_destination = next(
                (
                    destination
                    for destination in selected_courier["destinations"]
                    if str(destination.pk) == destination_id
                ),
                None,
            )
            if selected_destination is None:
                errors.append(
                    f"Choose an active destination for {selected_courier['name']}."
                )
            else:
                try:
                    delivery_fee = get_destination_delivery_fee(selected_destination.pk)
                except ValidationError as exc:
                    errors.extend(exc.messages)
        else:
            errors.append("Please select a valid delivery method.")

        if has_unavailable_items:
            errors.append("Please update your shopping bag before proceeding.")
        if delivery_fee is None:
            errors.append("Please select a valid delivery option.")

        if not errors and delivery_fee is not None:
            estimated_total = subtotal + delivery_fee

            if action == "place_order":
                if selected_address is None:
                    errors.append("Choose a delivery address.")
                else:
                    try:
                        order = create_order_from_cart(
                            user=request.user,
                            address_id=selected_address.pk,
                            delivery_method=selected_method,
                            destination_id=(
                                selected_destination.pk
                                if selected_destination
                                else None
                            ),
                        )
                    except ValidationError as exc:
                        errors.extend(exc.messages)
                        estimated_total = None
                    else:
                        messages.success(
                            request,
                            "Your order was created successfully.",
                        )

                        return redirect(
                            "orders:confirmation",
                            order_id=order.pk,
                        )

    context = {
        "checkout_items": checkout_items,
        "addresses": addresses,
        "subtotal": subtotal,
        "has_unavailable_items": has_unavailable_items,
        "courier_options": courier_options,
        "selected_address": selected_address,
        "selected_delivery_option": selected_delivery_option,
        "selected_courier_id": (
            selected_courier["courier_id"] if selected_courier else ""
        ),
        "selected_destination": selected_destination,
        "delivery_fee": delivery_fee,
        "estimated_total": estimated_total,
        "errors": errors,
        "collection_method": DeliveryMethod.SHOP_COLLECTION,
    }

    return render(request, "orders/checkout.html", context)


@login_required
def order_confirmation(request: HttpRequest, order_id: uuid.UUID) -> HttpResponse:
    """Show confirmation for an order belonging to the current customer."""

    order = get_object_or_404(
        Order,
        pk=order_id,
        customer=request.user,
    )
    latest_payment = Payment.objects.filter(order=order).order_by("-created_at").first()

    return render(
        request,
        "orders/confirmation.html",
        {
            "order": order,
            "latest_payment": latest_payment,
        },
    )


@login_required
@require_POST
def start_card_payment_view(
    request: HttpRequest,
    order_id: uuid.UUID,
) -> HttpResponse:
    """Start a hosted Paystack card payment for the customer's order."""

    order = get_object_or_404(
        Order,
        pk=order_id,
        customer=request.user,
    )

    try:
        result = start_card_payment(
            order_id=order.pk,
            user=request.user,
            request=request,
        )

    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect(
            "orders:confirmation",
            order_id=order.pk,
        )

    except PaystackError:
        logger.exception(
            "Could not initialize Paystack payment for order %s",
            order.order_number,
        )
        messages.error(
            request,
            "We could not start your card checkout. "
            "Please contact us before attempting another payment.",
        )
        return redirect(
            "orders:confirmation",
            order_id=order.pk,
        )

    return redirect(result["authorization_url"])


@login_required
def paystack_callback(request: HttpRequest) -> HttpResponse:
    """Verify a Paystack payment after the customer returns."""

    reference = request.GET.get("reference")

    if not reference:
        messages.warning(
            request,
            "We could not find a payment reference.",
        )
        return redirect("storefront:home")

    payment = get_object_or_404(
        Payment.objects.select_related("order"),
        provider_reference=reference,
        order__customer=request.user,
    )

    try:
        verify_and_process_payment(reference=reference)

    except (PaystackError, ValidationError):
        logger.exception(
            "Could not verify Paystack payment %s",
            reference,
        )
        messages.warning(
            request,
            "We could not confirm your payment yet. "
            "Please contact us if you have been charged.",
        )

    else:
        payment.refresh_from_db()
        payment.order.refresh_from_db()

        if payment.order.status == OrderStatus.PAID:
            messages.success(
                request,
                "Your payment was successful. Thank you!",
            )

        elif payment.order.status == OrderStatus.PAYMENT_REVIEW:
            messages.warning(
                request,
                "Your payment was received, but your order "
                "needs a manual review. Please contact us.",
            )

        else:
            messages.info(
                request,
                "Your payment has not yet been confirmed.",
            )

    return redirect(
        "orders:confirmation",
        order_id=payment.order_id,
    )


@csrf_exempt
@require_POST
def paystack_webhook(request: HttpRequest) -> HttpResponse:
    """
    Receive and process Paystack webhook notifications.

    Paystack's signature is validated before the event is trusted.
    Payment processing is delegated to the shared verification service.
    """
    signature = request.headers.get("x-paystack-signature", "")

    if not verify_webhook_signature(
        payload=request.body,
        signature=signature,
    ):
        logger.warning("Rejected Paystack webhook with invalid signature.")
        return HttpResponse(status=400)

    try:
        event = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        logger.warning("Rejected Paystack webhook with invalid JSON.")
        return HttpResponse(status=400)

    if not isinstance(event, dict):
        return HttpResponse(status=400)

    if event.get("event") != "charge.success":
        return HttpResponse(status=200)

    data = event.get("data")

    if not isinstance(data, dict):
        return HttpResponse(status=400)

    reference = data.get("reference")

    if not isinstance(reference, str) or not reference.strip():
        return HttpResponse(status=400)

    if not Payment.objects.filter(provider_reference=reference).exists():
        logger.warning(
            "Received Paystack webhook for unknown reference %s",
            reference,
        )
        return HttpResponse(status=200)

    try:
        verify_and_process_payment(reference=reference)

    except PaystackError:
        logger.exception(
            "Paystack verification failed while processing webhook %s",
            reference,
        )
        return HttpResponse(status=500)

    except ValidationError:
        logger.exception(
            "Paystack webhook transaction failed validation for %s",
            reference,
        )
        return HttpResponse(status=200)

    return HttpResponse(status=200)


@csrf_exempt
@require_POST
def daraja_callback(request: HttpRequest) -> HttpResponse:
    """
    Receive and reconcile Safaricom Daraja STK Push callbacks.

    This endpoint is public because Safaricom calls it directly.
    """
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        logger.warning("Received malformed Daraja callback JSON.")
        return JsonResponse(
            {
                "ResultCode": 1,
                "ResultDesc": "Invalid JSON payload.",
            },
            status=400,
        )

    result = process_daraja_callback(payload)

    if result == "invalid":
        logger.warning("Received an invalid Daraja callback structure.")
        return JsonResponse(
            {
                "ResultCode": 1,
                "ResultDesc": "Invalid callback payload.",
            },
            status=400,
        )

    logger.info(
        "Daraja callback received and processed with outcome: %s",
        result,
    )

    return JsonResponse(
        {
            "ResultCode": 0,
            "ResultDesc": "Accepted",
        },
        status=200,
    )


@login_required
@require_POST
def proceed_to_payment_view(
    request: HttpRequest,
    order_id: uuid.UUID,
) -> HttpResponse:
    """Route the customer to their selected payment provider."""

    order = get_object_or_404(
        Order,
        pk=order_id,
        customer=request.user,
    )

    payment_method = request.POST.get("payment_method", "").strip()

    if payment_method == "card":
        try:
            result = start_card_payment(
                order_id=order.pk,
                user=request.user,
                request=request,
            )

        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))

        except PaystackError:
            logger.exception(
                "Could not initialize Paystack payment for order %s",
                order.order_number,
            )
            messages.error(
                request,
                "We could not start your card checkout. "
                "Please contact us before attempting another payment.",
            )

        else:
            return redirect(result["authorization_url"])

    elif payment_method == "mpesa":
        try:
            result = start_mpesa_payment(
                order_id=order.pk,
                user=request.user,
                phone_number=request.POST.get("phone_number", ""),
                request=request,
            )

        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))

        except DarajaError as exc:
            logger.exception(
                "Could not initialize M-Pesa payment for order %s",
                order.order_number,
            )
            messages.error(
                request,
                _mpesa_customer_error(exc),
            )

        else:
            if result["pending_confirmation"]:
                messages.warning(
                    request,
                    result["customer_message"],
                )
            else:
                messages.info(
                    request,
                    "M-Pesa payment request sent. "
                    "Check your phone and follow the prompt to complete payment. "
                    "Your order will update after payment is confirmed.",
                )

    else:
        messages.error(request, "Please select a valid payment method.")

    return redirect(
        "orders:confirmation",
        order_id=order.pk,
    )


@login_required
@require_POST
def start_mpesa_payment_view(
    request: HttpRequest,
    order_id: uuid.UUID,
) -> HttpResponse:
    """Initiate an M-Pesa STK Push for the customer's order."""

    order = get_object_or_404(
        Order,
        pk=order_id,
        customer=request.user,
    )

    try:
        result = start_mpesa_payment(
            order_id=order.pk,
            user=request.user,
            phone_number=request.POST.get("phone_number", ""),
            request=request,
        )

    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))

    except DarajaError as exc:
        logger.exception(
            "Could not initialize M-Pesa payment for order %s",
            order.order_number,
        )
        messages.error(
            request,
            _mpesa_customer_error(exc),
        )

    else:
        if result["pending_confirmation"]:
            messages.warning(
                request,
                result["customer_message"],
            )
        else:
            messages.info(
                request,
                "M-Pesa payment request sent. "
                "Check your phone and follow the prompt to complete payment. "
                "Your order will update after payment is confirmed.",
            )

    return redirect(
        "orders:confirmation",
        order_id=order.pk,
    )
