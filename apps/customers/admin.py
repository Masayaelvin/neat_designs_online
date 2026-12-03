from django.contrib import admin

from .models import Address, CustomerProfile


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone_number", "created_at")
    search_fields = ("user__email", "user__first_name", "user__last_name")

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        if obj:
            return (*readonly_fields, "user")
        return readonly_fields


@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display = (
        "recipient_name",
        "customer",
        "label",
        "town",
        "county",
        "is_default",
    )
    list_filter = ("label", "county", "is_default")
    search_fields = (
        "recipient_name",
        "recipient_phone",
        "customer__user__email",
        "town",
        "county",
    )
    autocomplete_fields = ("customer",)
