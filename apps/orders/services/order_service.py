from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Prefetch
from datetime import timedelta

from apps.cart.models import Cart, CartItem
from apps.catalogue.models import ProductImage, ProductVariant
from apps.customers.models import Address
from apps.delivery.choices import DeliveryMethod
from apps.delivery.models import CourierDestination
from apps.delivery.services.delivery_service import (
    get_destination_delivery_fee,
    get_shop_collection_fee,
)
from datetime import timedelta
from django.utils import timezone
from apps.orders.services.inventory_service import get_available_stock
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, OrderItem
from apps.notifications.services.notification_service import (
    notify_order_received,
)


@transaction.atomic
def create_order_from_cart(
    *,
    user,
    address_id,
    delivery_method,
    destination_id=None,
):
    """
        Create an order from an authenticated customer's database cart.

        Revalidate cart items, available stock, prices, address, and delivery
        details before creating the order. Reserve stock for ten minutes
        without deducting physical inventory. Clear the cart only after the
        transaction commits.
    """

    # Lock the cart to prevent concurrent checkout submissions.
    cart = Cart.objects.select_for_update().filter(
        user=user,
    ).first()

    if cart is None:
        raise ValidationError("Your shopping bag is empty.")

    cart_items = list(
        CartItem.objects.select_for_update().filter(
            cart=cart,
        ).order_by("pk")
    )

    if not cart_items:
        raise ValidationError("Your shopping bag is empty.")

    # Lock all variants in a consistent order before checking stock.
    variant_ids = [item.variant_id for item in cart_items]

    variants = (
        ProductVariant.objects.select_for_update()
        .select_related("product")
        .prefetch_related(
            Prefetch(
                "product__images",
                queryset=ProductImage.objects.order_by(
                    "-is_primary",
                    "display_order",
                    "uploaded_at",
                ),
                to_attr="order_images",
            )
        )
        .filter(pk__in=variant_ids)
        .order_by("pk")
    )

    variants_by_id = {
        variant.pk: variant
        for variant in variants
    }

    # Revalidate every cart item and calculate current prices.
    order_lines = []
    subtotal = Decimal("0.00")
    reservation_created_at = timezone.now()

    for cart_item in cart_items:
        variant = variants_by_id.get(cart_item.variant_id)

        if variant is None:
            raise ValidationError(
                "One of the products in your shopping bag is unavailable."
            )

        if (
            not variant.is_active
            or variant.product.status != variant.product.Status.ACTIVE
        ):
            raise ValidationError(
                f"{variant.product.name} is no longer available."
            )

        available_stock = get_available_stock(
            variant,
            now=reservation_created_at,
        )

        if available_stock < cart_item.quantity:
            raise ValidationError(
                f"{variant.product.name}: only "
                f"{available_stock} unit(s) are available."
            )

        unit_price = variant.effective_price
        line_total = unit_price * cart_item.quantity

        option_values = variant.option_values.select_related(
            "option_value",
            "option_value__option",
        )

        selected_options = {
            assignment.option_value.option.name:
            assignment.option_value.value
            for assignment in option_values
        }

        product_images = variant.product.order_images

        variant_image = next(
            (
                image
                for image in product_images
                if image.variant_id == variant.pk
            ),
            None,
        )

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
            or (product_images[0] if product_images else None)
        )
        
        order_lines.append({
            "cart_item": cart_item,
            "variant": variant,
            "unit_price": unit_price,
            "line_total": line_total,
            "selected_options": selected_options,
            "product_image": (
                selected_image.image.name
                if selected_image
                else ""
            ),
        })

        subtotal += line_total

    # Ensure the selected address belongs to this customer.
    try:
        address = Address.objects.select_related(
            "customer",
            "customer__user",
        ).get(
            pk=address_id,
            customer__user=user,
        )
    except (Address.DoesNotExist, ValueError, ValidationError) as exc:
        raise ValidationError(
            "Please select a valid saved delivery address."
        ) from exc

    # Validate delivery details and calculate the customer-facing fee.
    courier = None
    destination = None
    courier_fee = Decimal("0.00")
    handling_fee = Decimal("0.00")

    if delivery_method in (
        DeliveryMethod.COURIER_DELIVERY,
        DeliveryMethod.PARCELGRID,
    ):
        destination_query = CourierDestination.objects.select_related(
            "courier",
        ).filter(
            pk=destination_id,
            courier__is_active=True,
            is_active=True,
        )
        if delivery_method == DeliveryMethod.PARCELGRID:
            destination_query = destination_query.filter(
                courier__slug="parcelgrid",
            )

        try:
            destination = destination_query.get()
        except (
            CourierDestination.DoesNotExist,
            ValueError,
            ValidationError,
        ) as exc:
            raise ValidationError(
                "Please select a valid delivery destination."
            ) from exc

        # Reuse the delivery service to validate and calculate the fee.
        delivery_fee = get_destination_delivery_fee(destination.pk)
        courier = destination.courier
        courier_fee = destination.courier_fee
        handling_fee = destination.handling_fee

    elif delivery_method == DeliveryMethod.SHOP_COLLECTION:
        if destination_id:
            raise ValidationError(
                "Shop collection does not require a courier destination."
            )

        delivery_fee = get_shop_collection_fee()

    else:
        raise ValidationError("Please select a valid delivery method.")

    # Use the saved address as the recipient snapshot.
    customer_phone = (
        address.customer.phone_number
        or address.recipient_phone
    )

    order = Order.objects.create(
        customer=user,
        customer_name=address.recipient_name,
        customer_email=user.email,
        customer_phone=str(customer_phone),
        delivery_method=delivery_method,
        courier_destination=destination,
        courier_name=courier.name if courier else "",
        destination_name=(
            destination.destination_name if destination else ""
        ),
        destination_address=(
            destination.destination_address if destination else ""
        ),
        recipient_name=address.recipient_name,
        recipient_phone=str(address.recipient_phone),
        delivery_county=address.county,
        delivery_town=address.town,
        delivery_estate=address.estate,
        courier_fee=courier_fee,
        handling_fee=handling_fee,
        delivery_fee=delivery_fee,
        subtotal=subtotal,
        total=subtotal + delivery_fee,
        status=OrderStatus.PENDING_PAYMENT,
        reservation_expires_at=(
            reservation_created_at + timedelta(minutes=10)
        ),
    )

    # Save historical product details and reserve stock.
    order_items = []

    for line in order_lines:
        cart_item = line["cart_item"]
        variant = line["variant"]

        order_items.append(
            OrderItem(
                order=order,
                product=variant.product,
                variant=variant,
                product_name=variant.product.name,
                product_brand=variant.product.brand,
                sku=variant.sku,
                selected_options=line["selected_options"],
                product_image=line["product_image"],
                quantity=cart_item.quantity,
                unit_price=line["unit_price"],
                line_total=line["line_total"],
            )
        )


    OrderItem.objects.bulk_create(order_items)

    # The cart is cleared only if the entire transaction commits.
    CartItem.objects.filter(cart=cart).delete()
    transaction.on_commit(lambda: notify_order_received(order))

    return order
