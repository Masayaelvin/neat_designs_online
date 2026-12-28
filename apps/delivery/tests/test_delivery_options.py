from decimal import Decimal

from django.test import TestCase

from apps.delivery.choices import DeliveryMethod
from apps.delivery.models import Courier, CourierDestination
from apps.delivery.services.delivery_service import get_delivery_options


class DeliveryOptionsTests(TestCase):
    def test_only_active_couriers_are_offered_with_active_destinations(self):
        courier = Courier.objects.create(name="Swift Courier")
        CourierDestination.objects.create(
            courier=courier,
            county="Nairobi",
            town="Westlands",
            destination_name="Active destination",
            courier_fee=Decimal("100.00"),
            handling_fee=Decimal("60.00"),
        )
        CourierDestination.objects.create(
            courier=courier,
            county="Nairobi",
            town="Kilimani",
            destination_name="Inactive destination",
            courier_fee=Decimal("100.00"),
            handling_fee=Decimal("60.00"),
            is_active=False,
        )
        courier_without_destinations = Courier.objects.create(name="New Courier")
        inactive_courier = Courier.objects.create(
            name="Inactive Courier",
            is_active=False,
        )
        CourierDestination.objects.create(
            courier=inactive_courier,
            county="Nairobi",
            town="CBD",
            destination_name="Inactive courier destination",
            courier_fee=Decimal("100.00"),
            handling_fee=Decimal("60.00"),
        )

        options = get_delivery_options()
        courier_options = {
            option["name"]: option
            for option in options
            if option["code"] == DeliveryMethod.COURIER_DELIVERY
        }

        self.assertIn(courier.name, courier_options)
        self.assertTrue(courier_options[courier.name]["available"])
        self.assertEqual(
            [
                destination.destination_name
                for destination in courier_options[courier.name]["destinations"]
            ],
            ["Active destination"],
        )
        self.assertIn(courier_without_destinations.name, courier_options)
        self.assertFalse(
            courier_options[courier_without_destinations.name]["available"]
        )
        self.assertNotIn(inactive_courier.name, courier_options)
        self.assertTrue(
            next(
                option["available"]
                for option in options
                if option["code"] == DeliveryMethod.SHOP_COLLECTION
            )
        )
