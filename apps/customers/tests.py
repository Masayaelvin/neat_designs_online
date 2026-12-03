from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import TestCase


User = get_user_model()


class CustomerNavigationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="customer@example.com",
            password="CustomerPassword123!",
        )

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

    def test_authenticated_customer_can_open_account_dashboard(self):
        self.client.force_login(self.user)

        response = self.client.get("/customers/account/")

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "customers/account/dashboard.html")

    def test_account_login_defaults_to_customer_dashboard(self):
        response = self.client.post(
            "/accounts/login/",
            {
                "login": self.user.email,
                "password": "CustomerPassword123!",
            },
        )

        self.assertRedirects(
            response,
            "/customers/account/",
            fetch_redirect_response=False,
        )

    def test_account_header_links_to_dashboard_when_anonymous(self):
        html = render_to_string(
            "includes/navbar.html",
            {"user": SimpleNamespace(is_authenticated=False)},
        )

        self.assertIn('href="/customers/account/"', html)
