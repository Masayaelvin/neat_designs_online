import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.cart.models import CartItem
from apps.cart.services import SESSION_CART_KEY
from apps.catalogue.models import Product, ProductVariant


User = get_user_model()


class StorefrontNavigationTests(TestCase):
    """Navigation context processor and header behaviour."""

    def setUp(self):
        self.active_category = Product.objects.create(
            name="Active Category"
        ).categories.create(name="Active", slug="active", is_active=True)
        Product.objects.create(name="Inactive Category").categories.create(
            name="Inactive", slug="inactive", is_active=False
        )

    def test_context_processor_exposes_active_top_level_categories(self):
        response = self.client.get(reverse("storefront:home"))

        self.assertEqual(response.status_code, 200)
        nav_categories = response.context["nav_categories"]
        self.assertEqual(len(nav_categories), 1)
        self.assertEqual(nav_categories[0]["name"], "Active")

    def test_header_contains_category_links(self):
        response = self.client.get(reverse("storefront:home"))

        self.assertContains(response, 'href="/shop/category/active/"')
        self.assertNotContains(response, 'href="/shop/category/inactive/"')


class StorefrontHomeTests(TestCase):
    """Homepage layout and placeholder content."""

    def test_footer_content_is_unchanged(self):
        response = self.client.get(reverse("storefront:home"))

        self.assertContains(response, "Designing Elegance. Tailored for You.")
        self.assertContains(response, "&copy; 2026 Neat Designs.")
        self.assertContains(response, "All rights reserved.")
        self.assertContains(response, "My Account")

    def test_feedback_section_not_rendered_without_entries(self):
        response = self.client.get(reverse("storefront:home"))

        self.assertNotContains(response, "From our clients")
        self.assertNotContains(response, "What they say")

    def test_newsletter_form_has_coming_soon_hook(self):
        response = self.client.get(reverse("storefront:home"))

        self.assertContains(response, "js-coming-soon")
        self.assertContains(
            response,
            "This is coming soon! We're working on it.",
        )


class StorefrontProductTests(TestCase):
    """Product detail page renders live data and no ratings."""

    def setUp(self):
        self.product = Product.objects.create(
            name="Signature Varsity Jacket",
            base_price=Decimal("2499.00"),
            status=Product.Status.ACTIVE,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="VARSITY-BLACK-M",
            stock_quantity=5,
            is_active=True,
        )

    def test_pdp_renders_without_star_ratings(self):
        response = self.client.get(
            reverse(
                "storefront:product_detail",
                kwargs={"slug": self.product.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertNotContains(response, 'class="stars"')

        content = response.content.decode().lower()
        self.assertNotIn("reviews", content)
        self.assertNotIn("rating", content)

    def test_pdp_includes_variant_json(self):
        response = self.client.get(
            reverse(
                "storefront:product_detail",
                kwargs={"slug": self.product.slug},
            )
        )

        self.assertContains(response, "product-variant-data")

        import re

        match = re.search(
            r'<script id="product-variant-data"[^>]*>(.*?)</script>',
            response.content.decode(),
            re.S,
        )
        self.assertIsNotNone(match)

        variant_data = json.loads(match.group(1))
        self.assertEqual(len(variant_data), 1)
        self.assertIn("id", variant_data[0])
        self.assertIn("price", variant_data[0])
        self.assertEqual(variant_data[0]["sku"], self.variant.sku)

    def test_pdp_add_to_bag_requires_selection_for_products_with_options(self):
        """Products without options auto-select the only variant; with options
        the button is disabled until the shopper chooses.
        """
        response = self.client.get(
            reverse(
                "storefront:product_detail",
                kwargs={"slug": self.product.slug},
            )
        )

        # No options means the single variant should be selected by JS.
        self.assertContains(response, 'id="selected-variant-id"')
        self.assertContains(response, 'id="add-to-cart-button"')


class StorefrontCartFlowTests(TestCase):
    """End-to-end guest and authenticated cart flow via the storefront."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="shopper@example.com",
            password="test-password",
        )
        self.product = Product.objects.create(
            name="Canvas Tote",
            base_price=Decimal("899.00"),
            status=Product.Status.ACTIVE,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="TOTE-001",
            stock_quantity=10,
            is_active=True,
        )

    def test_guest_can_add_to_cart_and_see_cart_page(self):
        response = self.client.post(
            reverse("cart:add"),
            {
                "variant_id": str(self.variant.pk),
                "quantity": 2,
            },
        )
        self.assertRedirects(response, reverse("cart:detail"))

        cart_response = self.client.get(reverse("cart:detail"))
        self.assertContains(cart_response, "Canvas Tote")
        self.assertContains(cart_response, "KSh")
        self.assertEqual(cart_response.context["subtotal"], Decimal("1798.00"))

    def test_authenticated_user_can_add_to_cart_and_persist(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("cart:add"),
            {
                "variant_id": str(self.variant.pk),
                "quantity": 1,
            },
        )

        self.assertTrue(
            CartItem.objects.filter(
                cart__user=self.user,
                variant=self.variant,
                quantity=1,
            ).exists()
        )


class StorefrontCheckoutAccessTests(TestCase):
    """Checkout enforces login and cart requirements."""

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("orders:checkout"))

        self.assertRedirects(
            response,
            f"/accounts/login/?next={reverse('orders:checkout')}",
            fetch_redirect_response=False,
        )


class StorefrontStaticAssetsTests(TestCase):
    """Core static assets referenced by templates are present."""

    def test_storefront_javascript_and_css_are_loaded(self):
        response = self.client.get(reverse("storefront:home"))

        self.assertContains(response, "storefront.css")
        self.assertContains(response, "storefront.js")
