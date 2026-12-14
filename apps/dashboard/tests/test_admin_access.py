from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse


class DashboardAdminAccessTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.main_admin = self.user_model.objects.create_superuser(
            email="main-admin@neatdesigns.co.ke",
            password="MainAdminPassword123!",
        )
        self.staff = self.user_model.objects.create_user(
            email="orders-staff@neatdesigns.co.ke",
            password="StaffPassword123!",
            is_staff=True,
        )
        self.customer = self.user_model.objects.create_user(
            email="customer@neatdesigns.co.ke",
            password="CustomerPassword123!",
        )

    def test_admin_root_redirects_anonymous_to_login(self):
        response = self.client.get("/admin/")

        self.assertRedirects(
            response,
            "/admin/dashboard/",
            fetch_redirect_response=False,
        )

    def test_dashboard_requires_custom_admin_login(self):
        response = self.client.get(reverse("dashboard:overview"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/admin/login/?next="))

    def test_customer_user_cannot_access_dashboard(self):
        self.client.force_login(self.customer)

        response = self.client.get(reverse("dashboard:overview"))

        self.assertEqual(response.status_code, 403)

    def test_deactivated_staff_cannot_access_dashboard(self):
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])
        self.client.force_login(self.staff)

        response = self.client.get(reverse("dashboard:overview"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/admin/login/?next="))

    def test_main_admin_can_login_through_custom_admin_login(self):
        response = self.client.post(
            reverse("dashboard:login"),
            {
                "username": self.main_admin.email,
                "password": "MainAdminPassword123!",
            },
        )

        self.assertRedirects(
            response,
            reverse("dashboard:overview"),
            fetch_redirect_response=False,
        )

    def test_old_dashboard_route_is_not_available(self):
        response = self.client.get("/dashboard/")

        self.assertEqual(response.status_code, 404)

    def test_staff_without_order_permission_cannot_view_orders(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("dashboard:orders"))

        self.assertEqual(response.status_code, 403)

    def test_staff_with_order_permission_can_view_orders(self):
        permission = Permission.objects.get(
            content_type__app_label="orders",
            codename="view_order",
        )
        self.staff.user_permissions.add(permission)
        self.client.force_login(self.staff)

        response = self.client.get(reverse("dashboard:orders"))

        self.assertEqual(response.status_code, 200)

    def test_only_superuser_can_open_staff_account_creation(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard:staff_account_create"))
        self.assertEqual(response.status_code, 403)

        self.client.force_login(self.main_admin)
        response = self.client.get(reverse("dashboard:staff_account_create"))
        self.assertEqual(response.status_code, 200)

    def test_main_admin_can_create_scoped_staff_account(self):
        self.client.force_login(self.main_admin)

        response = self.client.post(
            reverse("dashboard:staff_account_create"),
            {
                "email": "new-orders-staff@neatdesigns.co.ke",
                "first_name": "Order",
                "last_name": "Staff",
                "password1": "ScopedStaffPassword123!",
                "password2": "ScopedStaffPassword123!",
                "manage_orders": "on",
            },
        )

        self.assertRedirects(
            response,
            reverse("dashboard:staff_accounts"),
            fetch_redirect_response=False,
        )

        created = self.user_model.objects.get(
            email="new-orders-staff@neatdesigns.co.ke",
        )
        self.assertTrue(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertTrue(created.has_perm("orders.view_order"))
        self.assertTrue(created.has_perm("orders.change_order"))
        self.assertFalse(created.has_perm("catalogue.view_product"))

    def test_django_admin_url_is_not_available(self):
        self.client.force_login(self.main_admin)

        response = self.client.get("/admin/")

        self.assertRedirects(
            response,
            "/admin/dashboard/",
            fetch_redirect_response=False,
        )
