
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.delivery.choices import DeliveryMethod
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, OrderItem, Payment
from apps.orders.payment_choices import PaymentMethod, PaymentStatus

User = get_user_model()


class CustomerOrderHistoryTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )

        self.other_user = User.objects.create_user(
            email="other@example.com",
            password="TestPassword123!",
        )

        self.order = Order.objects.create(
            customer=self.user,
            customer_name="Test Customer",
            customer_email=self.user.email,
            customer_phone="+254712345678",
            delivery_method=DeliveryMethod.SHOP_COLLECTION,
            recipient_name="Test Customer",
            recipient_phone="+254712345678",
            delivery_county="Nairobi",
            delivery_town="Nairobi",
            delivery_estate="Westlands",
            subtotal=Decimal("2500.00"),
            total=Decimal("2500.00"),
            status=OrderStatus.PAID,
        )

        self.item = OrderItem.objects.create(
            order=self.order,
            product_name="Classic Handbag",
            product_brand="Neat Designs",
            sku="ND-BAG-001",
            selected_options={"Colour": "Black"},
            quantity=1,
            unit_price=Decimal("2500.00"),
            line_total=Decimal("2500.00"),
        )

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(
            reverse("customers:orders")
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_customer_sees_own_orders(self):
        self.client.login(
            email="customer@example.com",
            password="TestPassword123!",
        )

        response = self.client.get(
            reverse("customers:orders")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.order_number)
        self.assertContains(response, "Classic Handbag")

    def test_customer_does_not_see_another_customers_orders(self):
        self.client.login(
            email="other@example.com",
            password="TestPassword123!",
        )

        response = self.client.get(
            reverse("customers:orders")
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.order.order_number)

    def test_customer_can_view_own_order_detail(self):
        self.client.login(
            email="customer@example.com",
            password="TestPassword123!",
        )

        response = self.client.get(
            reverse(
                "customers:order_detail",
                kwargs={"order_id": self.order.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.order_number)
        self.assertContains(response, "Classic Handbag")
        self.assertContains(response, "Westlands")

    def test_customer_cannot_view_another_customers_order(self):
        self.client.login(
            email="other@example.com",
            password="TestPassword123!",
        )

        response = self.client.get(
            reverse(
                "customers:order_detail",
                kwargs={"order_id": self.order.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_empty_order_history_displays_empty_state(self):
        self.client.login(
            email="other@example.com",
            password="TestPassword123!",
        )

        response = self.client.get(
            reverse("customers:orders")
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "You haven't placed any orders yet",
        )

    def test_order_detail_displays_latest_payment_status(self):
        Payment.objects.create(
            order=self.order,
            method=PaymentMethod.CARD,
            status=PaymentStatus.SUCCESSFUL,
            amount=Decimal("2500.00"),
            currency="KES",
            provider_reference="TEST-PAYMENT-001",
        )

        self.client.login(
            email="customer@example.com",
            password="TestPassword123!",
        )

        response = self.client.get(
            reverse(
                "customers:order_detail",
                kwargs={"order_id": self.order.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Successful")
        self.assertContains(response, "Card")
