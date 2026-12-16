
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Prefetch

from apps.delivery.choices import DeliveryMethod
from apps.delivery.models import Courier, CourierDestination


def get_delivery_options():
    """Return active courier services and built-in collection options."""
    couriers = Courier.objects.filter(is_active=True).prefetch_related(
        Prefetch(
            "destinations",
            queryset=CourierDestination.objects.filter(is_active=True).order_by(
                "display_order",
                "county",
                "town",
                "destination_name",
            ),
        )
    )

    options = []
    for courier in couriers:
        destinations = list(courier.destinations.all())
        options.append(
            {
                "code": DeliveryMethod.COURIER_DELIVERY,
                "name": courier.name,
                "courier_id": str(courier.pk),
                "destinations": destinations,
                "available": bool(destinations),
            }
        )

    options.extend(
        [
            {
                "code": DeliveryMethod.SHOP_COLLECTION,
                "name": DeliveryMethod.SHOP_COLLECTION.label,
                "available": True,
            },
            {
                "code": DeliveryMethod.MANUAL_QUOTE,
                "name": DeliveryMethod.MANUAL_QUOTE.label,
                "available": False,
            },
        ]
    )
    return options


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
