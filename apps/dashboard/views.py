"""The staff dashboard — built on the Neat Designs admin UI.

Writes delegate to the existing order and catalogue services, while
dashboard-managed configuration such as delivery services uses model forms.
"""

import json
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.catalogue.models import (
    Category,
    Product,
    ProductImage,
    ProductOption,
    ProductOptionAssignment,
    ProductOptionValue,
    ProductVariant,
)
from apps.catalogue.services.category_service import assign_product_categories
from apps.catalogue.services.product_image_service import (
    MAX_PRODUCT_IMAGES,
    create_product_image,
    delete_product_image,
    set_primary_product_image,
    update_product_image,
)
from apps.catalogue.services.product_service import activate_product, delete_product
from apps.catalogue.services.variant_service import create_product_variant
from apps.delivery.choices import DeliveryMethod
from apps.delivery.models import Courier, CourierDestination
from apps.delivery.services.delivery_service import get_delivery_options
from apps.orders.choices import OrderStatus
from apps.orders.models import Order
from apps.orders.services.fulfilment_service import transition_order_status

from . import queries
from .forms import (
    NewOptionForm,
    NewOptionValueForm,
    OptionValueChoiceForm,
    CourierDestinationForm,
    CourierForm,
    ProductDetailsForm,
    StaffAccountForm,
    VariantRowForm,
)
from .permissions import (
    dashboard_permission_required,
    staff_required,
    superuser_required,
)
from .services import (
    ATTENTION_STATUSES,
    CHART_COLORS,
    avatar_tone,
    category_tree,
    initials,
    kpi_summary,
    money,
    money_short,
    order_badge,
    payment_label,
    percent,
    product_stock_state,
    revenue_series,
    sales_by_category,
    status_breakdown,
)

# ---------------------------------------------------------------------------
# Shared shell context
# ---------------------------------------------------------------------------

NAV = [
    ("Overview", [("overview", "Dashboard", "overview", "grid")]),
    (
        "Commerce",
        [
            ("orders", "Orders", "orders", "bag"),
            ("products", "Products", "products", "bag2"),
            ("customers", "Customers", "customers", "users"),
            ("delivery", "Delivery", "delivery", "store"),
        ],
    ),
    ("Growth", [("analytics", "Analytics", "analytics", "bars")]),
]


def shell_context(request, *, active, title, subtitle):
    counts = queries.order_counts()
    user = request.user

    nav = []
    for label, items in NAV:
        visible_items = []
        for url_name, item_label, key, icon in items:
            if user.is_superuser:
                visible = True
            elif key == "orders":
                visible = user.has_perm("orders.view_order")
            elif key == "products":
                visible = user.has_perm("catalogue.view_product")
            elif key == "customers":
                visible = user.has_perm("customers.view_customerprofile")
            elif key == "delivery":
                visible = user.has_perm("delivery.view_courier")
            elif key == "analytics":
                visible = user.has_perm("orders.view_order")
            else:
                visible = True
            if visible:
                visible_items.append((url_name, item_label, key, icon))

        nav.append(
            {
                "label": label,
                "items": [
                    {
                        "url": reverse(f"dashboard:{url_name}"),
                        "label": item_label,
                        "key": key,
                        "icon": icon,
                        "active": key == active,
                        "pill": (
                            counts.get("attention", 0)
                            if key == "orders" and counts.get("attention")
                            else None
                        ),
                    }
                    for url_name, item_label, key, icon in visible_items
                ],
            }
        )

    display = user.get_full_name() or user.email
    return {
        "nav_groups": nav,
        "active_view": active,
        "page_title": title,
        "page_subtitle": subtitle,
        "admin_user": {
            "name": display,
            "email": user.email,
            "initials": initials(display),
            "role": "Super administrator" if user.is_superuser else "Staff",
            "is_superuser": user.is_superuser,
        },
        "order_counts": counts,
        "today_label": timezone.localtime().strftime("%A, %d %B %Y"),
    }


def _json_boot(payload):
    return json.dumps(payload, default=str)


def admin_login(request):
    """Custom administrative login for the Neat Designs dashboard."""
    if request.user.is_authenticated:
        if request.user.is_active and request.user.is_staff:
            return redirect("dashboard:overview")
        logout(request)

    form = AuthenticationForm(request, data=request.POST or None)
    next_url = request.GET.get("next") or request.POST.get("next")
    if next_url and not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = None

    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        if not user.is_active or not user.is_staff:
            form.add_error(None, "This account does not have dashboard access.")
        else:
            login(request, user)
            return redirect(next_url or reverse("dashboard:overview"))

    return render(
        request,
        "dashboard/login.html",
        {"form": form, "next": next_url},
    )


@require_POST
def admin_logout(request):
    logout(request)
    return redirect("dashboard:login")


@superuser_required
def staff_accounts(request):
    user_model = get_user_model()
    staff_users = user_model.objects.filter(is_staff=True).order_by(
        "-is_superuser",
        "email",
    )
    context = shell_context(
        request,
        active="staff",
        title="Staff accounts",
        subtitle="Manage the people who can access this dashboard",
    )
    context["staff_users"] = staff_users
    return render(request, "dashboard/staff/list.html", context)


