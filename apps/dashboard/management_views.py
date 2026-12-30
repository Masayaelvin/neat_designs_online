"""Dashboard screens for records that previously needed Django admin."""

from django.contrib import messages
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.catalogue.models import Category

from .forms import CategoryForm
from .permissions import dashboard_permission_required
from .services import category_rows
from .views import shell_context


def _can(request, permission):
    return request.user.is_superuser or request.user.has_perm(permission)


def _form_page(request, *, active, title, subtitle, form, back_url, **extra):
    context = shell_context(request, active=active, title=title, subtitle=subtitle)
    context.update(
        {
            "form": form,
            "back_url": back_url,
            "submit_label": "Save changes",
            **extra,
        }
    )
    return render(request, "dashboard/form.html", context)


@dashboard_permission_required("catalogue.view_category")
def categories(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    product_counts = dict(
        Category.objects.annotate(n=Count("products")).values_list("pk", "n")
    )

    rows = category_rows()
    total = len(rows)
    if status in ("active", "inactive"):
        rows = [
            row
            for row in rows
            if row["obj"].is_active == (status == "active")
        ]
    if query:
        needle = query.lower()
        rows = [
            row
            for row in rows
            if needle in row["obj"].name.lower()
            or needle in row["obj"].slug.lower()
        ]
    for row in rows:
        row["product_count"] = product_counts.get(row["obj"].pk, 0)
        row["indent"] = row["depth"] * 22

    context = shell_context(
        request,
        active="categories",
        title="Categories",
        subtitle=f"{total} categor{'y' if total == 1 else 'ies'}",
    )
    context.update(
        {
            "rows": rows,
            "query": query,
            "status": status,
            "can_add": _can(request, "catalogue.add_category"),
            "can_change": _can(request, "catalogue.change_category"),
            "can_delete": _can(request, "catalogue.delete_category"),
        }
    )
    return render(request, "dashboard/categories/list.html", context)


@dashboard_permission_required("catalogue.view_category")
def category_detail(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    path = next(
        (
            row["path"]
            for row in category_rows()
            if row["obj"].pk == category.pk
        ),
        category.name,
    )
    context = shell_context(
        request,
        active="categories",
        title=category.name,
        subtitle=path,
    )
    context.update(
        {
            "category": category,
            "path": path,
            "children": category.children.all(),
            "products": category.products.all(),
            "can_add": _can(request, "catalogue.add_category"),
            "can_change": _can(request, "catalogue.change_category"),
            "can_delete": _can(request, "catalogue.delete_category"),
        }
    )
    return render(request, "dashboard/categories/detail.html", context)


def _category_form(request, category):
    adding = category is None
    next_url = request.POST.get("next") or request.GET.get("next")
    form = CategoryForm(
        request.POST or None,
        request.FILES or None,
        instance=category or Category(),
        initial={"parent": request.GET.get("parent")} if adding else None,
    )
    title = "Add category" if adding else f"Edit {category.name}"
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(
            request,
            f"Category \"{saved.name}\" {'created' if adding else 'updated'}.",
        )
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("dashboard:category_detail", category_id=saved.pk)

    return _form_page(
        request,
        active="categories",
        title=title,
        subtitle="Categories group products in the storefront",
        form=form,
        back_url=reverse("dashboard:categories"),
        next_url=next_url,
        submit_label="Create category" if adding else "Save changes",
    )


@dashboard_permission_required("catalogue.add_category")
def category_create(request):
    return _category_form(request, None)


@dashboard_permission_required("catalogue.change_category")
def category_edit(request, category_id):
    return _category_form(
        request,
        get_object_or_404(Category, pk=category_id),
    )


@dashboard_permission_required("catalogue.delete_category")
@require_POST
def category_delete(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    name = category.name
    try:
        category.delete()
    except ProtectedError:
        messages.error(
            request,
            f"\"{name}\" has subcategories. Move or delete them first.",
        )
        return redirect("dashboard:category_detail", category_id=category_id)
    messages.success(request, f"Category \"{name}\" deleted.")
    return redirect("dashboard:categories")
