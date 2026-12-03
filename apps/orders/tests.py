from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.cart.models import Cart, CartItem
from apps.catalogue.models import Product, ProductVariant
from apps.customers.models import Address
from apps.delivery.choices import DeliveryMethod
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, OrderItem
from apps.orders.services import create_order_from_cart


User = get_user_model()


class CreateOrderFromCartTests(TestCase):
    """Tests for creating orders from authenticated customer carts."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )

        self.profile = self.user.customer_profile

        self.address = Address.objects.create(
            customer=self.profile,
            recipient_name="Test Customer",
            recipient_phone="+254712345678",
            county="Kiambu",
            town="Ruiru",
            estate="Gwa Kairo",
        )

        self.product = Product.objects.create(
            name="Classic Ladies Handbag",
            brand="Neat Designs",
            base_price=Decimal("1500.00"),
            status=Product.Status.ACTIVE,
        )

        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="ND-BAG-001",
            price_override=Decimal("1800.00"),
            stock_quantity=10,
            is_active=True,
        )

        self.cart = Cart.objects.create(user=self.user)

        self.cart_item = CartItem.objects.create(
            cart=self.cart,
            variant=self.variant,
            quantity=2,
            unit_price=Decimal("1500.00"),
        )

    def create_shop_collection_order(self):
        """Create an order using the shop collection delivery method."""
        return create_order_from_cart(
            user=self.user,
            address_id=self.address.pk,
            delivery_method=DeliveryMethod.SHOP_COLLECTION,
        )

    def test_creates_order_successfully(self):
        order = self.create_shop_collection_order()

        self.assertEqual(order.customer, self.user)
        self.assertEqual(
            order.delivery_method,
            DeliveryMethod.SHOP_COLLECTION,
        )
        self.assertEqual(order.status, OrderStatus.PENDING_PAYMENT)
        self.assertTrue(order.order_number.startswith("ND-"))

        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(order.items.count(), 1)

    def test_uses_current_variant_price_not_cart_price(self):
        order = self.create_shop_collection_order()

        order_item = order.items.get()

        self.assertEqual(
            order_item.unit_price,
            Decimal("1800.00"),
        )
        self.assertEqual(
            order_item.line_total,
            Decimal("3600.00"),
        )
        self.assertEqual(
            order.subtotal,
            Decimal("3600.00"),
        )
        self.assertEqual(
            order.total,
            Decimal("3600.00"),
        )

    def test_saves_product_details_as_order_snapshot(self):
        order = self.create_shop_collection_order()

        order_item = order.items.get()

        self.assertEqual(
            order_item.product_name,
            "Classic Ladies Handbag",
        )
        self.assertEqual(order_item.product_brand, "Neat Designs")
        self.assertEqual(order_item.sku, "ND-BAG-001")
        self.assertEqual(order_item.quantity, 2)

    def test_deducts_stock_after_order_creation(self):
        self.create_shop_collection_order()

        self.variant.refresh_from_db()

        self.assertEqual(self.variant.stock_quantity, 8)

    def test_clears_cart_after_order_creation(self):
        self.create_shop_collection_order()

        self.assertFalse(
            CartItem.objects.filter(cart=self.cart).exists()
        )

    def test_rejects_insufficient_stock(self):
        self.variant.stock_quantity = 1
        self.variant.save(update_fields=["stock_quantity"])

        with self.assertRaises(ValidationError):
            self.create_shop_collection_order()

        self.assertEqual(Order.objects.count(), 0)
        self.assertTrue(
            CartItem.objects.filter(pk=self.cart_item.pk).exists()
        )

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 1)

    def test_rejects_inactive_product(self):
        self.product.status = Product.Status.ARCHIVED
        self.product.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            self.create_shop_collection_order()

        self.assertEqual(Order.objects.count(), 0)

    def test_rejects_address_belonging_to_another_customer(self):
        another_user = User.objects.create_user(
            email="another@example.com",
            password="TestPassword123!",
        )

        another_address = Address.objects.create(
            customer=another_user.customer_profile,
            recipient_name="Another Customer",
            recipient_phone="+254712345679",
            county="Nairobi",
            town="Nairobi",
            estate="Westlands",
        )

        with self.assertRaises(ValidationError):
            create_order_from_cart(
                user=self.user,
                address_id=another_address.pk,
                delivery_method=DeliveryMethod.SHOP_COLLECTION,
            )

        self.assertEqual(Order.objects.count(), 0)

    def test_rejects_empty_cart(self):
        self.cart_item.delete()

        with self.assertRaises(ValidationError):
            self.create_shop_collection_order()

        self.assertEqual(Order.objects.count(), 0)