@superuser_required
def staff_account_create(request):
    form = StaffAccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(
            request,
            f"Staff account created for {user.email}.",
        )
        return redirect("dashboard:staff_accounts")

    context = shell_context(
        request,
        active="staff",
        title="Create staff account",
        subtitle="Grant only the dashboard functions this person needs",
    )
    context["form"] = form
    return render(request, "dashboard/staff/create.html", context)


@superuser_required
@require_POST
def staff_account_toggle(request, user_id):
    user_model = get_user_model()
    account = get_object_or_404(user_model, pk=user_id, is_staff=True)
    if account == request.user:
        messages.error(request, "The main administrator account cannot be disabled.")
    elif account.is_superuser:
        messages.error(request, "Superadministrator accounts cannot be disabled here.")
    else:
        account.is_active = not account.is_active
        account.save(update_fields=["is_active"])
        state = "activated" if account.is_active else "deactivated"
        messages.success(request, f"{account.email} was {state}.")
    return redirect("dashboard:staff_accounts")


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------


@staff_required
def overview(request):
    kpis = kpi_summary()
    currency = kpis["currency"]
    series = revenue_series(12)
    categories = sales_by_category()
    counts = queries.order_counts()

    recent = queries.order_queryset()[:6]
    feed = queries.activity_feed(6)

    feed_icons = {
        "order": ("#f1ede8", "#171614", '<path d="M6 2h12l2 5H4l2-5z"/><path d="M5 7v13h14V7"/>'),
        "pay": ("#e8f2ec", "#347653", '<path d="M3 17l5-5 4 3 8-8"/><path d="M15 7h5v5"/>'),
    }

    feed_rows = []
    for event in feed:
        bg, fg, path = feed_icons.get(event["kind"], feed_icons["order"])
        feed_rows.append(
            {
                "text": event["text"],
                "when": timesince(event["at"]).split(",")[0] + " ago",
                "bg": bg,
                "fg": fg,
                "path": path,
            }
        )

    total_category = sum(c["value"] for c in categories)

    context = shell_context(
        request,
        active="overview",
        title="Dashboard",
        subtitle=timezone.localtime().strftime("%A, %d %B %Y"),
    )
    context.update(
        {
            "kpis": kpis,
            "currency": currency,
            "chart": {
                "labels": series["labels"],
                "revenue": series["revenue"],
                "orders": series["orders"],
            },
            "chart_json": _json_boot(series),
            "categories": categories,
            "category_center": money_short(total_category, currency),
            "recent_orders": [
                {
                    "order": o,
                    "badge": order_badge(o.status)[0],
                    "label": order_badge(o.status)[1],
                    "initials": initials(o.customer_name or o.customer_email),
                    "tone": avatar_tone(o.customer_email),
                }
                for o in recent
            ],
            "feed": feed_rows,
            "counts": counts,
        }
    )
    return render(request, "dashboard/overview.html", context)


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------

ORDER_TABS = [
    ("all", "All orders"),
    ("attention", "Needs attention"),
    ("pending_payment", "Pending payment"),
    ("paid", "Paid"),
    ("processing", "Processing"),
    ("dispatched", "Shipped"),
    ("delivered", "Delivered"),
    ("cancelled", "Cancelled"),
]

KANBAN_COLUMNS = [
    (OrderStatus.PAID, "Paid"),
    (OrderStatus.PROCESSING, "Processing"),
    (OrderStatus.DISPATCHED, "Shipped"),
    (OrderStatus.DELIVERED, "Delivered"),
]


@dashboard_permission_required("orders.view_order")
def orders(request):
    status = request.GET.get("status", "all")
    query = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "new")

    qs = queries.filter_orders(status=status, query=query, sort=sort)
    paginator = Paginator(qs, 12)
    page = paginator.get_page(request.GET.get("page"))
    counts = queries.order_counts()

    rows = []
    for order in page.object_list:
        items = list(order.items.all())
        badge, label = order_badge(order.status)
        rows.append(
            {
                "order": order,
                "items": items[:2],
                "more": max(len(items) - 2, sum(i.quantity for i in items) - 2),
                "badge": badge,
                "label": label,
                "payment": payment_label(order),
                "initials": initials(order.customer_name or order.customer_email),
                "tone": avatar_tone(order.customer_email),
            }
        )

    columns = []
    for key, label in KANBAN_COLUMNS:
        cards = (
            Order.objects.filter(status=key)
            .annotate(units=Sum("items__quantity"))
            .order_by("-created_at")[:6]
        )
        columns.append(
            {
                "key": key,
                "label": label,
                "cards": [
                    {"order": card, "units": card.units or 0} for card in cards
                ],
            }
        )

    context = shell_context(
        request,
        active="orders",
        title="Orders",
        subtitle=f"{counts['all']:,} total \u00b7 {counts.get('attention', 0)} need attention",
    )
    context.update(
        {
            "rows": rows,
            "page_obj": page,
            "tabs": [
                {"key": key, "label": label, "count": counts.get(key, 0)}
                for key, label in ORDER_TABS
            ],
            "active_tab": status,
            "query": query,
            "sort": sort,
            "columns": columns,
            "counts": counts,
            "total_shown": paginator.count,
        }
    )
    return render(request, "dashboard/orders.html", context)


