
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cart.models import Cart, CartItem
from apps.catalogue.models import Product, ProductVariant
from apps.customers.models import Address
from apps.delivery.choices import DeliveryMethod
from apps.orders.choices import OrderStatus
from apps.orders.services import create_order_from_cart
from apps.orders.services.fulfilment_service import (
    transition_order_status,
)


User = get_user_model()


class OrderFulfilmentServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="fulfilment@example.com",
            password="TestPassword123!",
        )

        self.address = Address.objects.create(
            customer=self.user.customer_profile,
            recipient_name="Test Customer",
            recipient_phone="+254712345678",
            county="Kiambu",
            town="Ruiru",
            estate="Gwa Kairo",
        )

        product = Product.objects.create(
            name="Test Handbag",
            brand="Neat Designs",
            base_price=Decimal("1500.00"),
            status=Product.Status.ACTIVE,
        )

        variant = ProductVariant.objects.create(
            product=product,
            sku="ND-TEST-001",
            price_override=Decimal("1500.00"),
            stock_quantity=10,
            is_active=True,
        )

        cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=cart,
            variant=variant,
            quantity=1,
            unit_price=Decimal("1500.00"),
        )

        self.order = create_order_from_cart(
            user=self.user,
            address_id=self.address.pk,
            delivery_method=DeliveryMethod.SHOP_COLLECTION,
        )

    def test_paid_order_can_move_to_processing(self):
        self.order.status = OrderStatus.PAID
        self.order.save(update_fields=["status"])

        updated_order = transition_order_status(
            self.order.pk,
            target_status=OrderStatus.PROCESSING,
        )

        self.assertEqual(
            updated_order.status,
            OrderStatus.PROCESSING,
        )

    def test_processing_order_can_move_to_dispatched(self):
        self.order.status = OrderStatus.PROCESSING
        self.order.save(update_fields=["status"])

        updated_order = transition_order_status(
            self.order.pk,
            target_status=OrderStatus.DISPATCHED,
        )

        self.assertEqual(
            updated_order.status,
            OrderStatus.DISPATCHED,
        )

    def test_dispatched_order_can_move_to_delivered(self):
        self.order.status = OrderStatus.DISPATCHED
        self.order.save(update_fields=["status"])

        updated_order = transition_order_status(
            self.order.pk,
            target_status=OrderStatus.DELIVERED,
        )

        self.assertEqual(
            updated_order.status,
            OrderStatus.DELIVERED,
        )

    def test_pending_payment_order_cannot_enter_fulfilment(self):
        with self.assertRaises(ValidationError):
            transition_order_status(
                self.order.pk,
                target_status=OrderStatus.PROCESSING,
            )

    def test_order_cannot_skip_fulfilment_steps(self):
        self.order.status = OrderStatus.PAID
        self.order.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            transition_order_status(
                self.order.pk,
                target_status=OrderStatus.DISPATCHED,
            )

    def test_order_cannot_move_backwards(self):
        self.order.status = OrderStatus.DISPATCHED
        self.order.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            transition_order_status(
                self.order.pk,
                target_status=OrderStatus.PROCESSING,
            )

    @patch(
        "apps.orders.services.fulfilment_service.notify_fulfilment_status"
    )
    def test_notification_runs_after_processing_commit(self, mock_notify):
        self.order.status = OrderStatus.PAID
        self.order.save(update_fields=["status"])

        with self.captureOnCommitCallbacks(execute=True):
            updated = transition_order_status(
                self.order.pk,
                target_status=OrderStatus.PROCESSING,
            )

        mock_notify.assert_called_once()
        self.assertEqual(updated.status, OrderStatus.PROCESSING)

    @patch(
        "apps.orders.services.fulfilment_service.notify_fulfilment_status"
    )
    def test_notification_is_not_registered_when_transition_is_invalid(
        self,
        mock_notify,
    ):
        with self.assertRaises(ValidationError):
            transition_order_status(
                self.order.pk,
                target_status=OrderStatus.PROCESSING,
            )

        mock_notify.assert_not_called()
