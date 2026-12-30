"""Read-only aggregations used by the staff dashboard.

Nothing in this module writes to the database. It only reshapes the
data that the catalogue and orders apps already own so the dashboard
templates can render it.
"""

from calendar import month_abbr
from collections import OrderedDict
from decimal import Decimal

from django.db.models import Count, DecimalField, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from apps.catalogue.models import Category
from apps.orders.choices import OrderStatus
from apps.orders.models import Order, OrderItem

# Orders that represent money actually taken or still in flight.
REVENUE_STATUSES = (
    OrderStatus.PAID,
    OrderStatus.PROCESSING,
    OrderStatus.DISPATCHED,
    OrderStatus.DELIVERED,
)

# Orders that still need someone to do something about them.
ATTENTION_STATUSES = (
    OrderStatus.AWAITING_DELIVERY_QUOTE,
    OrderStatus.PENDING_PAYMENT,
    OrderStatus.PAYMENT_REVIEW,
)

ZERO = Decimal("0.00")
CURRENCY_SYMBOL = {"KES": "KSh", "NGN": "\u20a6", "ZAR": "R", "USD": "$"}

# Chart palette — mirrors the tokens in core.css.
CHART_COLORS = ["#171614", "#b87961", "#5b6f7d", "#347653", "#d5a58f", "#81442e"]


def money(value, currency="KES", compact=False):
    """Format a decimal as a display string, e.g. ``KSh 48,265``."""
    value = Decimal(value or 0)
    symbol = CURRENCY_SYMBOL.get(currency, "")

    if compact:
        if value >= 1_000_000:
            body = f"{value / 1_000_000:,.1f}M"
        elif value >= 1_000:
            body = f"{value / 1_000:,.1f}k"
        else:
            body = f"{value:,.0f}"
    else:
        body = f"{value:,.0f}" if value == value.to_integral() else f"{value:,.2f}"

    return f"{symbol} {body}".strip()


def money_short(value, currency="KES"):
    """Compact money for stat cards and chart axes."""
    return money(value, currency, compact=True)


def percent(part, whole):
    if not whole:
        return 0
    return round(float(part) / float(whole) * 100, 1)


def initials(name):
    words = [w for w in (name or "").replace(".", " ").split() if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[-1][0]).upper()


def avatar_tone(key):
    """Deterministic avatar colour so a person keeps the same tone."""
    tones = ["#171614", "#b87961", "#347653", "#5b6f7d", "#81442e"]
    if not key:
        return tones[0]
    return tones[sum(ord(c) for c in str(key)) % len(tones)]


def month_series(months=12):
    """Return an ordered list of (year, month) buckets ending this month."""
    today = timezone.localtime().date().replace(day=1)
    buckets = []
    year, month = today.year, today.month

    for _ in range(months):
        buckets.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1

    return list(reversed(buckets))


def revenue_series(months=12):
    """Revenue and order counts per month for the last ``months`` months."""
    buckets = month_series(months)
    start_year, start_month = buckets[0]

    start = timezone.make_aware(
        timezone.datetime(start_year, start_month, 1),
        timezone.get_current_timezone(),
    )

    rows = (
        Order.objects.filter(created_at__gte=start, status__in=REVENUE_STATUSES)
        .annotate(bucket=TruncMonth("created_at"))
        .values("bucket")
        .annotate(
            revenue=Coalesce(
                Sum("total"),
                ZERO,
                output_field=DecimalField(max_digits=12, decimal_places=2),
            ),
            count=Count("id"),
        )
        .order_by("bucket")
    )

    by_bucket = {(r["bucket"].year, r["bucket"].month): r for r in rows if r["bucket"]}

    series = {"labels": [], "revenue": [], "orders": []}

    for year, month in buckets:
        row = by_bucket.get((year, month))
        series["labels"].append(f"{month_abbr[month]} {str(year)[2:]}")
        series["revenue"].append(float(row["revenue"]) if row else 0.0)
        series["orders"].append(int(row["count"]) if row else 0)

    return series


def kpi_summary():
    """Headline numbers for the four overview stat cards."""
    now = timezone.now()
    this_month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_month_end = this_month_start
    last_month_start = (this_month_start - timezone.timedelta(days=1)).replace(day=1)

    def window(start, end):
        qs = Order.objects.filter(
            created_at__gte=start, created_at__lt=end, status__in=REVENUE_STATUSES
        )
        agg = qs.aggregate(total=Coalesce(Sum("total"), ZERO), count=Count("id"))
        return agg["total"], agg["count"]

    revenue_now, orders_now = window(this_month_start, now + timezone.timedelta(days=1))
    revenue_prev, orders_prev = window(last_month_start, last_month_end)

    customers_now = (
        Order.objects.filter(created_at__gte=this_month_start)
        .values("customer_email")
        .distinct()
        .count()
    )
    customers_prev = (
        Order.objects.filter(
            created_at__gte=last_month_start, created_at__lt=last_month_end
        )
        .values("customer_email")
        .distinct()
        .count()
    )

    aov_now = revenue_now / orders_now if orders_now else ZERO
    aov_prev = revenue_prev / orders_prev if orders_prev else ZERO

    def delta(current, previous):
        if not previous:
            return None
        change = (Decimal(current) - Decimal(previous)) / Decimal(previous) * 100
        return round(float(change), 1)

    currency = Order.objects.values_list("currency", flat=True).first() or "KES"

    return {
        "currency": currency,
        "revenue": {
            "value": money_short(revenue_now, currency),
            "delta": delta(revenue_now, revenue_prev),
            "spark": revenue_series(6)["revenue"],
        },
        "orders": {
            "value": f"{orders_now:,}",
            "delta": delta(orders_now, orders_prev),
            "spark": [float(v) for v in revenue_series(6)["orders"]],
        },
        "customers": {
            "value": f"{customers_now:,}",
            "delta": delta(customers_now, customers_prev),
            "spark": [float(v) for v in revenue_series(6)["orders"]],
        },
        "aov": {
            "value": money_short(aov_now, currency),
            "delta": delta(aov_now, aov_prev),
            "spark": [float(v) for v in revenue_series(6)["revenue"]],
        },
    }


