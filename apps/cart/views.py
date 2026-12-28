import uuid
from decimal import Decimal
from typing import TypedDict, cast

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Prefetch, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.cart.models import CartItem
from apps.cart.services import (
    SESSION_CART_KEY,
    add_item,
    remove_item,
    update_item,
)
from apps.catalogue.models import (
    ProductImage,
    ProductVariant,
    VariantOptionValue,
)

CartLineId = uuid.UUID


class CartLine(TypedDict):
    id: CartLineId
    variant: ProductVariant
    quantity: int
    unit_price: Decimal
    total_price: Decimal
    image: ProductImage | None
    option_values: list[VariantOptionValue]
    stock_quantity: int
    status: str
    status_message: str
    can_update: bool


def _get_cart_images() -> QuerySet[ProductImage]:
    """Return product images ordered with primary images first."""
    return ProductImage.objects.order_by(
        "-is_primary",
        "display_order",
        "uploaded_at",
    )


def _get_variant_option_values() -> QuerySet[VariantOptionValue]:
    """Load option names and values without additional queries."""
    return VariantOptionValue.objects.select_related(
        "option_value",
        "option_value__option",
    )


def _get_guest_cart_items(
    request: HttpRequest,
) -> tuple[list[CartLine], Decimal, int]:
    """Build cart lines from the visitor's session cart."""
    session_cart = request.session.get(SESSION_CART_KEY, {})

    if not isinstance(session_cart, dict):
        session_cart = {}
        request.session[SESSION_CART_KEY] = {}
        request.session.modified = True

    valid_quantities = {}

    # Ignore malformed variant IDs or invalid quantities.
    for variant_id, quantity in session_cart.items():
        try:
            parsed_id = uuid.UUID(str(variant_id))
            parsed_quantity = int(quantity)

            if parsed_quantity < 1:
                continue

            valid_quantities[str(parsed_id)] = parsed_quantity
        except (ValueError, TypeError, AttributeError):
            continue

    variants = (
        ProductVariant.objects.filter(
            pk__in=valid_quantities.keys(),
            is_active=True,
            stock_quantity__gt=0,
            product__status="active",
        )
        .select_related(
            "product",
        )
        .prefetch_related(
            Prefetch(
                "option_values",
                queryset=_get_variant_option_values(),
                to_attr="cart_option_values",
            ),
            Prefetch(
                "images",
                queryset=_get_cart_images(),
                to_attr="cart_variant_images",
            ),
            Prefetch(
                "product__images",
                queryset=_get_cart_images(),
                to_attr="cart_product_images",
            ),
        )
    )

    cart_items: list[CartLine] = []
    subtotal = Decimal("0.00")
    total_quantity = 0
    available_ids = set()

    for variant in variants:
        variant_id = str(variant.pk)
        quantity = min(
            valid_quantities[variant_id],
            variant.stock_quantity,
        )

        unit_price = variant.effective_price
        total_price = unit_price * quantity

        variant_images = cast(
            list[ProductImage],
            getattr(variant, "cart_variant_images", []),
        )
        product_images = cast(
            list[ProductImage],
            getattr(variant.product, "cart_product_images", []),
        )
        option_values = cast(
            list[VariantOptionValue],
            getattr(variant, "cart_option_values", []),
        )

        image = (
            variant_images[0]
            if variant_images
            else product_images[0]
            if product_images
            else None
        )

        cart_items.append(
            {
                "id": cast(CartLineId, variant.pk),
                "variant": variant,
                "quantity": quantity,
                "unit_price": unit_price,
                "total_price": total_price,
                "image": image,
                "option_values": option_values,
                "stock_quantity": variant.stock_quantity,
                "status": "available",
                "status_message": "",
                "can_update": True,
            }
        )

        subtotal += total_price
        total_quantity += quantity
        available_ids.add(variant_id)

        # Persist any quantity adjustment caused by reduced stock.
        if quantity != valid_quantities[variant_id]:
            valid_quantities[variant_id] = quantity

    # Remove unavailable, malformed or inactive variants.
    cleaned_cart = {
        variant_id: quantity
        for variant_id, quantity in valid_quantities.items()
        if variant_id in available_ids
    }

    if cleaned_cart != session_cart:
        request.session[SESSION_CART_KEY] = cleaned_cart
        request.session.modified = True

    return cart_items, subtotal, total_quantity


