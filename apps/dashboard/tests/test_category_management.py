from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.catalogue.models import Category, Product


class CategoryManagementTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email="category-admin@neatdesigns.co.ke",
            password="CategoryAdminPassword123!",
        )
        self.client.force_login(self.admin)

    def test_category_list_has_add_category_action(self):
        response = self.client.get(reverse("dashboard:categories"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add Category")
        self.assertContains(response, reverse("dashboard:category_create"))

    def test_admin_can_create_edit_and_delete_category(self):
        create_response = self.client.post(
            reverse("dashboard:category_create"),
            {
                "name": "Jackets",
                "slug": "",
                "parent": "",
                "description": "Outerwear",
                "display_order": "2",
                "is_active": "on",
            },
        )

        category = Category.objects.get(name="Jackets")
        self.assertRedirects(
            create_response,
            reverse("dashboard:category_detail", args=[category.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(category.slug, "jackets")

        edit_response = self.client.post(
            reverse("dashboard:category_edit", args=[category.pk]),
            {
                "name": "Premium Jackets",
                "slug": "premium-jackets",
                "parent": "",
                "description": "Updated outerwear",
                "display_order": "1",
                "is_active": "on",
            },
        )
        self.assertRedirects(
            edit_response,
            reverse("dashboard:category_detail", args=[category.pk]),
            fetch_redirect_response=False,
        )
        category.refresh_from_db()
        self.assertEqual(category.name, "Premium Jackets")
        self.assertEqual(category.slug, "premium-jackets")

        delete_response = self.client.post(
            reverse("dashboard:category_delete", args=[category.pk])
        )
        self.assertRedirects(
            delete_response,
            reverse("dashboard:categories"),
            fetch_redirect_response=False,
        )
        self.assertFalse(Category.objects.filter(pk=category.pk).exists())

    def test_product_category_step_has_custom_add_category_action(self):
        product = Product.objects.create(
            name="Test Jacket",
            slug="test-jacket",
            base_price="5000.00",
        )

        response = self.client.get(
            reverse(
                "dashboard:product_edit",
                args=[product.pk, "categories"],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add Category")
        self.assertContains(response, reverse("dashboard:category_create"))
        self.assertNotContains(response, "Django admin")

    def test_category_validation_preserves_page_and_rejects_duplicate_slug(self):
        Category.objects.create(name="Existing", slug="existing")

        response = self.client.post(
            reverse("dashboard:category_create"),
            {
                "name": "Existing",
                "slug": "existing",
                "parent": "",
                "description": "",
                "display_order": "0",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
