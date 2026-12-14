"""Read-only query helpers for the staff dashboard views."""

from django.db.models import Count, Max, Prefetch, Q, Sum

from apps.catalogue.models import Product, ProductImage, ProductVariant
from apps.customers.models import CustomerProfile
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, OrderItem, Payment

from .services import ATTENTION_STATUSES, REVENUE_STATUSES, ZERO


def order_queryset():
    """Orders with everything the dashboard tables read in one pass."""
    return (
        Order.objects.select_related("customer")
        .prefetch_related(
            Prefetch(
                "items",
                queryset=OrderItem.objects.select_related("product", "variant"),
            ),
            Prefetch("payments", queryset=Payment.objects.order_by("-created_at")),
        )
        .order_by("-created_at")
    )


def order_counts():
    """Order totals keyed by status, plus a grand total."""
    counts = {row["status"]: row["n"] for row in Order.objects.values("status").annotate(n=Count("id"))}
    counts["all"] = sum(counts.values())
    counts["attention"] = sum(counts.get(s, 0) for s in ATTENTION_STATUSES)
    return counts


def filter_orders(*, status=None, query=None, sort="new"):
    qs = order_queryset()

    if status and status != "all":
        if status == "attention":
            qs = qs.filter(status__in=ATTENTION_STATUSES)
        else:
            qs = qs.filter(status=status)

    if query:
        qs = qs.filter(
            Q(order_number__icontains=query)
            | Q(customer_name__icontains=query)
            | Q(customer_email__icontains=query)
        )

    ordering = {
        "old": "created_at",
        "high": "-total",
        "low": "total",
    }.get(sort, "-created_at")

    return qs.order_by(ordering)


def product_queryset():
    return (
        Product.objects.prefetch_related(
            "categories",
            Prefetch(
                "variants",
                queryset=ProductVariant.objects.order_by("created_at"),
            ),
            Prefetch(
                "images",
                queryset=ProductImage.objects.order_by("-is_primary", "display_order"),
            ),
        )
        .annotate(
            units_sold=Sum(
                "order_items__quantity",
                filter=Q(order_items__order__status__in=REVENUE_STATUSES),
            )
        )
        .order_by("-created_at")
    )


def customer_rows():
    """Flatten customer profiles into rows the template can render."""
    qs = (
        CustomerProfile.objects.select_related("user")
        .annotate(
            order_count=Count("user__orders", distinct=True),
            lifetime_value=Sum(
                "user__orders__total",
                filter=Q(user__orders__status__in=REVENUE_STATUSES),
            ),
            last_order_at=Max("user__orders__created_at"),
        )
        .order_by("-lifetime_value", "user__email")
    )

    rows = []
    for profile in qs:
        count = profile.order_count or 0
        value = profile.lifetime_value or ZERO

        if count >= 10:
            segment, badge = "vip", "badge--accent"
        elif count >= 2:
            segment, badge = "repeat", "badge--success"
        elif count == 1:
            segment, badge = "new", "badge--info"
        else:
            segment, badge = "inactive", "badge--neutral"

        rows.append(
            {
                "user": profile.user,
                "name": profile.user.get_full_name() or profile.user.email,
                "email": profile.user.email,
                "phone": str(profile.phone_number or ""),
                "orders": count,
                "lifetime": value,
                "segment": segment,
                "badge": badge,
                "joined": profile.user.date_joined,
                "last_order": profile.last_order_at,
                "town": (
                    profile.addresses.filter(is_default=True).first()
                    or profile.addresses.first()
                ),
            }
        )

    return rows


def customer_stats(rows):
    total = len(rows)
    repeat = sum(1 for r in rows if r["orders"] >= 2)
    lifetime = sum((r["lifetime"] for r in rows), ZERO)
    avg = lifetime / total if total else ZERO
    return {
        "total": total,
        "repeat": repeat,
        "repeat_pct": round(repeat / total * 100, 1) if total else 0,
        "avg_lifetime": avg,
        "unverified": 0,
    }


def top_products(limit=6):
    return (
        Product.objects.annotate(
            revenue=Sum(
                "order_items__line_total",
                filter=Q(order_items__order__status__in=REVENUE_STATUSES),
            ),
            units=Sum(
                "order_items__quantity",
                filter=Q(order_items__order__status__in=REVENUE_STATUSES),
            ),
        )
        .filter(revenue__isnull=False)
        .order_by("-revenue")[:limit]
    )


def region_breakdown(limit=5):
    rows = (
        Order.objects.exclude(delivery_county="")
        .values("delivery_county")
        .annotate(total=Count("id"))
        .order_by("-total")[:limit]
    )
    grand = Order.objects.exclude(delivery_county="").count() or 1
    return [
        {
            "name": row["delivery_county"],
            "count": row["total"],
            "pct": round(row["total"] / grand * 100, 1),
        }
        for row in rows
    ]


def activity_feed(limit=6):
    """Recent store events derived from orders and payments."""
    events = []

    for order in Order.objects.order_by("-created_at")[:limit]:
        events.append(
            {
                "kind": "order",
                "text": f"Order <b>{order.order_number}</b> placed by {order.customer_name or order.customer_email}",
                "at": order.created_at,
                "order": order,
            }
        )

    for payment in (
        Payment.objects.select_related("order")
        .filter(status="successful")
        .order_by("-updated_at")[:limit]
    ):
        events.append(
            {
                "kind": "pay",
                "text": f"Payment captured for order <b>{payment.order.order_number}</b>",
                "at": payment.updated_at,
                "order": payment.order,
            }
        )

    events.sort(key=lambda e: e["at"], reverse=True)
    return events[:limit]
