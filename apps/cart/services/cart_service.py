
import os
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.catalogue.models import Product, ProductVariant
from apps.cart.models import Cart, CartItem


SESSION_CART_KEY = os.getenv("SESSION_CART_KEY", "cart")


def _get_available_variant(variant_id):
    """
    Retrieve a variant that belongs to an active product.

    Inactive variants and products are not available for purchase.
    """
    try:
        return ProductVariant.objects.select_related(
            "product"
        ).get(
            pk=variant_id,
            is_active=True,
            product__status=Product.Status.ACTIVE,
        )
    except ProductVariant.DoesNotExist:
        raise ValidationError(
            "This product option is no longer available."
        )


def _validate_quantity(quantity):
    """Ensure the requested quantity is a positive whole number."""
    if isinstance(quantity, bool):
        raise ValidationError("Enter a valid quantity.")

    try:
        value = Decimal(str(quantity).strip())
    except (TypeError, ValueError, InvalidOperation):
        raise ValidationError("Enter a valid quantity.")

    if not value.is_finite() or value != value.to_integral_value():
        raise ValidationError("Quantity must be a whole number.")

    quantity = int(value)

    if quantity < 1:
        raise ValidationError("Quantity must be at least one.")

    return quantity


def _get_session_cart(session):
    """Return a clean copy of the guest cart stored in the session."""
    cart = session.get(SESSION_CART_KEY, {})

    if not isinstance(cart, dict):
        return {}

    clean_cart = {}

    for variant_id, quantity in cart.items():
        try:
            clean_quantity = _validate_quantity(quantity)
        except ValidationError:
            continue

        clean_cart[str(variant_id)] = clean_quantity

    return clean_cart


def _save_session_cart(session, cart):
    """Save guest cart changes and mark the session as modified."""
    session[SESSION_CART_KEY] = cart
    session.modified = True


def add_item(request, variant_id, quantity=1):
    """
    Add a product variant to the current customer's cart.

    Guest customers use the session. Authenticated customers use
    their persistent database cart.
    """
    quantity = _validate_quantity(quantity)

    if request.user.is_authenticated:
        return _add_database_item(
            user=request.user,
            variant_id=variant_id,
            quantity=quantity,
        )

    variant = _get_available_variant(variant_id)

    cart = _get_session_cart(request.session)
    variant_key = str(variant.pk)

    new_quantity = cart.get(variant_key, 0) + quantity

    if new_quantity > variant.stock_quantity:
        raise ValidationError(
            f"Only {variant.stock_quantity} unit(s) are currently available."
        )

    cart[variant_key] = new_quantity
    _save_session_cart(request.session, cart)

    return {
        "variant": variant,
        "quantity": new_quantity,
    }


@transaction.atomic
def _add_database_item(user, variant_id, quantity):
    """Add a variant to a user's persistent cart."""
    variant = ProductVariant.objects.select_for_update().select_related(
        "product"
    ).filter(
        pk=variant_id,
        is_active=True,
        product__status=Product.Status.ACTIVE,
    ).first()

    if variant is None:
        raise ValidationError(
            "This product option is no longer available."
        )

    cart, _ = Cart.objects.get_or_create(user=user)

    # Lock the cart to serialize changes to its items.
    cart = Cart.objects.select_for_update().get(pk=cart.pk)

    item = CartItem.objects.select_for_update().filter(
        cart=cart,
        variant=variant,
    ).first()

    new_quantity = quantity

    if item:
        new_quantity += item.quantity

    if new_quantity > variant.stock_quantity:
        raise ValidationError(
            f"Only {variant.stock_quantity} unit(s) are currently available."
        )

    if item:
        item.quantity = new_quantity
        item.unit_price = variant.effective_price
        item.save(update_fields=[
            "quantity",
            "unit_price",
            "updated_at",
        ])
    else:
        CartItem.objects.create(
            cart=cart,
            variant=variant,
            quantity=new_quantity,
            unit_price=variant.effective_price,
        )

    cart.save(update_fields=["updated_at"])

    return item or CartItem.objects.get(
        cart=cart,
        variant=variant,
    )


