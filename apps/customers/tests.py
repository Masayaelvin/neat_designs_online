from types import SimpleNamespace

from django.template.loader import render_to_string
from django.test import SimpleTestCase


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