@dashboard_permission_required("orders.view_order")
def order_detail(request, order_id):
    order = get_object_or_404(queries.order_queryset(), pk=order_id)
    items = order.items.all()
    payments = order.payments.all()

    badge, label = order_badge(order.status)
    next_status = {
        OrderStatus.PAID: OrderStatus.PROCESSING,
        OrderStatus.PROCESSING: OrderStatus.DISPATCHED,
        OrderStatus.DISPATCHED: OrderStatus.DELIVERED,
    }.get(order.status)

    context = shell_context(
        request,
        active="orders",
        title=order.order_number,
        subtitle=f"{order.customer_name or order.customer_email} \u00b7 {order.get_status_display()}",
    )
    context.update(
        {
            "order": order,
            "items": items,
            "payments": payments,
            "badge": badge,
            "label": label,
            "initials": initials(order.customer_name or order.customer_email),
            "tone": avatar_tone(order.customer_email),
            "next_status": next_status,
            "next_label": dict(OrderStatus.choices).get(next_status),
        }
    )
    return render(request, "dashboard/order_detail.html", context)


@dashboard_permission_required("orders.change_order")
@require_POST
def order_advance(request, order_id):
    """Advance an order one step along the fulfilment workflow."""
    order = get_object_or_404(Order, pk=order_id)
    target = {
        OrderStatus.PAID: OrderStatus.PROCESSING,
        OrderStatus.PROCESSING: OrderStatus.DISPATCHED,
        OrderStatus.DISPATCHED: OrderStatus.DELIVERED,
    }.get(order.status)

    if target is None:
        messages.error(
            request,
            f"{order.order_number} cannot be advanced from "
            f"\u201c{order.get_status_display()}\u201d.",
        )
    else:
        try:
            transition_order_status(order.pk, target_status=target)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(
                request,
                f"{order.order_number} moved to {dict(OrderStatus.choices)[target]}.",
            )

    return redirect(request.POST.get("next") or reverse("dashboard:orders"))


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------


@dashboard_permission_required("catalogue.view_product")
def products(request):
    status = request.GET.get("status", "all")
    query = request.GET.get("q", "").strip()

    qs = queries.product_queryset()
    if status in {s.value for s in Product.Status}:
        qs = qs.filter(status=status)
    if query:
        qs = qs.filter(name__icontains=query)

    rows = []
    for product in qs:
        image = product.images.first()
        state = product_stock_state(product)
        rows.append(
            {
                "product": product,
                "image": image,
                "stock": state,
                "units_sold": product.units_sold or 0,
                "variant_count": len(list(product.variants.all())),
            }
        )

    status_counts = {
        key: Product.objects.filter(status=key).count()
        for key in [s.value for s in Product.Status]
    }

    low = sum(1 for r in rows if r["stock"]["stock"] <= 10)

    context = shell_context(
        request,
        active="products",
        title="Products",
        subtitle=f"{len(rows)} product(s) \u00b7 {low} low on stock",
    )
    context.update(
        {
            "rows": rows,
            "status": status,
            "query": query,
            "status_counts": status_counts,
            "low_count": low,
            "statuses": Product.Status.choices,
        }
    )
    return render(request, "dashboard/products/list.html", context)


@dashboard_permission_required("catalogue.view_product")
def product_detail(request, product_id):
    product = get_object_or_404(queries.product_queryset(), pk=product_id)

    images = list(product.images.all())
    variants = list(product.variants.all())
    assignments = (
        product.option_assignments.select_related("option")
        .prefetch_related("values")
        .order_by("option__name")
    )

    variant_rows = []
    for variant in variants:
        values = [
            av.option_value
            for av in variant.option_values.select_related(
                "option_value__option"
            ).all()
        ]
        variant_rows.append(
            {
                "variant": variant,
                "options": ", ".join(f"{v.option.name}: {v.value}" for v in values),
                "sold": sum(i.quantity for i in variant.order_items.all()),
                "image": variant.images.first(),
            }
        )

    state = product_stock_state(product)

    context = shell_context(
        request,
        active="products",
        title=product.name,
        subtitle=f"{product.get_status_display()} \u00b7 {product.categories.count()} categor"
        + ("y" if product.categories.count() == 1 else "ies"),
    )
    context.update(
        {
            "product": product,
            "images": images,
            "variants": variant_rows,
            "assignments": assignments,
            "stock": state,
            "can_activate": product.status != Product.Status.ACTIVE,
        }
    )
    return render(request, "dashboard/products/detail.html", context)


@dashboard_permission_required("catalogue.change_product")
@require_POST
def product_activate(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    try:
        activate_product(product=product)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"{product.name} is now live.")
    return redirect("dashboard:product_detail", product_id=product.pk)


