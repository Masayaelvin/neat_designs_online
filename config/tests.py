from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

import manage


class TestSettingsIsolationTests(SimpleTestCase):
    def test_manage_defaults_test_command_to_test_settings(self):
        self.assertEqual(
            manage.default_settings_module(["test"]),
            "config.settings.test",
        )

    def test_manage_defaults_other_commands_to_development(self):
        self.assertEqual(
            manage.default_settings_module(["check"]),
            "config.settings.development",
        )

    def test_active_settings_module_is_test_during_tests(self):
        self.assertEqual(settings.SETTINGS_MODULE, "config.settings.test")

    def test_daraja_test_settings_use_sandbox_dummy_configuration(self):
        self.assertEqual(
            settings.DARAJA_BASE_URL,
            "https://sandbox.safaricom.co.ke",
        )
        self.assertEqual(settings.DARAJA_BUSINESS_SHORTCODE, "174379")
        self.assertNotEqual(settings.DARAJA_BUSINESS_SHORTCODE, "8082041")

    def test_paystack_test_settings_are_not_production_credentials(self):
        self.assertNotIn("pk_live_", settings.PAYSTACK_PUBLIC_KEY)
        self.assertNotIn("sk_live_", settings.PAYSTACK_SECRET_KEY)
        self.assertNotEqual(settings.PAYSTACK_BASE_URL, "https://api.paystack.co")

    def test_test_email_backend_is_local_memory(self):
        self.assertEqual(
            settings.EMAIL_BACKEND,
            "django.core.mail.backends.locmem.EmailBackend",
        )

    def test_production_settings_do_not_override_provider_configuration(self):
        production_settings = (
            Path(settings.BASE_DIR)
            / "config"
            / "settings"
            / "production.py"
        ).read_text()
        self.assertIn("from .base import *", production_settings)
        self.assertNotIn("DARAJA_BUSINESS_SHORTCODE =", production_settings)
        self.assertNotIn("8082041", production_settings)