def sales_by_category(limit=5):
    """Revenue share by top-level category for the current month."""
    now = timezone.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    items = (
        OrderItem.objects.filter(
            order__created_at__gte=month_start,
            order__status__in=REVENUE_STATUSES,
        )
        .values("product__categories__parent_id", "product__categories__name")
        .annotate(total=Coalesce(Sum("line_total"), ZERO))
        .order_by("-total")
    )

    grouped = OrderedDict()
    for row in items:
        name = row["product__categories__name"] or "Uncategorised"
        grouped[name] = grouped.get(name, ZERO) + row["total"]

    top = sorted(grouped.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    grand = sum((v for _, v in top), ZERO)

    return [
        {
            "name": name,
            "value": float(value),
            "pct": percent(value, grand),
            "color": CHART_COLORS[i % len(CHART_COLORS)],
        }
        for i, (name, value) in enumerate(top)
    ]


def status_breakdown():
    counts = {
        row["status"]: row["n"]
        for row in Order.objects.values("status").annotate(n=Count("id"))
    }
    return counts


def order_badge(status):
    """Map an OrderStatus onto the dashboard badge modifier."""
    return {
        OrderStatus.AWAITING_DELIVERY_QUOTE: ("badge--neutral", "Quote needed"),
        OrderStatus.PENDING_PAYMENT: ("badge--warning", "Pending"),
        OrderStatus.PAYMENT_REVIEW: ("badge--warning", "Review"),
        OrderStatus.PAID: ("badge--info", "Paid"),
        OrderStatus.PROCESSING: ("badge--info", "Processing"),
        OrderStatus.DISPATCHED: ("badge--accent", "Shipped"),
        OrderStatus.DELIVERED: ("badge--success", "Delivered"),
        OrderStatus.CANCELLED: ("badge--danger", "Cancelled"),
        OrderStatus.EXPIRED: ("badge--neutral", "Expired"),
    }.get(status, ("badge--neutral", str(status).title()))


def payment_label(order):
    payment = order.payments.first()
    if not payment:
        return "\u2014"
    return payment.get_method_display()


def product_stock_state(product):
    """Aggregate variant stock for a product row."""
    variants = list(product.variants.all())
    stock = sum(v.stock_quantity for v in variants)
    active = [v for v in variants if v.is_active]

    if not variants:
        return {"stock": 0, "badge": "badge--neutral", "label": "No variants"}
    if stock == 0:
        return {"stock": 0, "badge": "badge--danger", "label": "Out of stock"}
    if stock <= 10:
        return {
            "stock": stock,
            "badge": "badge--warning",
            "label": f"Only {stock} left",
        }
    if stock <= 20:
        return {"stock": stock, "badge": "badge--info", "label": "Low stock"}
    return {
        "stock": stock,
        "badge": "badge--success",
        "label": f"In stock \u00b7 {len(active)} SKU"
        + ("" if len(active) == 1 else "s"),
    }


def category_tree():
    """Categories grouped by top-level parent, for the category picker."""
    roots = (
        Category.objects.filter(parent__isnull=True)
        .prefetch_related("children__children")
        .order_by("display_order", "name")
    )

    tree = []
    for root in roots:
        children = []
        for child in root.children.all().order_by("display_order", "name"):
            grandchildren = [
                {"obj": gc, "depth": 2}
                for gc in child.children.all().order_by("display_order", "name")
            ]
            children.append({"obj": child, "depth": 1, "children": grandchildren})
        tree.append({"obj": root, "depth": 0, "children": children})

    return tree


def category_rows():
    categories = Category.objects.all().order_by(
        "display_order",
        "name",
    )
    children = {}
    for category in categories:
        children.setdefault(category.parent_id, []).append(category)

    rows = []

    def walk(parent_id, ancestors, names):
        for category in children.get(parent_id, []):
            path = names + [category.name]
            rows.append(
                {
                    "obj": category,
                    "depth": len(ancestors),
                    "ancestors": ancestors,
                    "path": " › ".join(path),
                    "child_count": len(children.get(category.pk, [])),
                }
            )
            walk(category.pk, ancestors + [category.pk], path)

    walk(None, [], [])
    return rows
