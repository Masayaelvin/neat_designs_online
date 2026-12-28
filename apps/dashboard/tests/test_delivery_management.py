from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from apps.delivery.models import Courier, CourierDestination


class DeliveryManagementTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.admin = self.user_model.objects.create_superuser(
            email="delivery-admin@neatdesigns.co.ke",
            password="DeliveryAdminPassword123!",
        )
        self.client.force_login(self.admin)

    def test_delivery_dashboard_lists_options(self):
        courier = Courier.objects.create(name="ParcelGrid")
        CourierDestination.objects.create(
            courier=courier,
            county="Nairobi",
            town="Westlands",
            destination_name="Westlands office",
            courier_fee=Decimal("100.00"),
            handling_fee=Decimal("60.00"),
        )

        response = self.client.get(reverse("dashboard:delivery"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Delivery options")
        self.assertContains(response, "ParcelGrid")
        self.assertContains(response, "not currently available at checkout")

    def test_staff_needs_model_permissions_to_manage_delivery(self):
        staff = self.user_model.objects.create_user(
            email="delivery-viewer@neatdesigns.co.ke",
            password="DeliveryViewerPassword123!",
            is_staff=True,
        )
        view_permission = Permission.objects.get(
            content_type__app_label="delivery",
            codename="view_courier",
        )
        staff.user_permissions.add(view_permission)
        self.client.force_login(staff)

        response = self.client.get(reverse("dashboard:delivery"))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("dashboard:delivery_service_create"),
            {"name": "ParcelGrid", "is_active": "on"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Courier.objects.exists())

    def test_dashboard_creates_courier_and_destination(self):
        response = self.client.post(
            reverse("dashboard:delivery_service_create"),
            {
                "name": "ParcelGrid",
                "description": "Parcel collection",
                "is_active": "on",
            },
        )

        self.assertRedirects(
            response,
            reverse("dashboard:delivery"),
            fetch_redirect_response=False,
        )
        courier = Courier.objects.get(slug="parcelgrid")

        response = self.client.post(
            reverse("dashboard:delivery_destination_create"),
            {
                "courier": str(courier.pk),
                "county": "Nairobi",
                "town": "Westlands",
                "destination_name": "Westlands office",
                "destination_address": "Waiyaki Way",
                "courier_fee": "100.00",
                "handling_fee": "60.00",
                "estimated_delivery_days": "2",
                "display_order": "0",
                "is_active": "on",
            },
        )

        self.assertRedirects(
            response,
            reverse("dashboard:delivery"),
            fetch_redirect_response=False,
        )
        destination = CourierDestination.objects.get(
            courier=courier,
            destination_name="Westlands office",
        )
        self.assertEqual(destination.customer_delivery_fee, Decimal("160.00"))

    def test_destination_can_be_deactivated(self):
        courier = Courier.objects.create(name="ParcelGrid")
        destination = CourierDestination.objects.create(
            courier=courier,
            county="Nairobi",
            town="Westlands",
            destination_name="Westlands office",
            courier_fee=Decimal("100.00"),
            handling_fee=Decimal("60.00"),
        )

        response = self.client.post(
            reverse(
                "dashboard:delivery_destination_toggle",
                kwargs={"destination_id": destination.pk},
            )
        )

        self.assertRedirects(
            response,
            reverse("dashboard:delivery"),
            fetch_redirect_response=False,
        )
        destination.refresh_from_db()
        self.assertFalse(destination.is_active)

    def test_negative_destination_fee_is_rejected(self):
        courier = Courier.objects.create(name="ParcelGrid")

        response = self.client.post(
            reverse("dashboard:delivery_destination_create"),
            {
                "courier": str(courier.pk),
                "county": "Nairobi",
                "town": "Westlands",
                "destination_name": "Westlands office",
                "destination_address": "",
                "courier_fee": "-1.00",
                "handling_fee": "60.00",
                "estimated_delivery_days": "",
                "display_order": "0",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "Ensure this value is greater than or equal to 0."
        )
        self.assertFalse(CourierDestination.objects.exists())
