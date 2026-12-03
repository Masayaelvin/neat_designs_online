from django.apps import AppConfig
from django.contrib.admin.apps import AdminConfig


class NeatAdminConfig(AdminConfig):
    default_site = "apps.admin_platform.sites.NeatAdminSite"


class AdminPlatformConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.admin_platform"
    label = "admin_platform"
