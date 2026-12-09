from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.cart.models import CartItem
from apps.catalogue.models import Product, ProductVariant
from apps.cart.services import SESSION_CART_KEY


User = get_user_model()


class CartViewTests(TestCase):
    """Test shopping cart views for guests and authenticated customers."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="test-password",
        )

        self.product = Product.objects.create(
            name="Test Product",
            base_price=Decimal("1500.00"),
            status=Product.Status.ACTIVE,
        )

        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="TEST-SKU",
            stock_quantity=10,
            is_active=True,
        )

    def add_guest_item(self, quantity=2):
        session = self.client.session
        session[SESSION_CART_KEY] = {str(self.variant.pk): quantity}
        session.save()

    def add_customer_item(self, quantity=2):
        cart_response = self.client.post(
            reverse("cart:add"),
            {
                "variant_id": str(self.variant.pk),
                "quantity": quantity,
            },
        )
        self.assertEqual(cart_response.status_code, 302)

        return CartItem.objects.get(
            cart__user=self.user,
            variant=self.variant,
        )

    def test_guest_can_add_item(self):
        response = self.client.post(
            reverse("cart:add"),
            {
                "variant_id": str(self.variant.pk),
                "quantity": 2,
            },
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertEqual(
            self.client.session[SESSION_CART_KEY][str(self.variant.pk)],
            2,
        )

    def test_guest_can_update_item(self):
        self.add_guest_item()

        response = self.client.post(
            reverse("cart:update"),
            {
                "item_id": str(self.variant.pk),
                "quantity": 4,
            },
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertEqual(
            self.client.session[SESSION_CART_KEY][str(self.variant.pk)],
            4,
        )

    def test_guest_can_remove_item(self):
        self.add_guest_item()

        response = self.client.post(
            reverse("cart:remove"),
            {"item_id": str(self.variant.pk)},
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertNotIn(
            str(self.variant.pk),
            self.client.session.get(SESSION_CART_KEY, {}),
        )

    def test_guest_cart_displays_items_and_badge_quantity(self):
        self.add_guest_item(quantity=3)

        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Product")
        self.assertEqual(response.context["total_quantity"], 3)
        self.assertEqual(response.context["cart_quantity"], 3)

    def test_authenticated_customer_can_add_item(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("cart:add"),
            {
                "variant_id": str(self.variant.pk),
                "quantity": 2,
            },
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertTrue(
            CartItem.objects.filter(
                cart__user=self.user,
                variant=self.variant,
                quantity=2,
            ).exists()
        )

    def test_authenticated_customer_can_update_item(self):
        self.client.force_login(self.user)
        item = self.add_customer_item()

        response = self.client.post(
            reverse("cart:update"),
            {
                "item_id": str(item.pk),
                "quantity": 4,
            },
        )

        self.assertRedirects(response, reverse("cart:detail"))
        item.refresh_from_db()
        self.assertEqual(item.quantity, 4)

    def test_authenticated_customer_can_remove_item(self):
        self.client.force_login(self.user)
        item = self.add_customer_item()

        response = self.client.post(
            reverse("cart:remove"),
            {"item_id": str(item.pk)},
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertFalse(
            CartItem.objects.filter(pk=item.pk).exists()
        )

    def test_authenticated_cart_displays_items_and_badge_quantity(self):
        self.client.force_login(self.user)
        self.add_customer_item(quantity=3)

        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Product")
        self.assertEqual(response.context["total_quantity"], 3)
        self.assertEqual(response.context["cart_quantity"], 3)

    def test_reduced_stock_displays_warning(self):
        self.client.force_login(self.user)
        self.add_customer_item(quantity=4)

        self.variant.stock_quantity = 2
        self.variant.save(update_fields=["stock_quantity"])

        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Only 2 unit(s) are now available.")
        self.assertContains(response, 'max="2"')
        self.assertEqual(response.context["subtotal"], Decimal("0.00"))
        self.assertEqual(response.context["cart_quantity"], 4)

    def test_out_of_stock_item_remains_visible_and_can_be_removed(self):
        self.client.force_login(self.user)
        item = self.add_customer_item()

        self.variant.stock_quantity = 0
        self.variant.save(update_fields=["stock_quantity"])

        response = self.client.get(reverse("cart:detail"))

        self.assertContains(response, "This item is currently out of stock.")
        self.assertContains(response, "Remove")
        self.assertContains(response, "Not included in subtotal")
        self.assertEqual(response.context["cart_quantity"], 2)

        remove_response = self.client.post(
            reverse("cart:remove"),
            {"item_id": str(item.pk)},
        )

        self.assertRedirects(remove_response, reverse("cart:detail"))
        self.assertFalse(
            CartItem.objects.filter(pk=item.pk).exists()
        )

    def test_inactive_product_remains_visible_and_can_be_removed(self):
        self.client.force_login(self.user)
        item = self.add_customer_item()

        self.product.status = Product.Status.ARCHIVED
        self.product.save(update_fields=["status"])

        response = self.client.get(reverse("cart:detail"))

        self.assertContains(
            response,
            "This product option is no longer available.",
        )
        self.assertContains(response, "Remove")
        self.assertEqual(response.context["subtotal"], Decimal("0.00"))

        self.client.post(
            reverse("cart:remove"),
            {"item_id": str(item.pk)},
        )

        self.assertFalse(
            CartItem.objects.filter(pk=item.pk).exists()
        )