def update_item(request, item_id, quantity):
    """Update the quantity of an existing cart item."""
    quantity = _validate_quantity(quantity)

    if request.user.is_authenticated:
        return _update_database_item(
            user=request.user,
            item_id=item_id,
            quantity=quantity,
        )

    cart = _get_session_cart(request.session)
    variant_key = str(item_id)

    if variant_key not in cart:
        raise ValidationError("This item is not in your cart.")

    variant = _get_available_variant(variant_key)

    if quantity > variant.stock_quantity:
        raise ValidationError(
            f"Only {variant.stock_quantity} unit(s) are currently available."
        )

    cart[variant_key] = quantity
    _save_session_cart(request.session, cart)

    return {
        "variant": variant,
        "quantity": quantity,
    }


@transaction.atomic
def _update_database_item(user, item_id, quantity):
    """Update a persistent cart item after checking current stock."""
    try:
        item = CartItem.objects.select_for_update().select_related(
            "variant",
            "variant__product",
        ).get(
            pk=item_id,
            cart__user=user,
        )
    except CartItem.DoesNotExist:
        raise ValidationError("This item is not in your cart.")

    variant = ProductVariant.objects.select_for_update().select_related(
        "product"
    ).get(pk=item.variant_id)

    if (
        not variant.is_active
        or variant.product.status != Product.Status.ACTIVE
    ):
        raise ValidationError(
            "This product option is no longer available."
        )

    if quantity > variant.stock_quantity:
        raise ValidationError(
            f"Only {variant.stock_quantity} unit(s) are currently available."
        )

    item.quantity = quantity
    item.unit_price = variant.effective_price
    item.save(update_fields=[
        "quantity",
        "unit_price",
        "updated_at",
    ])

    return item


def remove_item(request, item_id):
    """Remove a variant from the current cart."""
    if request.user.is_authenticated:
        deleted, _ = CartItem.objects.filter(
            pk=item_id,
            cart__user=request.user,
        ).delete()

        if not deleted:
            raise ValidationError("This item is not in your cart.")

        return True

    cart = _get_session_cart(request.session)
    variant_key = str(item_id)

    if variant_key not in cart:
        raise ValidationError("This item is not in your cart.")

    del cart[variant_key]
    _save_session_cart(request.session, cart)

    return True


@transaction.atomic
def merge_guest_cart(user, session):
    """
    Merge a guest session cart into the authenticated user's cart.

    Unavailable products are skipped. Quantities are capped at
    current stock, and adjustments are returned as messages.
    """
    guest_cart = _get_session_cart(session)

    if not guest_cart:
        session.pop(SESSION_CART_KEY, None)
        session.modified = True
        return []

    cart, _ = Cart.objects.get_or_create(user=user)
    cart = Cart.objects.select_for_update().get(pk=cart.pk)

    merge_messages = []

    for variant_id, guest_quantity in guest_cart.items():
        variant = ProductVariant.objects.select_for_update().select_related(
            "product"
        ).filter(
            pk=variant_id,
            is_active=True,
            product__status=Product.Status.ACTIVE,
        ).first()

        if variant is None or variant.stock_quantity < 1:
            merge_messages.append(
                "An unavailable item was removed from your guest cart."
            )
            continue

        item = CartItem.objects.select_for_update().filter(
            cart=cart,
            variant=variant,
        ).first()

        existing_quantity = item.quantity if item else 0
        requested_quantity = existing_quantity + guest_quantity

        merged_quantity = min(
            requested_quantity,
            variant.stock_quantity,
        )

        if requested_quantity > variant.stock_quantity:
            merge_messages.append(
                f"{variant.product.name}: quantity adjusted to "
                f"the available stock ({variant.stock_quantity})."
            )

        if item:
            item.quantity = merged_quantity
            item.unit_price = variant.effective_price
            item.save(
                update_fields=[
                    "quantity",
                    "unit_price",
                    "updated_at",
                ]
            )
        else:
            CartItem.objects.create(
                cart=cart,
                variant=variant,
                quantity=merged_quantity,
                unit_price=variant.effective_price,
            )

    cart.save(update_fields=["updated_at"])

    # Clear the guest cart only after the database transaction commits.
    transaction.on_commit(
        lambda: _clear_guest_cart(session)
    )

    return merge_messages


def _clear_guest_cart(session):
    """Remove the guest cart after a successful database commit."""
    session.pop(SESSION_CART_KEY, None)
    session.modified = True