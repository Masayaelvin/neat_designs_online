
from decimal import Decimal

from django.core.exceptions import ValidationError

from apps.delivery.choices import DeliveryMethod
from apps.delivery.models import CourierDestination


def get_delivery_options():
    """Return the delivery methods available to customers."""
    return [
        {
            "code": DeliveryMethod.PARCELGRID,
            "name": DeliveryMethod.PARCELGRID.label,
        },
        {
            "code": DeliveryMethod.SHOP_COLLECTION,
            "name": DeliveryMethod.SHOP_COLLECTION.label,
        },
        {
            "code": DeliveryMethod.MANUAL_QUOTE,
            "name": DeliveryMethod.MANUAL_QUOTE.label,
        },
    ]


def get_destination_delivery_fee(destination_id):
    """Return the customer-facing fee for an active destination."""
    try:
        destination = CourierDestination.objects.select_related(
            "courier"
        ).get(
            pk=destination_id,
            is_active=True,
            courier__is_active=True,
        )
    except CourierDestination.DoesNotExist as exc:
        raise ValidationError(
            "The selected delivery destination is unavailable."
        ) from exc

    return destination.customer_delivery_fee


def get_shop_collection_fee():
    """Return the fee for collecting an order from our shop."""
    return Decimal("0.00")
