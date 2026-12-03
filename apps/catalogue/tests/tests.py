
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.catalogue.admin import ProductVariantAdminForm
from apps.catalogue.models import (
    Category,
    Product,
    ProductOption,
    ProductOptionAssignment,
    ProductOptionValue,
    ProductVariant,
)
from apps.catalogue.services.category import (
    assign_product_categories,
    validate_product_categories,
)
from apps.catalogue.services.variant import create_product_variant
from decimal import Decimal


User = get_user_model()


class ProductVariantAdminFormTests(TestCase):
    def test_new_variant_form_allows_product_and_option_selection(self):
        form = ProductVariantAdminForm()

        self.assertFalse(form.fields["product"].disabled)
        self.assertFalse(form.fields["option_values"].disabled)

    def test_existing_variant_keeps_product_and_options_locked(self):
        product = Product.objects.create(name="Existing product")
        variant = ProductVariant.objects.create(
            product=product,
            sku="EXISTING-VARIANT",
        )

        form = ProductVariantAdminForm(instance=variant)

        self.assertTrue(form.fields["product"].disabled)
        self.assertTrue(form.fields["option_values"].disabled)

    def test_admin_product_autocomplete_returns_products(self):
        product = Product.objects.create(name="Autocomplete T-shirt")
        admin_user = User.objects.create_superuser(
            email="admin@example.com",
            password="AdminPassword123!",
        )
        self.client.force_login(admin_user)

        page = self.client.get("/admin/catalogue/productvariant/add/")

        self.assertEqual(page.status_code, 200)
        admin_form = page.context["adminform"].form
        self.assertFalse(admin_form.fields["product"].disabled)

        response = self.client.get(
            "/admin/autocomplete/",
            {
                "app_label": "catalogue",
                "model_name": "productvariant",
                "field_name": "product",
                "term": "Autocomplete",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["results"][0]["id"],
            str(product.pk),
        )


class ProductCategoryServiceTests(TestCase):
    """Tests for product category assignment and validation."""

    def setUp(self):
        # Create the men's category hierarchy.
        self.men = Category.objects.create(name="Men")

        self.men_clothing = Category.objects.create(
            name="Men Clothing",
            parent=self.men,
        )

        self.men_tshirts = Category.objects.create(
            name="T-Shirts",
            parent=self.men_clothing,
        )

        self.men_oversized = Category.objects.create(
            name="Oversized T-Shirts",
            parent=self.men_clothing,
        )

        # Create the women's category hierarchy.
        self.women = Category.objects.create(name="Women")

        self.women_clothing = Category.objects.create(
            name="Women Clothing",
            parent=self.women,
        )

        self.women_dresses = Category.objects.create(
            name="Dresses",
            parent=self.women_clothing,
        )

        self.product = Product.objects.create(
            name="Classic Cotton T-Shirt",
        )

    def test_allows_multiple_leaf_categories_under_same_branch(self):
        categories = validate_product_categories([
            self.men_tshirts,
            self.men_oversized,
        ])

        self.assertEqual(
            {category.pk for category in categories},
            {self.men_tshirts.pk, self.men_oversized.pk},
        )

    def test_rejects_categories_from_different_branches(self):
        with self.assertRaises(ValidationError):
            validate_product_categories([
                self.men_tshirts,
                self.women_dresses,
            ])

    def test_rejects_parent_and_child_assignment(self):
        with self.assertRaises(ValidationError):
            validate_product_categories([
                self.men_clothing,
                self.men_tshirts,
            ])

    def test_rejects_inactive_category(self):
        self.men_tshirts.is_active = False
        self.men_tshirts.save()

        with self.assertRaises(ValidationError):
            validate_product_categories([self.men_tshirts])

    def test_rejects_category_under_inactive_parent(self):
        self.men_clothing.is_active = False
        self.men_clothing.save()

        with self.assertRaises(ValidationError):
            validate_product_categories([self.men_tshirts])

    def test_allows_empty_category_assignment(self):
        categories = validate_product_categories([])

        self.assertEqual(categories, [])

    def test_assigns_valid_categories_to_product(self):
        assign_product_categories(
            self.product,
            [self.men_tshirts, self.men_oversized],
        )

        self.assertSetEqual(
            set(self.product.categories.values_list("pk", flat=True)),
            {self.men_tshirts.pk, self.men_oversized.pk},
        )

    def test_rejects_invalid_assignment_without_changing_existing_categories(
        self,
    ):
        self.product.categories.add(self.men_tshirts)

        with self.assertRaises(ValidationError):
            assign_product_categories(
                self.product,
                [self.men_tshirts, self.women_dresses],
            )

        self.assertSetEqual(
            set(self.product.categories.values_list("pk", flat=True)),
            {self.men_tshirts.pk},
        )


class ProductVariantServiceTests(TestCase):
    """Tests for product variant creation and option validation."""

    def setUp(self):
        # Create a product with a base price.
        self.product = Product.objects.create(
            name="Classic Cotton T-Shirt",
            base_price= Decimal("1500.00"),
        )

        # Create reusable product options.
        self.size_option = ProductOption.objects.create(
            name="Size",
            slug="size",
        )

        self.colour_option = ProductOption.objects.create(
            name="Colour",
            slug="colour",
        )

        # Create globally available option values.
        self.size_s = ProductOptionValue.objects.create(
            option=self.size_option,
            value="S",
        )

        self.size_m = ProductOptionValue.objects.create(
            option=self.size_option,
            value="M",
        )

        self.size_xl = ProductOptionValue.objects.create(
            option=self.size_option,
            value="XL",
        )

        self.colour_black = ProductOptionValue.objects.create(
            option=self.colour_option,
            value="Black",
        )

        self.colour_white = ProductOptionValue.objects.create(
            option=self.colour_option,
            value="White",
        )

        self.colour_red = ProductOptionValue.objects.create(
            option=self.colour_option,
            value="Red",
        )

        # Assign Size and Colour to this particular product.
        size_assignment = ProductOptionAssignment.objects.create(
            product=self.product,
            option=self.size_option,
        )

        size_assignment.values.add(
            self.size_s,
            self.size_m,
            self.size_xl,
        )

        colour_assignment = ProductOptionAssignment.objects.create(
            product=self.product,
            option=self.colour_option,
        )

        # Red exists globally but is deliberately not assigned
        # to this product.
        colour_assignment.values.add(
            self.colour_black,
            self.colour_white,
        )

    def create_variant(self, sku, option_values, **kwargs):
        """Helper method to create a variant through the service."""
        return create_product_variant(
            product=self.product,
            sku=sku,
            option_values=option_values,
            **kwargs,
        )

    def test_creates_valid_variant(self):
        variant = self.create_variant(
            sku="TSHIRT-BLACK-S",
            option_values=[
                self.colour_black,
                self.size_s,
            ],
        )

        self.assertIsInstance(variant, ProductVariant)
        self.assertEqual(variant.product, self.product)

        self.assertSetEqual(
            set(
                variant.option_values.values_list(
                    "option_value_id",
                    flat=True,
                )
            ),
            {self.colour_black.pk, self.size_s.pk},
        )

    def test_rejects_unassigned_option_value(self):
        initial_count = ProductVariant.objects.count()

        with self.assertRaises(ValidationError):
            self.create_variant(
                sku="TSHIRT-RED-S",
                option_values=[
                    self.colour_red,
                    self.size_s,
                ],
            )

        self.assertEqual(
            ProductVariant.objects.count(),
            initial_count,
        )

    def test_rejects_missing_required_option(self):
        with self.assertRaises(ValidationError):
            self.create_variant(
                sku="TSHIRT-S",
                option_values=[self.size_s],
            )

    def test_rejects_multiple_values_for_same_option(self):
        with self.assertRaises(ValidationError):
            self.create_variant(
                sku="TSHIRT-BLACK-S-M",
                option_values=[
                    self.colour_black,
                    self.size_s,
                    self.size_m,
                ],
            )

    def test_rejects_duplicate_option_values(self):
        with self.assertRaises(ValidationError):
            self.create_variant(
                sku="TSHIRT-BLACK-S-DUPLICATE",
                option_values=[
                    self.colour_black,
                    self.size_s,
                    self.size_s,
                ],
            )

    def test_rejects_nonexistent_option_value(self):
        with self.assertRaises(ValidationError):
            self.create_variant(
                sku="TSHIRT-INVALID",
                option_values=[
                    self.colour_black,
                    uuid.uuid4(),
                ],
            )

    def test_rejects_duplicate_variant_combination(self):
        self.create_variant(
            sku="TSHIRT-BLACK-S",
            option_values=[
                self.colour_black,
                self.size_s,
            ],
        )

        with self.assertRaises(ValidationError):
            self.create_variant(
                sku="TSHIRT-BLACK-S-SECOND",
                option_values=[
                    self.size_s,
                    self.colour_black,
                ],
            )

    def test_allows_different_variant_combination(self):
        first_variant = self.create_variant(
            sku="TSHIRT-BLACK-S",
            option_values=[
                self.colour_black,
                self.size_s,
            ],
        )

        second_variant = self.create_variant(
            # sku="TSHIRT-WHITE-M",
            sku="TSHIRT-WHITE-M",
            option_values=[
                self.colour_white,
                self.size_m,
            ],
        )

        self.assertNotEqual(first_variant.pk, second_variant.pk)
        self.assertEqual(ProductVariant.objects.count(), 2)

    def test_rejects_duplicate_sku(self):
        self.create_variant(
            sku="TSHIRT-BLACK-S",
            option_values=[
                self.colour_black,
                self.size_s,
            ],
        )

        with self.assertRaises(ValidationError):
            self.create_variant(
                sku="TSHIRT-BLACK-S",
                option_values=[
                    self.colour_white,
                    self.size_m,
                ],
            )

    def test_uses_product_base_price_when_no_override_is_set(self):
        variant = self.create_variant(
            sku="TSHIRT-BLACK-S",
            option_values=[
                self.colour_black,
                self.size_s,
            ],
        )

        self.assertEqual(
            variant.effective_price,
            self.product.base_price,
        )

    def test_uses_variant_price_override(self):
        variant = self.create_variant(
            sku="TSHIRT-BLACK-S-PREMIUM",
            option_values=[
                self.colour_black,
                self.size_s,
            ],
            price_override= Decimal("1800.00"),
        )

        self.assertEqual(
            variant.effective_price,
            variant.price_override,
        )
