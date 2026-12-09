from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
import json
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from apps.cart.models import Cart
from apps.catalogue.models import ProductImage, VariantOptionValue
from apps.customers.models import Address
from apps.delivery.choices import DeliveryMethod
from apps.delivery.models import CourierDestination
from apps.delivery.services.delivery_service import (
    get_destination_delivery_fee,
    get_shop_collection_fee,
)
import logging

from apps.orders.services.email_service import send_order_confirmation_email
from apps.orders.models import Order, Payment
from apps.orders.services import create_order_from_cart
from django.views.decorators.http import require_POST

from apps.orders.choices import OrderStatus
from apps.orders.providers.paystack_provider import (
    PaystackError,
    verify_webhook_signature,
)
from apps.orders.services.paystack_service import (
    start_card_payment,
    verify_and_process_payment,
)

logger = logging.getLogger(__name__)

@login_required
def checkout(request):
    """Display checkout and process order submissions."""

    cart = Cart.objects.filter(
        user=request.user,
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
        product_images = product.checkout_images

        variant_image = next(
            (
                image
                for image in product_images
                if image.variant_id == variant.pk
            ),
            None,
        )

        # Fall back to the product's primary image.
        product_images_only = [
            image
            for image in product_images
            if image.variant_id is None
        ]

        primary_product_image = next(
            (
                image
                for image in product_images_only
                if image.is_primary
            ),
            None,
        )

        selected_image = (
            variant_image
            or primary_product_image
            or (
                product_images_only[0]
                if product_images_only
                else None
            )
            or (
                product_images[0]
                if product_images
                else None
            )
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
        line_total = (
            current_price * item.quantity
            if available
            else Decimal("0.00")
        )

        if not available:
            has_unavailable_items = True

            if not variant.is_active or product.status != "active":
                status_message = "This product is no longer available."
            else:
                status_message = (
                    f"Only {variant.stock_quantity} unit(s) "
                    "are currently available."
                )
        else:
            status_message = ""

        checkout_items.append({
            "product": product,
            "variant": variant,
            "quantity": item.quantity,
            "unit_price": current_price,
            "line_total": line_total,
            "available": available,
            "status_message": status_message,
            "image_url": image_url,
        })

        subtotal += line_total

    addresses = Address.objects.filter(
        customer__user=request.user,
    ).order_by("-is_default", "-created_at")

    destinations = CourierDestination.objects.filter(
        courier__slug="parcelgrid",
        courier__is_active=True,
        is_active=True,
    ).select_related("courier")

    selected_address = (
        addresses.filter(is_default=True).first()
        or addresses.first()
    )
    selected_method = DeliveryMethod.PARCELGRID
    selected_destination = None
    delivery_fee = None
    estimated_total = None
    errors = []

    if request.method == "POST":
        action = request.POST.get("action", "estimate")
        selected_method = request.POST.get("delivery_method", "")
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
        if selected_method == DeliveryMethod.PARCELGRID:
            try:
                selected_destination = destinations.filter(
                    pk=destination_id,
                ).first()
            except (ValidationError, ValueError):
                selected_destination = None

            if selected_destination is None:
                errors.append(
                    "Please select a valid ParcelGrid destination."
                )
            else:
                try:
                    delivery_fee = get_destination_delivery_fee(
                        selected_destination.pk
                    )
                except ValidationError as exc:
                    errors.extend(exc.messages)

        elif selected_method == DeliveryMethod.SHOP_COLLECTION:
            selected_destination = None
            delivery_fee = get_shop_collection_fee()

        else:
            errors.append("Please select a valid delivery method.")

        if has_unavailable_items:
            errors.append(
                "Please update your shopping bag before proceeding."
            )

        if not errors:
            estimated_total = subtotal + delivery_fee

            if action == "place_order":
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
                    try:
                        send_order_confirmation_email(order)
                    except Exception:
                        logger.exception(
                            "Failed to send confirmation email for order %s",
                            order.order_number,
                        )
                        messages.warning(
                            request,
                            "Your order was created, but we could not "
                            "send the confirmation email. Please contact "
                            "us if you need assistance.",
                        )
                    else:
                        messages.success(
                            request,
                            "Your order was created successfully. "
                            "A confirmation email has been sent to "
                            f"{order.customer_email}.",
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
        "destinations": destinations,
        "selected_address": selected_address,
        "selected_method": selected_method,
        "selected_destination": selected_destination,
        "delivery_fee": delivery_fee,
        "estimated_total": estimated_total,
        "errors": errors,
        "parcelgrid_method": DeliveryMethod.PARCELGRID,
        "collection_method": DeliveryMethod.SHOP_COLLECTION,
    }

    return render(request, "orders/checkout.html", context)


@login_required
def order_confirmation(request, order_id):
    """Show confirmation for an order belonging to the current customer."""

    order = get_object_or_404(
        Order,
        pk=order_id,
        customer=request.user,
    )

    return render(
        request,
        "orders/confirmation.html",
        {"order": order},
    )

@login_required
@require_POST
def start_card_payment_view(request, order_id):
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
def paystack_callback(request):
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
def paystack_webhook(request):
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

    if not Payment.objects.filter(
        provider_reference=reference
    ).exists():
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