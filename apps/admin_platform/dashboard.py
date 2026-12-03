from collections import defaultdict
from datetime import datetime, time, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.catalogue.models import Category, Product
from apps.customers.models import CustomerProfile
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, Payment
from apps.orders.payment_choices import PaymentStatus


DASHBOARD_RANGES = {
    "today": ("Today", 1),
    "7d": ("Last 7 days", 7),
    "30d": ("Last 30 days", 30),
    "90d": ("Last 90 days", 90),
}

REVENUE_ORDER_STATUSES = (
    OrderStatus.PAID,
    OrderStatus.PROCESSING,
    OrderStatus.DISPATCHED,
    OrderStatus.DELIVERED,
)


def _can_view_model(user, model):
    opts = model._meta
    return (
        user.has_perm(f"{opts.app_label}.view_{opts.model_name}")
        or user.has_perm(f"{opts.app_label}.change_{opts.model_name}")
    )


def _period_bounds(selected_range):
    label, days = DASHBOARD_RANGES[selected_range]
    today = timezone.localdate()
    start_date = today - timedelta(days=days - 1)
    current_timezone = timezone.get_current_timezone()
    start_at = timezone.make_aware(
        datetime.combine(start_date, time.min),
        current_timezone,
    )
    end_at = timezone.make_aware(
        datetime.combine(today + timedelta(days=1), time.min),
        current_timezone,
    )
    dates = [
        start_date + timedelta(days=offset)
        for offset in range(days)
    ]
    return label, start_at, end_at, dates


def _daily_chart(rows, dates):
    totals = {row["day"]: row["total"] for row in rows}
    values = [totals.get(day, 0) for day in dates]
    maximum = max(values, default=0)

    return [
        {
            "label": day.strftime("%b %d"),
            "count": value,
            "height": round(value / maximum * 100) if maximum else 0,
        }
        for day, value in zip(dates, values)
    ]


def build_dashboard_context(user, selected_range):
    if selected_range not in DASHBOARD_RANGES:
        selected_range = "30d"

    range_label, start_at, end_at, dates = _period_bounds(selected_range)
    visible = {
        "catalogue": _can_view_model(user, Product),
        "categories": _can_view_model(user, Category),
        "orders": _can_view_model(user, Order),
        "customers": _can_view_model(user, CustomerProfile),
        "payments": _can_view_model(user, Payment),
    }

    context = {
        "dashboard_ranges": [
            {"key": key, "label": value[0]}
            for key, value in DASHBOARD_RANGES.items()
        ],
        "selected_range": selected_range,
        "range_label": range_label,
        "visible": visible,
        "product_counts": {},
        "product_count": 0,
        "category_count": 0,
        "order_count": 0,
        "order_statuses": [],
        "order_series": [],
        "has_orders": False,
        "customer_count": 0,
        "new_customer_count": 0,
        "payment_count": 0,
        "payment_statuses": [],
        "successful_payment_count": 0,
        "revenue_by_currency": [],
        "revenue_series": [],
        "recent_orders": [],
        "recent_products": [],
        "recent_customers": [],
        "recent_payments": [],
    }

    if visible["catalogue"]:
        product_totals = Product.objects.values("status").annotate(
            total=Count("pk")
        )
        context["product_counts"] = {
            row["status"]: row["total"]
            for row in product_totals
        }
        context["product_count"] = sum(context["product_counts"].values())
        context["recent_products"] = list(
            Product.objects.order_by("-created_at")[:6]
        )

    if visible["categories"]:
        context["category_count"] = Category.objects.count()

    if visible["orders"]:
        orders = Order.objects.filter(
            created_at__gte=start_at,
            created_at__lt=end_at,
        )
        order_status_counts = {
            row["status"]: row["total"]
            for row in orders.values("status").annotate(total=Count("pk"))
        }
        context["order_count"] = sum(order_status_counts.values())
        context["has_orders"] = context["order_count"] > 0
        known_order_statuses = set(OrderStatus.values)
        context["order_statuses"] = [
            {
                "key": status,
                "label": label,
                "count": order_status_counts.get(status, 0),
            }
            for status, label in OrderStatus.choices
        ]
        context["order_statuses"].extend(
            {
                "key": status,
                "label": status.replace("_", " ").title(),
                "count": count,
            }
            for status, count in order_status_counts.items()
            if status not in known_order_statuses
        )

        order_daily_totals = orders.annotate(
            day=TruncDate("created_at", tzinfo=timezone.get_current_timezone())
        ).values("day").annotate(total=Count("pk"))
        context["order_series"] = _daily_chart(order_daily_totals, dates)
        context["recent_orders"] = list(
            orders.order_by("-created_at")[:6]
        )

    if visible["customers"]:
        customers = CustomerProfile.objects.filter(
            user__is_staff=False,
            user__is_superuser=False,
        )
        context["customer_count"] = customers.count()
        context["new_customer_count"] = customers.filter(
            created_at__gte=start_at,
            created_at__lt=end_at,
        ).count()
        context["recent_customers"] = list(
            customers.select_related("user").order_by("-created_at")[:6]
        )

    if visible["payments"]:
        payments = Payment.objects.filter(
            created_at__gte=start_at,
            created_at__lt=end_at,
        )
        payment_status_counts = {
            row["status"]: row["total"]
            for row in payments.values("status").annotate(total=Count("pk"))
        }
        context["payment_count"] = sum(payment_status_counts.values())
        context["payment_statuses"] = [
            {
                "key": status,
                "label": label,
                "count": payment_status_counts.get(status, 0),
            }
            for status, label in PaymentStatus.choices
        ]
        context["successful_payment_count"] = payment_status_counts.get(
            PaymentStatus.SUCCESSFUL,
            0,
        )
        context["recent_payments"] = list(
            payments.select_related("order").order_by("-created_at")[:6]
        )

        received_payments = payments.filter(
            status=PaymentStatus.SUCCESSFUL,
            order__status__in=REVENUE_ORDER_STATUSES,
        )
        revenue_totals = received_payments.values("currency").annotate(
            total=Sum("amount")
        ).order_by("currency")
        context["revenue_by_currency"] = list(revenue_totals)

        daily_revenue = received_payments.annotate(
            day=TruncDate("created_at", tzinfo=timezone.get_current_timezone())
        ).values("currency", "day").annotate(total=Sum("amount"))
        revenue_by_currency = defaultdict(list)
        for row in daily_revenue:
            revenue_by_currency[row["currency"]].append(row)

        context["revenue_series"] = [
            {
                "currency": currency,
                "days": _daily_chart(rows, dates),
            }
            for currency, rows in sorted(revenue_by_currency.items())
        ]

    return context
