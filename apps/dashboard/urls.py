from django.urls import path
from django.views.generic import RedirectView

from . import management_views, views

app_name = "dashboard"

urlpatterns = [
    path(
        "",
        RedirectView.as_view(pattern_name="dashboard:overview", permanent=False),
        name="admin_root",
    ),
    path("login/", views.admin_login, name="login"),
    path("logout/", views.admin_logout, name="logout"),
    path("staff/", views.staff_accounts, name="staff_accounts"),
    path("staff/new/", views.staff_account_create, name="staff_account_create"),
    path(
        "staff/<uuid:user_id>/toggle/",
        views.staff_account_toggle,
        name="staff_account_toggle",
    ),
    path("dashboard/", views.overview, name="overview"),
    path("dashboard/analytics/", views.analytics, name="analytics"),
    path("dashboard/orders/", views.orders, name="orders"),
    path("dashboard/orders/<uuid:order_id>/", views.order_detail, name="order_detail"),
    path(
        "dashboard/orders/<uuid:order_id>/advance/",
        views.order_advance,
        name="order_advance",
    ),
    path("dashboard/products/", views.products, name="products"),
    path("dashboard/products/new/", views.product_create, name="product_create"),
    path(
        "dashboard/products/<uuid:product_id>/",
        views.product_detail,
        name="product_detail",
    ),
    path(
        "dashboard/products/<uuid:product_id>/edit/<str:step>/",
        views.product_edit,
        name="product_edit",
    ),
    path(
        "dashboard/products/<uuid:product_id>/activate/",
        views.product_activate,
        name="product_activate",
    ),
    path(
        "dashboard/products/<uuid:product_id>/delete/",
        views.product_delete,
        name="product_delete",
    ),
    path(
        "dashboard/products/<uuid:product_id>/images/<uuid:image_id>/primary/",
        views.product_image_primary,
        name="product_image_primary",
    ),
    path(
        "dashboard/products/<uuid:product_id>/images/<uuid:image_id>/delete/",
        views.product_image_delete,
        name="product_image_delete",
    ),
    path(
        "dashboard/products/<uuid:product_id>/variants/<uuid:variant_id>/image/",
        views.variant_image,
        name="variant_image",
    ),
    path(
        "dashboard/products/<uuid:product_id>/variants/<uuid:variant_id>/image/remove/",
        views.variant_image_remove,
        name="variant_image_remove",
    ),
    path("dashboard/customers/", views.customers, name="customers"),
    path("dashboard/delivery/", views.delivery_management, name="delivery"),
    path(
        "dashboard/delivery/services/new/",
        views.delivery_service_create,
        name="delivery_service_create",
    ),
    path(
        "dashboard/delivery/services/<uuid:courier_id>/toggle/",
        views.delivery_service_toggle,
        name="delivery_service_toggle",
    ),
    path(
        "dashboard/delivery/destinations/new/",
        views.delivery_destination_create,
        name="delivery_destination_create",
    ),
    path(
        "dashboard/delivery/destinations/<uuid:destination_id>/toggle/",
        views.delivery_destination_toggle,
        name="delivery_destination_toggle",
    ),
    path(
        "dashboard/categories/",
        management_views.categories,
        name="categories",
    ),
    path(
        "dashboard/categories/new/",
        management_views.category_create,
        name="category_create",
    ),
    path(
        "dashboard/categories/<int:category_id>/",
        management_views.category_detail,
        name="category_detail",
    ),
    path(
        "dashboard/categories/<int:category_id>/edit/",
        management_views.category_edit,
        name="category_edit",
    ),
    path(
        "dashboard/categories/<int:category_id>/delete/",
        management_views.category_delete,
        name="category_delete",
    ),
]
