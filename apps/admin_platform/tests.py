from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.catalogue.models import Category, Product
from apps.customers.models import CustomerProfile
from apps.delivery.choices import DeliveryMethod
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, Payment
from apps.orders.payment_choices import PaymentMethod, PaymentStatus
from .dashboard import build_dashboard_context


User = get_user_model()


class AdminAccessTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            email="staff@example.com",
            password="StaffPassword123!",
            is_staff=True,
        )
        self.customer = User.objects.create_user(
            email="customer@example.com",
            password="CustomerPassword123!",
        )

    def test_anonymous_users_are_redirected_to_admin_login(self):
        response = self.client.get("/admin/")

        self.assertRedirects(
            response,
            "/admin/login/?next=/admin/",
            fetch_redirect_response=False,
        )

    def test_non_staff_users_cannot_access_admin(self):
        self.client.force_login(self.customer)

        response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_staff_login_uses_custom_admin_template(self):
        response = self.client.get("/admin/login/")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "admin/login.html")
        self.assertContains(response, "NEAT DESIGNS")
        self.assertContains(response, "Designing Elegance. Tailored for You.")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertNotContains(response, ">Log in</h1>")

    def test_invalid_staff_login_shows_authentication_error(self):
        response = self.client.post(
            "/admin/login/",
            {
                "username": self.staff.email,
                "password": "incorrect-password",
                "next": "/admin/",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter the correct email")

    def test_staff_login_redirects_to_the_admin_dashboard(self):
        response = self.client.post(
            "/admin/login/",
            {
                "username": self.staff.email,
                "password": "StaffPassword123!",
                "next": "/admin/",
            },
        )

        self.assertRedirects(
            response,
            "/admin/",
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_staff_without_model_permissions_gets_empty_dashboard(self):
        self.client.force_login(self.staff)

        response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Business overview")
        self.assertNotContains(response, "Products")

    def test_order_staff_cannot_open_catalogue_admin_directly(self):
        call_command("setup_admin_roles", verbosity=0)
        group = Group.objects.get(name="Order Staff")
        self.staff.groups.add(group)
        self.client.force_login(self.staff)

        response = self.client.get("/admin/catalogue/product/")

        self.assertEqual(response.status_code, 403)

    def test_only_superusers_can_manage_staff_accounts(self):
        self.client.force_login(self.staff)
        response = self.client.get("/admin/accounts/user/")
        self.assertEqual(response.status_code, 403)

        root = User.objects.create_superuser(
            email="root@example.com",
            password="RootPassword123!",
        )
        self.client.force_login(root)
        response = self.client.get("/admin/accounts/user/add/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="email"')


class DashboardTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="AdminPassword123!",
        )

    def make_order(self, *, status, email, total):
        return Order.objects.create(
            customer_name="Dashboard Customer",
            customer_email=email,
            customer_phone="+254700000000",
            delivery_method=DeliveryMethod.SHOP_COLLECTION,
            status=status,
            total=Decimal(total),
            currency="KES",
        )

    def test_empty_database_dashboard_has_zero_metrics_and_empty_states(self):
        self.client.force_login(self.admin)

        response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["product_count"], 0)
        self.assertEqual(response.context["order_count"], 0)
        self.assertEqual(response.context["customer_count"], 0)
        self.assertEqual(response.content.count(b"<h1"), 1)
        self.assertContains(
            response,
            "No orders were placed in this date range.",
        )
        self.assertContains(
            response,
            "No received payments in this date range.",
        )

    def test_dashboard_uses_records_and_counts_only_captured_payments(self):
        Product.objects.create(
            name="Active product",
            base_price=Decimal("100.00"),
            status=Product.Status.ACTIVE,
        )
        Product.objects.create(
            name="Draft product",
            status=Product.Status.DRAFT,
        )
        Category.objects.create(name="Accessories")
        User.objects.create_user(
            email="buyer@example.com",
            password="BuyerPassword123!",
        )
        paid_order = self.make_order(
            status=OrderStatus.PAID,
            email="buyer@example.com",
            total="75.00",
        )
        cancelled_order = self.make_order(
            status=OrderStatus.CANCELLED,
            email="buyer@example.com",
            total="40.00",
        )
        Payment.objects.create(
            order=paid_order,
            method=PaymentMethod.MPESA,
            status=PaymentStatus.SUCCESSFUL,
            amount=Decimal("75.00"),
        )
        Payment.objects.create(
            order=cancelled_order,
            method=PaymentMethod.MPESA,
            status=PaymentStatus.SUCCESSFUL,
            amount=Decimal("40.00"),
        )
        Payment.objects.create(
            order=paid_order,
            method=PaymentMethod.CARD,
            status=PaymentStatus.PENDING,
            amount=Decimal("75.00"),
        )
        self.client.force_login(self.admin)

        response = self.client.get("/admin/?range=7d")

        self.assertEqual(response.context["product_count"], 2)
        self.assertEqual(response.context["product_counts"]["active"], 1)
        self.assertEqual(response.context["category_count"], 1)
        self.assertEqual(response.context["order_count"], 2)
        self.assertEqual(response.context["customer_count"], 1)
        self.assertEqual(response.context["payment_count"], 3)
        self.assertEqual(response.context["successful_payment_count"], 2)
        self.assertEqual(
            response.context["revenue_by_currency"],
            [{"currency": "KES", "total": Decimal("75.00")}],
        )

    def test_date_range_filters_orders_payments_and_customer_signups(self):
        order = self.make_order(
            status=OrderStatus.PAID,
            email="older@example.com",
            total="20.00",
        )
        old_date = timezone.now() - timedelta(days=12)
        Order.objects.filter(pk=order.pk).update(created_at=old_date)
        payment = Payment.objects.create(
            order=order,
            method=PaymentMethod.MPESA,
            status=PaymentStatus.SUCCESSFUL,
            amount=Decimal("20.00"),
        )
        Payment.objects.filter(pk=payment.pk).update(created_at=old_date)
        customer = User.objects.create_user(
            email="older@example.com",
            password="BuyerPassword123!",
        )
        CustomerProfile.objects.filter(
            pk=customer.customer_profile.pk,
        ).update(created_at=old_date)
        context = build_dashboard_context(self.admin, "7d")

        self.assertEqual(context["order_count"], 0)
        self.assertEqual(context["payment_count"], 0)
        self.assertEqual(context["new_customer_count"], 0)

        context = build_dashboard_context(self.admin, "30d")

        self.assertEqual(context["order_count"], 1)
        self.assertEqual(context["payment_count"], 1)
        self.assertEqual(context["new_customer_count"], 1)

    def test_dashboard_does_not_expose_catalogue_data_to_order_staff(self):
        call_command("setup_admin_roles", verbosity=0)
        Product.objects.create(name="Restricted catalogue item")
        staff = User.objects.create_user(
            email="orders@example.com",
            password="StaffPassword123!",
            is_staff=True,
        )
        staff.groups.add(Group.objects.get(name="Order Staff"))

        context = build_dashboard_context(staff, "30d")

        self.assertFalse(context["visible"]["catalogue"])
        self.assertEqual(context["product_counts"], {})
        self.assertEqual(context["product_count"], 0)


class AdminRoleSetupTests(TestCase):
    def test_role_setup_is_repeatable_and_does_not_grant_deletion(self):
        call_command("setup_admin_roles", verbosity=0)
        call_command("setup_admin_roles", verbosity=0)

        order_staff = Group.objects.get(name="Order Staff")
        self.assertTrue(order_staff.permissions.filter(
            content_type__app_label="orders",
            codename="change_order",
        ).exists())
        self.assertTrue(order_staff.permissions.filter(
            content_type__app_label="customers",
            codename="view_address",
        ).exists())
        self.assertFalse(order_staff.permissions.filter(
            content_type__app_label="catalogue",
            codename="view_product",
        ).exists())
        self.assertFalse(order_staff.permissions.filter(
            content_type__app_label="orders",
            codename="delete_order",
        ).exists())
        self.assertFalse(order_staff.permissions.filter(
            content_type__app_label="orders",
            codename="add_order",
        ).exists())

    def test_setup_preserves_manual_permissions_without_replace(self):
        call_command("setup_admin_roles", verbosity=0)
        manager = Group.objects.get(name="Manager")
        custom_permission = Permission.objects.get(
            content_type__app_label="auth",
            codename="change_group",
        )
        manager.permissions.add(custom_permission)

        call_command("setup_admin_roles", verbosity=0)
        self.assertTrue(
            manager.permissions.filter(pk=custom_permission.pk).exists()
        )

        call_command("setup_admin_roles", replace=True, verbosity=0)
        self.assertFalse(
            manager.permissions.filter(pk=custom_permission.pk).exists()
        )

    def test_superuser_permissions_are_separate_from_admin_role(self):
        call_command("setup_admin_roles", verbosity=0)
        admin_group = Group.objects.get(name="Admin")
        self.assertFalse(admin_group.permissions.filter(
            content_type__app_label="auth",
            codename="add_group",
        ).exists())

        superuser = User.objects.create_superuser(
            email="root@example.com",
            password="RootPassword123!",
        )
        self.assertTrue(superuser.is_superuser)
        self.assertTrue(superuser.has_perm("auth.add_group"))
