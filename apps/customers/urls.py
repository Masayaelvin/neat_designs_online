from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "customers"

urlpatterns = [
    path(
        "",
        RedirectView.as_view(
            pattern_name="customers:dashboard",
            permanent=False,
        ),
        name="home",
    ),
    path("addresses/", views.address_list, name="address_list"),
    path("addresses/add/", views.address_create, name="address_create"),
    path(
        "addresses/<int:address_id>/edit/",
        views.address_edit,
        name="address_edit",
    ),
    path(
        "addresses/<int:address_id>/delete/",
        views.address_delete,
        name="address_delete",
    ),
    path(
        "addresses/<int:address_id>/default/",
        views.address_set_default,
        name="address_set_default",
    ),
    path(
        "account/",
        views.dashboard,
        name="dashboard"
    ),
    path("account/personal-details/", views.profile, name="profile"),
    path(
        "account/orders/",
        views.order_history,
        name="orders",
    ),
    path(
        "account/orders/<uuid:order_id>/",
        views.order_detail,
        name="order_detail",
    ),
    path(
        "account/security/",
        views.security,
        name="security",
    ),
    path(
        "account/security/sessions/",
        views.active_sessions,
        name="active_sessions",
    ),
    path(
        "account/security/sessions/<int:session_id>/revoke/",
        views.revoke_session,
        name="revoke_session",
    ),
    path(
        "account/security/sessions/revoke-others/",
        views.revoke_other_sessions,
        name="revoke_other_sessions",
    ),
    
]