from django.contrib import admin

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

    readonly_fields = (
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
        if obj.delivery_method == "parcelgrid":
            return (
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
        "created_at",
        "updated_at",
    )