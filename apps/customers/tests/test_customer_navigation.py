from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse


class CustomerNavigationTests(SimpleTestCase):
    def test_customers_root_redirects_to_dashboard(self):
        response = self.client.get("/customers/")

        self.assertRedirects(
            response,
            "/customers/account/",
            fetch_redirect_response=False,
        )

    def test_account_header_links_to_dashboard_when_authenticated(self):
        html = render_to_string(
            "includes/navbar.html",
            {"user": SimpleNamespace(is_authenticated=True)},
        )

        self.assertIn('href="/customers/account/"', html)
        self.assertNotIn('href="/accounts/login/"', html)

    def test_account_header_links_to_dashboard_when_anonymous(self):
        html = render_to_string(
            "includes/navbar.html",
            {"user": SimpleNamespace(is_authenticated=False)},
        )

        self.assertIn('href="/customers/account/"', html)

    def test_checkout_empty_address_state_has_add_address_action(self):
        html = render_to_string(
            "orders/checkout.html",
            {
                "addresses": [],
                "request": SimpleNamespace(path="/orders/"),
                "has_unavailable_items": True,
            },
        )

        self.assertIn("Add Address", html)
        self.assertIn(
            "/customers/addresses/add/?next=/checkout/",
            html,
        )


class AddressCheckoutReturnTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            email="checkout-address@example.com",
            password="TestPassword123!",
        )
        self.client.force_login(self.user)

    def test_address_form_accepts_checkout_return_url(self):
        response = self.client.get(
            reverse("customers:address_create"),
            {"next": reverse("orders:checkout")},
        )

        self.assertContains(response, 'name="next"', count=1)
        self.assertContains(
            response,
            f'value="{reverse("orders:checkout")}"',
        )

    def test_saving_address_returns_to_checkout(self):
        response = self.client.post(
            reverse("customers:address_create"),
            {
                "label": "home",
                "recipient_name": "Checkout Customer",
                "recipient_phone": "+254712345678",
                "county": "Nairobi",
                "town": "Nairobi",
                "estate": "Westlands",
                "next": reverse("orders:checkout"),
            },
        )

        self.assertRedirects(
            response,
            reverse("orders:checkout"),
            fetch_redirect_response=False,
        )

    def test_external_return_url_is_rejected(self):
        response = self.client.post(
            reverse("customers:address_create"),
            {
                "label": "home",
                "recipient_name": "Checkout Customer",
                "recipient_phone": "+254712345678",
                "county": "Nairobi",
                "town": "Nairobi",
                "estate": "Westlands",
                "next": "https://example.com",
            },
        )

        self.assertRedirects(
            response,
            reverse("customers:address_list"),
            fetch_redirect_response=False,
        )
