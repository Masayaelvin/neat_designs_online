
from django.contrib import admin

from apps.delivery.models import Courier, CourierDestination


class CourierDestinationInline(admin.TabularInline):
    model = CourierDestination
    extra = 0
    fields = (
        "county",
        "town",
        "destination_name",
        "destination_address",
        "courier_fee",
        "handling_fee",
        "estimated_delivery_days",
        "is_active",
        "display_order",
    )
    ordering = ("display_order", "county", "town")


@admin.register(Courier)
class CourierAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active",)
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}
    inlines = (CourierDestinationInline,)


@admin.register(CourierDestination)
class CourierDestinationAdmin(admin.ModelAdmin):
    list_display = (
        "destination_name",
        "courier",
        "town",
        "county",
        "courier_fee",
        "handling_fee",
        "is_active",
    )
    list_filter = (
        "courier",
        "county",
        "is_active",
    )
    search_fields = (
        "destination_name",
        "town",
        "county",
        "courier__name",
    )
    ordering = (
        "courier__name",
        "county",
        "town",
        "destination_name",
    )
