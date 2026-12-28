import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env.test", override=False)

from .development import *  # noqa: E402

# Tests use a separate local MySQL account and database. Production database
# name, host, and credentials from .env are deliberately not inherited.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": os.getenv("TEST_DB_NAME"),
        "USER": os.getenv("TEST_DB_USER"),
        "PASSWORD": os.getenv("TEST_DB_PASSWORD"),
        "HOST": os.getenv("TEST_DB_HOST", "127.0.0.1"),
        "PORT": os.getenv("TEST_DB_PORT", "3306"),
        "OPTIONS": {"charset": "utf8mb4"},
        "CONN_MAX_AGE": 0,
    },
}

SECRET_KEY = "8-xj3o_*v_47%nhox3(z2w6!*19$v"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

# These intentionally override all provider values loaded by base.py/.env.
DARAJA_BASE_URL = "https://sandbox.safaricom.co.ke"
DARAJA_CONSUMER_KEY = "test-daraja-consumer-key"
DARAJA_CONSUMER_SECRET = "test-daraja-consumer-secret"
DARAJA_BUSINESS_SHORTCODE = "174379"
DARAJA_TILL_NUMBER = "600000"
DARAJA_TRANSACTION_TYPE = "CustomerPayBillOnline"
DARAJA_PARTY_B = "174379"
DARAJA_PASSKEY = "test-daraja-passkey"
DARAJA_CALLBACK_URL = "https://example.invalid/daraja/callback/"

PAYSTACK_PUBLIC_KEY = "pk_test_neat_designs_dummy"
PAYSTACK_SECRET_KEY = "sk_test_neat_designs_dummy"
PAYSTACK_BASE_URL = "https://paystack.example.invalid"

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DEFAULT_FROM_EMAIL = "tests@example.invalid"

TEST_RUNNER = "config.test_runner.SafeDiscoverRunner"