def _get_customer_cart_items(
    request: HttpRequest,
) -> tuple[list[CartLine], Decimal, int]:
    """Build cart lines and availability warnings for a signed-in customer."""
    user_id = request.user.pk
    if user_id is None:
        return [], Decimal("0.00"), 0

    cart_items = (
        CartItem.objects.filter(
            cart__user_id=user_id,
        )
        .select_related(
            "variant",
            "variant__product",
        )
        .prefetch_related(
            Prefetch(
                "variant__option_values",
                queryset=_get_variant_option_values(),
                to_attr="cart_option_values",
            ),
            Prefetch(
                "variant__images",
                queryset=_get_cart_images(),
                to_attr="cart_variant_images",
            ),
            Prefetch(
                "variant__product__images",
                queryset=_get_cart_images(),
                to_attr="cart_product_images",
            ),
        )
    )

    lines: list[CartLine] = []
    subtotal = Decimal("0.00")
    total_quantity = 0

    for item in cart_items:
        variant = item.variant
        product = variant.product

        variant_images = cast(
            list[ProductImage],
            getattr(variant, "cart_variant_images", []),
        )
        product_images = cast(
            list[ProductImage],
            getattr(product, "cart_product_images", []),
        )
        option_values = cast(
            list[VariantOptionValue],
            getattr(variant, "cart_option_values", []),
        )

        image = (
            variant_images[0]
            if variant_images
            else product_images[0]
            if product_images
            else None
        )

        status = "available"
        status_message = ""
        can_update = True

        if not variant.is_active or product.status != "active":
            status = "unavailable"
            status_message = "This product option is no longer available."
            can_update = False
        elif variant.stock_quantity < 1:
            status = "unavailable"
            status_message = "This item is currently out of stock."
            can_update = False
        elif item.quantity > variant.stock_quantity:
            status = "stock_changed"
            status_message = (
                f"Only {variant.stock_quantity} unit(s) are now "
                "available. Please adjust your quantity."
            )

        # Only valid lines contribute to the purchase subtotal.
        line_total = item.total_price if status == "available" else Decimal("0.00")

        lines.append(
            {
                "id": cast(CartLineId, item.pk),
                "variant": variant,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "total_price": line_total,
                "image": image,
                "option_values": option_values,
                "stock_quantity": variant.stock_quantity,
                "status": status,
                "status_message": status_message,
                "can_update": can_update,
            }
        )

        if status == "available":
            subtotal += line_total
            total_quantity += item.quantity

    return lines, subtotal, total_quantity


def cart_detail(request: HttpRequest) -> HttpResponse:
    """Display the current visitor's shopping bag."""
    if request.user.is_authenticated:
        cart_items, subtotal, total_quantity = _get_customer_cart_items(request)
    else:
        cart_items, subtotal, total_quantity = _get_guest_cart_items(request)

    context = {
        "cart_items": cart_items,
        "subtotal": subtotal,
        "total_quantity": total_quantity,
    }

    return render(request, "cart/cart_detail.html", context)


@require_POST
def cart_add(request: HttpRequest) -> HttpResponse:
    """Add a selected product variant to the shopping bag."""
    variant_id = request.POST.get("variant_id")
    quantity = request.POST.get("quantity", 1)

    try:
        add_item(
            request=request,
            variant_id=variant_id,
            quantity=quantity,
        )
    except (ValidationError, ValueError, TypeError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Added to your shopping bag.")

    return redirect("cart:detail")


@require_POST
def cart_update(request: HttpRequest) -> HttpResponse:
    """Update the quantity of an existing cart line."""
    item_id = request.POST.get("item_id")
    quantity = request.POST.get("quantity")

    try:
        update_item(
            request=request,
            item_id=item_id,
            quantity=quantity,
        )
    except (ValidationError, ValueError, TypeError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Your shopping bag has been updated.")

    return redirect("cart:detail")


@require_POST
def cart_remove(request: HttpRequest) -> HttpResponse:
    """Remove a cart line."""
    item_id = request.POST.get("item_id")

    try:
        remove_item(
            request=request,
            item_id=item_id,
        )
    except (ValidationError, ValueError, TypeError) as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Item removed from your shopping bag.")

    return redirect("cart:detail")