@dashboard_permission_required("catalogue.delete_product")
@require_POST
def product_delete(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    name = product.name
    try:
        delete_product(product=product)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("dashboard:product_detail", product_id=product_id)

    messages.success(request, f"{name} was deleted.")
    return redirect("dashboard:products")


@dashboard_permission_required("catalogue.change_product")
@require_POST
def product_image_primary(request, product_id, image_id):
    image = get_object_or_404(
        ProductImage, pk=image_id, product_id=product_id
    )
    try:
        set_primary_product_image(product_image=image)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Cover image updated.")
    return redirect("dashboard:product_edit", product_id=product_id, step="images")


@dashboard_permission_required("catalogue.change_product")
@require_POST
def product_image_delete(request, product_id, image_id):
    image = get_object_or_404(
        ProductImage, pk=image_id, product_id=product_id
    )
    try:
        delete_product_image(product_image=image)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Image removed.")
    return redirect("dashboard:product_edit", product_id=product_id, step="images")


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------


@dashboard_permission_required("customers.view_customerprofile")
def customers(request):
    query = request.GET.get("q", "").strip().lower()
    segment = request.GET.get("segment", "all")

    rows = queries.customer_rows()
    if segment != "all":
        rows = [r for r in rows if r["segment"] == segment]
    if query:
        rows = [
            r
            for r in rows
            if query in r["name"].lower() or query in r["email"].lower()
        ]

    for row in rows:
        row["initials"] = initials(row["name"])
        row["tone"] = avatar_tone(row["email"])
        row["segment_label"] = row["segment"].title()

    stats = queries.customer_stats(queries.customer_rows())

    context = shell_context(
        request,
        active="customers",
        title="Customers",
        subtitle=f"{stats['total']:,} registered buyers",
    )
    context.update(
        {
            "rows": rows,
            "stats": stats,
            "segment": segment,
            "query": query,
            "segments": [
                ("all", "All segments"),
                ("vip", "VIP (10+ orders)"),
                ("repeat", "Repeat buyers"),
                ("new", "New (1 order)"),
                ("inactive", "No orders yet"),
            ],
        }
    )
    return render(request, "dashboard/customers.html", context)


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


@dashboard_permission_required("orders.view_order")
def analytics(request):
    series = revenue_series(12)
    currency = Order.objects.values_list("currency", flat=True).first() or "KES"

    top = []
    top_qs = queries.top_products(6)
    peak = max((p.revenue or Decimal(0) for p in top_qs), default=Decimal(0))
    for product in top_qs:
        top.append(
            {
                "product": product,
                "revenue": product.revenue,
                "pct": percent(product.revenue or 0, peak),
            }
        )

    regions = queries.region_breakdown(5)

    counts = queries.order_counts()
    paid = counts.get("paid", 0) + counts.get("processing", 0) + counts.get(
        "dispatched", 0
    ) + counts.get("delivered", 0)
    funnel_steps = [
        ("Orders placed", counts["all"]),
        ("Payment received", paid),
        ("In fulfilment", counts.get("processing", 0) + counts.get("dispatched", 0) + counts.get("delivered", 0)),
        ("Delivered", counts.get("delivered", 0)),
    ]
    peak_funnel = funnel_steps[0][1] or 1

    context = shell_context(
        request,
        active="analytics",
        title="Analytics",
        subtitle="Performance across all channels",
    )
    context.update(
        {
            "chart_json": _json_boot(series),
            "top_products": top,
            "regions": regions,
            "funnel": [
                {
                    "label": label,
                    "value": value,
                    "pct": round(value / peak_funnel * 100, 1),
                }
                for label, value in funnel_steps
            ],
            "currency": currency,
        }
    )
    return render(request, "dashboard/analytics.html", context)


# ---------------------------------------------------------------------------
# Marketing & Reviews — no backend models yet
# ---------------------------------------------------------------------------


@staff_required
def marketing(request):
    context = shell_context(
        request,
        active="marketing",
        title="Marketing",
        subtitle="Campaigns and subscriber engagement",
    )
    context.update(
        {
            "campaigns": [
                ("Winter Drop \u2014 Instagram", 86, "R94,200"),
                ("Email \u2014 New Season", 74, "R61,480"),
                ("Google Search \u2014 Jackets", 61, "R48,930"),
                ("SMS \u2014 Cart Recovery", 43, "R22,140"),
                ("Meta Retargeting", 38, "R18,670"),
            ],
            "email_perf": [
                ("Open rate", 52, "52.4%"),
                ("Click rate", 11, "11.8%"),
                ("Unsubscribe", 3, "0.3%"),
                ("List growth", 68, "+612 / mo"),
            ],
        }
    )
    return render(request, "dashboard/marketing.html", context)


@staff_required
def reviews(request):
    context = shell_context(
        request,
        active="reviews",
        title="Reviews",
        subtitle="6 awaiting a response",
    )
    context.update({"reviews": []})
    return render(request, "dashboard/reviews.html", context)


# ---------------------------------------------------------------------------
# Product creation flow
# ---------------------------------------------------------------------------


def _step_url(product, step):
    return reverse(
        "dashboard:product_edit", kwargs={"product_id": product.pk, "step": step}
    )


@dashboard_permission_required("catalogue.add_product")
def product_create(request):
    """Step 1 of the wizard — create the product record, then continue."""
    if request.method == "POST":
        form = ProductDetailsForm(request.POST)
        if form.is_valid():
            product = form.save(commit=False)
            product.save()
            messages.success(request, "Product created. Next: add categories.")
            return redirect(_step_url(product, "categories"))
    else:
        form = ProductDetailsForm()

    context = shell_context(
        request,
        active="products",
        title="Add product",
        subtitle="Step 1 of 4 \u00b7 Details",
    )
    context.update(
        {
            "form": form,
            "wizard": _wizard_state("details", None),
            "product": None,
        }
    )
    return render(request, "dashboard/products/create.html", context)


def _wizard_state(step, product):
    steps = [
        ("details", "Details", "dashboard:product_create"),
        ("categories", "Categories", "dashboard:product_edit"),
        ("images", "Images", "dashboard:product_edit"),
        ("options", "Options & stock", "dashboard:product_edit"),
    ]
    keys = [s[0] for s in steps]
    index = keys.index(step) if step in keys else 0
    out = []
    for i, (key, label, url_name) in enumerate(steps):
        out.append(
            {
                "key": key,
                "label": label,
                "state": "done"
                if i < index
                else ("current" if i == index else "todo"),
                "url": (
                    reverse(url_name)
                    if url_name == "dashboard:product_create"
                    else (
                        reverse(
                            url_name,
                            kwargs={"product_id": product.pk, "step": key},
                        )
                        if product
                        else None
                    )
                ),
            }
        )
    return out


@dashboard_permission_required("catalogue.change_product")
def product_edit(request, product_id, step):
    """Steps 2\u20134 of the wizard, plus the done screen."""
    product = get_object_or_404(Product, pk=product_id)
    valid_steps = {"categories", "images", "options", "done"}
    if step not in valid_steps:
        return redirect(_step_url(product, "categories"))

    if step == "categories":
        return _categories_step(request, product)
    if step == "images":
        return _images_step(request, product)
    if step == "options":
        return _options_step(request, product)
    return _done_step(request, product)


# --- Delivery services and destinations ----------------------------------


def _render_delivery_management(
    request,
    *,
    courier_form=None,
    destination_form=None,
):
    couriers = Courier.objects.prefetch_related("destinations").order_by("name")
    delivery_methods = []
    for option in get_delivery_options():
        if option["code"] == DeliveryMethod.COURIER_DELIVERY:
            destination_count = len(option["destinations"])
            description = (
                f"{destination_count} active destination(s) configured."
                if destination_count
                else "Add an active destination to offer this service at checkout."
            )
            enabled = option["available"]
        elif option["code"] == DeliveryMethod.SHOP_COLLECTION:
            description = "Customers can collect directly from the shop at no charge."
            enabled = True
        else:
            description = (
                "Listed in delivery settings, but not currently available at checkout."
            )
            enabled = False

        delivery_methods.append(
            {
                **option,
                "description": description,
                "enabled": enabled,
            }
        )

    context = shell_context(
        request,
        active="delivery",
        title="Delivery",
        subtitle="Manage delivery services, destinations, and customer-facing fees.",
    )
    context.update(
        {
            "delivery_methods": delivery_methods,
            "couriers": couriers,
            "destinations": CourierDestination.objects.select_related(
                "courier"
            ).order_by("courier__name", "display_order", "county", "town"),
            "courier_form": (
                courier_form if courier_form is not None else CourierForm()
            ),
            "destination_form": (
                destination_form
                if destination_form is not None
                else CourierDestinationForm()
            ),
            "can_add_courier": request.user.is_superuser
            or request.user.has_perm("delivery.add_courier"),
            "can_change_courier": request.user.is_superuser
            or request.user.has_perm("delivery.change_courier"),
            "can_add_destination": request.user.is_superuser
            or request.user.has_perm("delivery.add_courierdestination"),
            "can_change_destination": request.user.is_superuser
            or request.user.has_perm("delivery.change_courierdestination"),
        }
    )
    return render(request, "dashboard/delivery.html", context)


@dashboard_permission_required("delivery.view_courier")
def delivery_management(request):
    return _render_delivery_management(request)


@dashboard_permission_required("delivery.view_courier", "delivery.add_courier")
@require_POST
def delivery_service_create(request):
    form = CourierForm(request.POST)
    if form.is_valid():
        courier = form.save()
        messages.success(request, f"{courier.name} was added as a delivery service.")
        return redirect("dashboard:delivery")
    return _render_delivery_management(request, courier_form=form)


@dashboard_permission_required("delivery.change_courier")
@require_POST
def delivery_service_toggle(request, courier_id):
    courier = get_object_or_404(Courier, pk=courier_id)
    courier.is_active = not courier.is_active
    courier.save(update_fields=("is_active", "updated_at"))
    status = "activated" if courier.is_active else "deactivated"
    messages.success(request, f"{courier.name} was {status}.")
    return redirect("dashboard:delivery")


@dashboard_permission_required(
    "delivery.view_courier",
    "delivery.add_courierdestination",
)
@require_POST
def delivery_destination_create(request):
    form = CourierDestinationForm(request.POST)
    if form.is_valid():
        destination = form.save()
        messages.success(
            request,
            f"{destination.destination_name} was added to {destination.courier.name}.",
        )
        return redirect("dashboard:delivery")
    return _render_delivery_management(request, destination_form=form)


@dashboard_permission_required("delivery.change_courierdestination")
@require_POST
def delivery_destination_toggle(request, destination_id):
    destination = get_object_or_404(
        CourierDestination.objects.select_related("courier"),
        pk=destination_id,
    )
    destination.is_active = not destination.is_active
    destination.save(update_fields=("is_active", "updated_at"))
    status = "activated" if destination.is_active else "deactivated"
    messages.success(
        request,
        f"{destination.destination_name} was {status}.",
    )
    return redirect("dashboard:delivery")


# --- Step 2: categories ----------------------------------------------------


def _categories_step(request, product):
    selected = list(product.categories.values_list("pk", flat=True))

    if request.method == "POST":
        chosen = request.POST.getlist("categories")
        categories = list(Category.objects.filter(pk__in=chosen))
        try:
            assign_product_categories(product, categories)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(
                request,
                "Categories saved."
                if categories
                else "Category selection cleared.",
            )
            return redirect(_step_url(product, "images"))

    tree = category_tree()
    selected_set = {str(pk) for pk in product.categories.values_list("pk", flat=True)}

    # Mark branches that must be disabled (parent of a selected leaf, or
    # a leaf whose ancestor is selected).
    for root in tree:
        root["selected"] = str(root["obj"].pk) in selected_set
        for child in root["children"]:
            child["selected"] = str(child["obj"].pk) in selected_set
            for gc in child["children"]:
                gc["selected"] = str(gc["obj"].pk) in selected_set

    context = shell_context(
        request,
        active="products",
        title=product.name,
        subtitle="Step 2 of 4 \u00b7 Categories",
    )
    context.update(
        {
            "product": product,
            "tree": tree,
            "wizard": _wizard_state("categories", product),
            "selected": selected_set,
        }
    )
    return render(request, "dashboard/products/categories.html", context)


# --- Step 3: images -------------------------------------------------------


def _images_step(request, product):
    images = list(
        product.images.all().order_by("-is_primary", "display_order", "uploaded_at")
    )

    if request.method == "POST":
        uploads = request.FILES.getlist("images")
        alt_text = request.POST.get("alt_text", "").strip()

        if not uploads:
            messages.error(request, "Choose at least one image to upload.")
        else:
            remaining = MAX_PRODUCT_IMAGES - len(images)
            if len(uploads) > remaining:
                messages.error(
                    request,
                    f"Only {max(remaining, 0)} more image(s) fit \u2014 "
                    f"a product holds at most {MAX_PRODUCT_IMAGES}.",
                )
            else:
                errors = []
                for upload in uploads:
                    try:
                        create_product_image(
                            product=product,
                            image=upload,
                            alt_text=alt_text,
                            is_primary=not images,
                            display_order=len(images),
                        )
                        images = list(
                            product.images.all().order_by(
                                "-is_primary", "display_order", "uploaded_at"
                            )
                        )
                    except ValidationError as exc:
                        errors.append(f"{upload.name}: {' '.join(exc.messages)}")
                    except Exception:  # pragma: no cover - storage failures
                        errors.append(f"{upload.name}: could not be processed.")

                if errors:
                    for error in errors:
                        messages.error(request, error)
                else:
                    messages.success(
                        request,
                        f"{len(uploads)} image(s) uploaded and optimised.",
                    )
                    return redirect(_step_url(product, "options"))

    context = shell_context(
        request,
        active="products",
        title=product.name,
        subtitle="Step 3 of 4 \u00b7 Images",
    )
    context.update(
        {
            "product": product,
            "images": images,
            "remaining": MAX_PRODUCT_IMAGES - len(images),
            "max_images": MAX_PRODUCT_IMAGES,
            "wizard": _wizard_state("images", product),
        }
    )
    return render(request, "dashboard/products/images.html", context)


# --- Step 4: options & variants ------------------------------------------


def _options_step(request, product):
    assignments = {
        a.option_id: a
        for a in product.option_assignments.select_related("option").prefetch_related(
            "values"
        )
    }

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "create_option":
            return _create_option(request, product)

        if action == "save_options":
            return _save_option_values(request, product)

        if action == "create_option_value":
            return _create_option_value(request, product)

        if action == "save_variants":
            return _save_variants(request, product)

        if action == "finish":
            return _finish_product(request, product)

    # Re-read assignments after any POST redirect.
    assignments = {
        a.option_id: a
        for a in product.option_assignments.select_related("option").prefetch_related(
            "values"
        )
    }

    option_rows = []
    for assignment in assignments.values():
        option_rows.append(
            {
                "assignment": assignment,
                "option": assignment.option,
                "values": list(assignment.values.all()),
            }
        )

    combos = _combinations(list(assignments.values()))
    existing = {}
    variant_images = {}
    for variant in product.variants.prefetch_related("option_values").prefetch_related("images"):
        key = combo_key([ov.option_value_id for ov in variant.option_values.all()])
        existing[key] = variant
        variant_images[variant.pk] = list(variant.images.all())

    for combo in combos:
        variant = existing.get(combo["key"])
        combo["variant"] = variant
        combo["sku"] = variant.sku if variant else combo["suggested_sku"]
        combo["stock"] = variant.stock_quantity if variant else 0
        combo["price"] = variant.price_override if variant else None
        combo["images"] = variant_images.get(variant.pk, []) if variant else []

    unused_options = ProductOption.objects.exclude(
        pk__in=list(assignments.keys())
    ).prefetch_related("values").order_by("name")

    all_options = ProductOption.objects.order_by("name").prefetch_related("values")
    value_map = {
        str(option.pk): [value.value for value in option.values.all()]
        for option in all_options
    }

    has_images = product.images.exists()

    context = shell_context(
        request,
        active="products",
        title=product.name,
        subtitle="Step 4 of 4 \u00b7 Options & stock",
    )
    context.update(
        {
            "product": product,
            "option_rows": option_rows,
            "combos": combos,
            "unused_options": unused_options,
            "new_option_form": NewOptionForm(),
            "new_value_form": NewOptionValueForm(),
            "all_options": all_options,
            "value_map": value_map,
            "has_images": has_images,
            "image_count": product.images.count(),
            "variant_count": product.variants.count(),
            "wizard": _wizard_state("options", product),
            "can_finish": has_images and product.variants.exists(),
        }
    )
    return render(request, "dashboard/products/options.html", context)


def _slug_for_product(product):
    return (product.slug or "nd")[:12].upper().replace("-", "")


COMBO_SEP = "_"


def combo_key(value_ids):
    """Stable, form-safe key for a set of option values.

    UUIDs contain hyphens, so the separator must be something else —
    otherwise a key split on "-" truncates each id to its first group.
    """
    return COMBO_SEP.join(sorted(str(v) for v in value_ids))


def combo_value_ids(key):
    """Inverse of :func:`combo_key`."""
    return [part for part in (key or "").split(COMBO_SEP) if part]


def _combinations(assignments):
    """Cartesian product of the selected values across assigned options."""
    if not assignments:
        return []

    pools = [
        (a.option, list(a.values.all().order_by("value")))
        for a in sorted(assignments, key=lambda a: a.option.name)
        if a.values.exists()
    ]

    if not pools:
        return []

    combos = [([], [])]
    for option, values in pools:
        next_combos = []
        for value_ids, labels in combos:
            for value in values:
                next_combos.append(
                    (
                        value_ids + [str(value.pk)],
                        labels + [f"{option.name}: {value.value}"],
                    )
                )
        combos = next_combos

    prefix = _slug_for_product(assignments[0].product) if assignments else "ND"

    rows = []
    for value_ids, labels in combos:
        rows.append(
            {
                "key": combo_key(value_ids),
                "value_ids": value_ids,
                "label": " / ".join(labels),
                "suggested_sku": f"{prefix}-"
                + "-".join(
                    part.split(": ")[-1][:3].upper().replace(" ", "")
                    for part in labels
                ),
            }
        )
    return rows


def _create_option(request, product):
    form = NewOptionForm(request.POST)
    if not form.is_valid():
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(request, error)
        return redirect(_step_url(product, "options"))

    from django.utils.text import slugify

    option = ProductOption.objects.create(
        name=form.cleaned_data["name"],
        slug=slugify(form.cleaned_data["name"]),
    )
    ProductOptionValue.objects.bulk_create(
        [
            ProductOptionValue(option=option, value=value)
            for value in form.cleaned_data["values"]
        ]
    )
    messages.success(
        request, f"Option \u201c{option.name}\u201d created with "
        f"{len(form.cleaned_data['values'])} values."
    )
    return redirect(_step_url(product, "options"))


def _create_option_value(request, product):
    """Add new values to an option that already exists.

    Values are catalogue-wide (shared by every product that uses the
    option), so the option is not limited to the ones assigned here.
    """
    form = NewOptionValueForm(request.POST)
    if not form.is_valid():
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(request, error)
        return redirect(_step_url(product, "options"))

    option = form.cleaned_data["option"]
    values = form.cleaned_data["values"]

    existing = {
        value.lower()
        for value in option.values.values_list("value", flat=True)
    }
    to_create = []
    for value in values:
        if value.lower() in existing:
            continue
        existing.add(value.lower())
        to_create.append(ProductOptionValue(option=option, value=value))

    if to_create:
        ProductOptionValue.objects.bulk_create(to_create)
        messages.success(
            request,
            f"{len(to_create)} value(s) added to \u201c{option.name}\u201d.",
        )
    else:
        messages.info(
            request, f"\u201c{option.name}\u201d already has those values."
        )
    return redirect(_step_url(product, "options"))


def _save_option_values(request, product):
    """Attach the chosen option (and its permitted values) to the product."""
    option_ids = request.POST.getlist("option_ids")
    saved = 0
    errors = []

    # Remove assignments that are no longer ticked.
    for assignment in product.option_assignments.all():
        if str(assignment.option_id) not in option_ids:
            assignment.delete()

    for option_id in option_ids:
        option = ProductOption.objects.filter(pk=option_id).first()
        if option is None:
            continue

        value_ids = request.POST.getlist(f"values_{option_id}")
        values = list(ProductOptionValue.objects.filter(pk__in=value_ids, option=option))

        if not values:
            errors.append(
                f"Choose at least one value for \u201c{option.name}\u201d, "
                "or untick the option."
            )
            continue

        assignment, _ = ProductOptionAssignment.objects.get_or_create(
            product=product, option=option
        )
        assignment.values.set(values)
        saved += 1

    if errors:
        for error in errors:
            messages.error(request, error)
    elif saved:
        messages.success(request, "Option values saved.")

    return redirect(_step_url(product, "options"))


def _save_variants(request, product):
    """Create the variants described by the posted rows.

    Each row may carry one image (``image_<key>``), stored against the
    variant through ``create_product_image`` once the variant exists.
    """
    keys = request.POST.getlist("combo_key")
    created, skipped, errors = 0, 0, []
    pending_images = []
    images_saved, image_errors = 0, []

    for key in keys:
        sku = (request.POST.get(f"sku_{key}") or "").strip()
        stock = request.POST.get(f"stock_{key}") or "0"
        price = (request.POST.get(f"price_{key}") or "").strip()
        upload = request.FILES.get(f"image_{key}")

        if not sku:
            skipped += 1
            continue

        existing_variant = product.variants.filter(sku__iexact=sku).first()
        if existing_variant is not None:
            skipped += 1
            if upload:
                pending_images.append((existing_variant, upload))
            continue

        value_ids = combo_value_ids(key)
        try:
            price_override = Decimal(price) if price else None
            stock_quantity = int(stock or 0)
        except (ArithmeticError, ValueError):
            errors.append(f"{sku}: stock and price must be numbers.")
            continue

        try:
            variant = create_product_variant(
                product=product,
                sku=sku,
                option_values=value_ids,
                price_override=price_override,
                stock_quantity=stock_quantity,
                is_active=True,
            )
        except ValidationError as exc:
            errors.append(f"{sku}: {' '.join(exc.messages)}")
        else:
            created += 1
            if upload:
                pending_images.append((variant, upload))

    for variant, upload in pending_images:
        try:
            _attach_variant_image(variant, upload)
        except ValidationError as exc:
            image_errors.append(f"{variant.sku}: {' '.join(exc.messages)}")
        except Exception:  # pragma: no cover - storage failures
            image_errors.append(f"{variant.sku}: the image could not be processed.")
        else:
            images_saved += 1

    if created:
        messages.success(request, f"{created} variant(s) created.")
    if images_saved:
        messages.success(request, f"{images_saved} variant image(s) saved.")
    if skipped:
        messages.info(request, f"{skipped} row(s) skipped \u2014 no SKU, or already exists.")
    for error in errors:
        messages.error(request, error)
    for error in image_errors:
        messages.error(request, error)

    return redirect(_step_url(product, "options"))


def _attach_variant_image(variant, upload):
    """Create or replace the single image stored against a variant."""
    existing = variant.images.first()
    if existing is not None:
        return update_product_image(
            product_image=existing,
            image=upload,
            variant=variant,
            alt_text=variant.sku,
            is_primary=existing.is_primary,
            display_order=existing.display_order,
        )
    return create_product_image(
        product=variant.product,
        image=upload,
        variant=variant,
        alt_text=variant.sku,
        is_primary=False,
        display_order=0,
    )


def _upload_variant_image(request, product, variant):
    """Attach (or replace) the image for an existing variant."""
    upload = request.FILES.get("image")
    if not upload:
        messages.error(request, "Choose an image first.")
        return

    try:
        _attach_variant_image(variant, upload)
    except ValidationError as exc:
        messages.error(request, f"{variant.sku}: {' '.join(exc.messages)}")
    except Exception:  # pragma: no cover - storage failures
        messages.error(request, f"{variant.sku}: the image could not be processed.")
    else:
        messages.success(request, f"Image saved for {variant.sku}.")


def _remove_variant_image(request, product, variant):
    """Delete the image stored against a variant."""
    image = variant.images.first()
    if image is None:
        messages.info(request, f"{variant.sku} has no image to remove.")
        return
    try:
        delete_product_image(product_image=image)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Image removed from {variant.sku}.")


@dashboard_permission_required("catalogue.change_product")
@require_POST
def variant_image(request, product_id, variant_id):
    """Upload or replace the image for a variant."""
    product = get_object_or_404(Product, pk=product_id)
    variant = get_object_or_404(ProductVariant, pk=variant_id, product=product)
    _upload_variant_image(request, product, variant)
    return redirect(_step_url(product, "options"))


@dashboard_permission_required("catalogue.change_product")
@require_POST
def variant_image_remove(request, product_id, variant_id):
    """Remove the image stored against a variant."""
    product = get_object_or_404(Product, pk=product_id)
    variant = get_object_or_404(ProductVariant, pk=variant_id, product=product)
    _remove_variant_image(request, product, variant)
    return redirect(_step_url(product, "options"))


def _finish_product(request, product):
    """Save the final status/featured flags for a product.

    Activation is delegated to the catalogue service, which refuses to
    activate a product that has no images.
    """
    wants_featured = request.POST.get("is_featured") == "on"
    target_status = request.POST.get("status", Product.Status.DRAFT)

    if wants_featured != product.is_featured:
        product.is_featured = wants_featured
        product.save(update_fields=["is_featured", "updated_at"])

    if target_status == Product.Status.ACTIVE:
        try:
            activate_product(product=product)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return redirect(_step_url(product, "options"))
    elif product.status != Product.Status.DRAFT:
        product.status = Product.Status.DRAFT
        product.save(update_fields=["status", "updated_at"])

    product.refresh_from_db()
    messages.success(
        request,
        f"\u201c{product.name}\u201d saved as {product.get_status_display().lower()}.",
    )
    return redirect("dashboard:product_detail", product_id=product.pk)


def _done_step(request, product):
    return redirect("dashboard:product_detail", product_id=product.pk)
