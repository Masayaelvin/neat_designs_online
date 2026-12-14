from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("analytics/", views.analytics, name="analytics"),
    path("orders/", views.orders, name="orders"),
    path("orders/<uuid:order_id>/", views.order_detail, name="order_detail"),
    path(
        "orders/<uuid:order_id>/advance/",
        views.order_advance,
        name="order_advance",
    ),
    path("products/", views.products, name="products"),
    path("products/new/", views.product_create, name="product_create"),
    path(
        "products/<uuid:product_id>/",
        views.product_detail,
        name="product_detail",
    ),
    path(
        "products/<uuid:product_id>/edit/<str:step>/",
        views.product_edit,
        name="product_edit",
    ),
    path(
        "products/<uuid:product_id>/activate/",
        views.product_activate,
        name="product_activate",
    ),
    path(
        "products/<uuid:product_id>/delete/",
        views.product_delete,
        name="product_delete",
    ),
    path(
        "products/<uuid:product_id>/images/<uuid:image_id>/primary/",
        views.product_image_primary,
        name="product_image_primary",
    ),
    path(
        "products/<uuid:product_id>/images/<uuid:image_id>/delete/",
        views.product_image_delete,
        name="product_image_delete",
    ),
    path(
        "products/<uuid:product_id>/variants/<uuid:variant_id>/image/",
        views.variant_image,
        name="variant_image",
    ),
    path(
        "products/<uuid:product_id>/variants/<uuid:variant_id>/image/remove/",
        views.variant_image_remove,
        name="variant_image_remove",
    ),
    path("customers/", views.customers, name="customers"),
    path("marketing/", views.marketing, name="marketing"),
    path("reviews/", views.reviews, name="reviews"),
]
