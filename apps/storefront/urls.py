from django.urls import path

from . import views

app_name = "storefront"

urlpatterns = [
    path("", views.home, name="home"),
    path("shop/", views.shop, name="shop"),
    path("shop/search/", views.search, name="search"),
    path(
        "shop/category/<path:category_path>/",
        views.category_products,
        name="category",
    ),
    path(
        "shop/product/<slug:slug>/",
        views.product_detail,
        name="product_detail",
    ),
]