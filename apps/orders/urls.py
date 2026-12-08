from django.urls import path

from . import views


app_name = "orders"

urlpatterns = [
    path("", views.checkout, name="checkout"),
    path(
        "confirmation/<uuid:order_id>/",
        views.order_confirmation,
        name="confirmation",
    ),
    path(
        "payment/<uuid:order_id>/card/",
        views.start_card_payment_view,
        name="start_card_payment",
    ),
    path(
        "payment/paystack/callback/",
        views.paystack_callback,
        name="paystack_callback",
    ),
    path(
        "payment/paystack/webhook/",
        views.paystack_webhook,
        name="paystack_webhook",
    ),
]