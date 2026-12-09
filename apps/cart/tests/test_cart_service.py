
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.core.exceptions import ValidationError
from django.test import Client, RequestFactory, TestCase
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware

from apps.cart.models import Cart, CartItem
from apps.cart.services import (
    SESSION_CART_KEY,
    add_item,
    merge_guest_cart,
    remove_item,
    update_item,
)
from apps.catalogue.models import Product, ProductVariant


User = get_user_model()


class CartTestMixin:
    """Shared setup helpers for cart service tests."""

    def create_user(self, email="customer@example.com"):
        return User.objects.create_user(
            email=email,
            password="test-password",
        )

    def create_product(self, name="Test Product"):
        return Product.objects.create(
            name=name,
            base_price=Decimal("1500.00"),
            status=Product.Status.ACTIVE,
        )

    def create_variant(
        self,
        product=None,
        sku="TEST-SKU",
        stock=10,
        price_override=None,
    ):
        if product is None:
            product = self.create_product()

        return ProductVariant.objects.create(
            product=product,
            sku=sku,
            stock_quantity=stock,
            price_override=price_override,
            is_active=True,
        )

    def create_request(self, user=None):
        request = RequestFactory().get("/")
        request.session = SessionStore()
        request.user = user or self.create_anonymous_user()
        return request

    @staticmethod
    def create_anonymous_user():
        from django.contrib.auth.models import AnonymousUser

        return AnonymousUser()


class GuestCartTests(CartTestMixin, TestCase):
    """Test cart operations for customers who are not logged in."""

    def setUp(self):
        self.variant = self.create_variant()
        self.request = self.create_request()

    def test_add_item_to_guest_cart(self):
        result = add_item(self.request, self.variant.pk, 2)

        self.assertEqual(result["quantity"], 2)
        self.assertEqual(
            self.request.session[SESSION_CART_KEY][str(self.variant.pk)],
            2,
        )

    def test_adding_same_variant_increases_quantity(self):
        add_item(self.request, self.variant.pk, 2)
        result = add_item(self.request, self.variant.pk, 3)

        self.assertEqual(result["quantity"], 5)

    def test_guest_cart_rejects_quantity_above_stock(self):
        with self.assertRaises(ValidationError):
            add_item(self.request, self.variant.pk, 11)

    def test_guest_cart_rejects_fractional_quantity(self):
        with self.assertRaises(ValidationError):
            add_item(self.request, self.variant.pk, 1.5)

    def test_update_guest_cart_item(self):
        add_item(self.request, self.variant.pk, 2)

        result = update_item(
            self.request,
            self.variant.pk,
            4,
        )

        self.assertEqual(result["quantity"], 4)

    def test_remove_guest_cart_item(self):
        add_item(self.request, self.variant.pk, 2)

        remove_item(self.request, self.variant.pk)

        self.assertNotIn(
            str(self.variant.pk),
            self.request.session[SESSION_CART_KEY],
        )


class AuthenticatedCartTests(CartTestMixin, TestCase):
    """Test persistent cart operations for authenticated customers."""

    def setUp(self):
        self.user = self.create_user()
        self.variant = self.create_variant()
        self.request = self.create_request(self.user)

    def test_add_item_creates_persistent_cart(self):
        item = add_item(self.request, self.variant.pk, 2)

        self.assertIsInstance(item, CartItem)
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.unit_price, Decimal("1500.00"))
        self.assertTrue(Cart.objects.filter(user=self.user).exists())

    def test_adding_same_variant_increases_quantity(self):
        add_item(self.request, self.variant.pk, 2)
        item = add_item(self.request, self.variant.pk, 3)

        self.assertEqual(item.quantity, 5)
        self.assertEqual(
            CartItem.objects.filter(cart__user=self.user).count(),
            1,
        )

    def test_update_item_refreshes_price_snapshot(self):
        item = add_item(self.request, self.variant.pk, 2)

        self.variant.price_override = Decimal("1200.00")
        self.variant.save(update_fields=["price_override"])

        updated_item = update_item(
            self.request,
            item.pk,
            3,
        )

        self.assertEqual(updated_item.quantity, 3)
        self.assertEqual(
            updated_item.unit_price,
            Decimal("1200.00"),
        )

    def test_authenticated_cart_rejects_quantity_above_stock(self):
        with self.assertRaises(ValidationError):
            add_item(self.request, self.variant.pk, 11)

    def test_update_rejects_quantity_above_stock(self):
        item = add_item(self.request, self.variant.pk, 2)

        with self.assertRaises(ValidationError):
            update_item(self.request, item.pk, 11)

    def test_remove_authenticated_cart_item(self):
        item = add_item(self.request, self.variant.pk, 2)

        remove_item(self.request, item.pk)

        self.assertFalse(
            CartItem.objects.filter(pk=item.pk).exists()
        )

    def test_cart_subtotal_and_quantity(self):
        add_item(self.request, self.variant.pk, 3)

        cart = Cart.objects.get(user=self.user)

        self.assertEqual(cart.total_quantity, 3)
        self.assertEqual(cart.subtotal, Decimal("4500.00"))


