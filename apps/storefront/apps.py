from django.apps import AppConfig


class StorefrontConfig(AppConfig):
    """Configuration for the customer-facing storefront."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.storefront"
    label = "storefront"
