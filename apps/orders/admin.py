from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import ValidationError

from apps.orders.choices import OrderStatus
from apps.orders.services.fulfilment_service import (
    transition_order_status,
)

from apps.orders.models import Order, OrderItem, Payment


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False
    readonly_fields = (
        "product",
        "variant",
        "product_name",
        "product_brand",
        "sku",
        "selected_options",
        "quantity",
        "unit_price",
        "line_total",
        "created_at",
    )


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    can_delete = False
    readonly_fields = (
        "method",
        "amount",
        "currency",
        "status",
        "provider_reference",
        "provider_transaction_id",
        "failure_reason",
        "created_at",
        "updated_at",
    )


def _advance_selected_orders(modeladmin, request, queryset, target_status):
    successful = 0
    failed = 0

    for order in queryset:
        try:
            transition_order_status(
                order.pk,
                target_status=target_status,
            )
            successful += 1
        except ValidationError as exc:
            failed += 1
            modeladmin.message_user(
                request,
                f"{order.order_number}: {'; '.join(exc.messages)}",
                level=messages.ERROR,
            )

    if successful:
        modeladmin.message_user(
            request,
            f"{successful} order(s) successfully updated.",
            level=messages.SUCCESS,
        )

    if failed:
        modeladmin.message_user(
            request,
            f"{failed} order(s) could not be advanced.",
            level=messages.WARNING,
        )


@admin.action(description="Move eligible orders to Processing")
def mark_orders_processing(modeladmin, request, queryset):
    _advance_selected_orders(
        modeladmin,
        request,
        queryset,
        OrderStatus.PROCESSING,
    )


@admin.action(description="Mark eligible orders as Dispatched")
def mark_orders_dispatched(modeladmin, request, queryset):
    _advance_selected_orders(
        modeladmin,
        request,
        queryset,
        OrderStatus.DISPATCHED,
    )


@admin.action(description="Mark eligible orders as Delivered")
def mark_orders_delivered(modeladmin, request, queryset):
    _advance_selected_orders(
        modeladmin,
        request,
        queryset,
        OrderStatus.DELIVERED,
    )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "customer_email",
        "delivery_method",
        "delivery_summary",
        "status",
        "total",
        "created_at",
    )

    list_filter = (
        "status",
        "delivery_method",
        "delivery_county",
        "created_at",
    )

    search_fields = (
        "order_number",
        "customer_email",
        "customer_name",
        "customer_phone",
        "recipient_name",
        "recipient_phone",
        "delivery_county",
        "delivery_town",
        "delivery_estate",
        "destination_name",
    )

    actions = (
        mark_orders_processing,
        mark_orders_dispatched,
        mark_orders_delivered,
    )

    readonly_fields = (
        "order_number",
        "customer",
        "customer_name",
        "customer_email",
        "customer_phone",
        "status",
        "order_number",
        "customer",
        "customer_name",
        "customer_email",
        "customer_phone",
        "delivery_method",
        "courier_destination",
        "courier_name",
        "destination_name",
        "destination_address",
        "recipient_name",
        "recipient_phone",
        "delivery_county",
        "delivery_town",
        "delivery_estate",
        "courier_fee",
        "handling_fee",
        "delivery_fee",
        "subtotal",
        "total",
        "currency",
        "created_at",
        "updated_at",
    )

    fieldsets = (
        (
            "Order information",
            {
                "fields": (
                    "order_number",
                    "customer",
                    "customer_name",
                    "customer_email",
                    "customer_phone",
                    "status",
                ),
            },
        ),
        (
            "Delivery arrangement",
            {
                "fields": (
                    "delivery_method",
                    "recipient_name",
                    "recipient_phone",
                    "delivery_estate",
                    "delivery_town",
                    "delivery_county",
                    "courier_destination",
                    "courier_name",
                    "destination_name",
                    "destination_address",
                ),
            },
        ),
        (
            "Order totals",
            {
                "fields": (
                    "subtotal",
                    "courier_fee",
                    "handling_fee",
                    "delivery_fee",
                    "total",
                    "currency",
                ),
            },
        ),
        (
            "Timestamps",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
            },
        ),
    )

    inlines = (
        OrderItemInline,
        PaymentInline,
    )

    @admin.display(description="Delivery details")
    def delivery_summary(self, obj):
        if obj.delivery_method in ("parcelgrid", "courier_delivery"):
            return (
                f"{obj.courier_name}: "
                f"{obj.destination_name or 'Station not recorded'} — "
                f"{obj.delivery_town}, {obj.delivery_county}"
            )

        if obj.delivery_method == "shop_collection":
            return "Neat Designs shop collection"

        return (
            f"{obj.delivery_estate}, "
            f"{obj.delivery_town}, {obj.delivery_county}"
        )


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = (
        "product_name",
        "sku",
        "order",
        "quantity",
        "unit_price",
        "line_total",
    )

    search_fields = (
        "product_name",
        "sku",
        "order__order_number",
    )

    readonly_fields = (
        "order",
        "product",
        "variant",
        "product_name",
        "product_brand",
        "sku",
        "selected_options",
        "quantity",
        "unit_price",
        "line_total",
        "created_at",
    )


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "order",
        "method",
        "status",
        "amount",
        "currency",
        "created_at",
    )

    list_filter = (
        "method",
        "status",
        "created_at",
    )

    search_fields = (
        "order__order_number",
        "provider_reference",
        "provider_transaction_id",
    )

    readonly_fields = (
        "order",
        "method",
        "amount",
        "currency",
        "status",
        "expires_at",
        "provider_reference",
        "provider_request_id",
        "provider_transaction_id",
        "provider_phone_number",
        "provider_metadata",
        "reconciliation_status",
        "failure_reason",
        "created_at",
        "updated_at",
    )