class GuestCartMergeTests(CartTestMixin, TestCase):
    """Test merging guest cart contents into an account cart."""

    def setUp(self):
        self.user = self.create_user()
        self.variant = self.create_variant(
            sku="MERGE-SKU",
            stock=5,
        )
        self.session = SessionStore()

    def test_merge_creates_account_cart_items(self):
        self.session[SESSION_CART_KEY] = {
            str(self.variant.pk): 2,
        }
        self.session.save()

        with self.captureOnCommitCallbacks(execute=True):
            messages = merge_guest_cart(self.user, self.session)

        item = CartItem.objects.get(
            cart__user=self.user,
            variant=self.variant,
        )

        self.assertEqual(item.quantity, 2)
        self.assertEqual(messages, [])
        self.assertNotIn(SESSION_CART_KEY, self.session)

    def test_merge_combines_existing_and_guest_quantities(self):
        cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=cart,
            variant=self.variant,
            quantity=2,
            unit_price=self.variant.effective_price,
        )

        self.session[SESSION_CART_KEY] = {
            str(self.variant.pk): 1,
        }
        self.session.save()

        with self.captureOnCommitCallbacks(execute=True):
            merge_guest_cart(self.user, self.session)

        item = CartItem.objects.get(cart=cart, variant=self.variant)

        self.assertEqual(item.quantity, 3)

    def test_merge_caps_quantity_at_available_stock(self):
        cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=cart,
            variant=self.variant,
            quantity=4,
            unit_price=self.variant.effective_price,
        )

        self.session[SESSION_CART_KEY] = {
            str(self.variant.pk): 3,
        }
        self.session.save()

        with self.captureOnCommitCallbacks(execute=True):
            messages = merge_guest_cart(self.user, self.session)

        item = CartItem.objects.get(cart=cart, variant=self.variant)

        self.assertEqual(item.quantity, 5)
        self.assertTrue(messages)

    def test_merge_skips_unavailable_variants(self):
        self.variant.is_active = False
        self.variant.save(update_fields=["is_active"])

        self.session[SESSION_CART_KEY] = {
            str(self.variant.pk): 2,
        }
        self.session.save()

        with self.captureOnCommitCallbacks(execute=True):
            messages = merge_guest_cart(self.user, self.session)

        self.assertFalse(
            CartItem.objects.filter(cart__user=self.user).exists()
        )
        self.assertTrue(messages)
        self.assertNotIn(SESSION_CART_KEY, self.session)

    def test_merge_refreshes_existing_item_price(self):
        cart = Cart.objects.create(user=self.user)

        CartItem.objects.create(
            cart=cart,
            variant=self.variant,
            quantity=1,
            unit_price=Decimal("2000.00"),
        )

        self.variant.price_override = Decimal("1250.00")
        self.variant.save(update_fields=["price_override"])

        self.session[SESSION_CART_KEY] = {
            str(self.variant.pk): 1,
        }
        self.session.save()

        with self.captureOnCommitCallbacks(execute=True):
            merge_guest_cart(self.user, self.session)

        item = CartItem.objects.get(cart=cart, variant=self.variant)

        self.assertEqual(item.unit_price, Decimal("1250.00"))


class CartLoginSignalTests(CartTestMixin, TestCase):
    """Verify that a guest cart is merged when a customer logs in."""

    def test_guest_cart_merges_after_login(self):
        from django.contrib.auth.signals import user_logged_in
        from django.contrib.messages.storage.fallback import FallbackStorage

        user = self.create_user()
        variant = self.create_variant()

        request = RequestFactory().get("/")
        request.session = SessionStore()

        request.session[SESSION_CART_KEY] = {
            str(variant.pk): 2,
        }

        request._messages = FallbackStorage(request)

        with self.captureOnCommitCallbacks(execute=True):
            user_logged_in.send(
                sender=user.__class__,
                request=request,
                user=user,
            )

        item = CartItem.objects.get(
            cart__user=user,
            variant=variant,
        )

        self.assertEqual(item.quantity, 2)
        self.assertNotIn(SESSION_CART_KEY, request.session)