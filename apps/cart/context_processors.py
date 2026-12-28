from django.db.models import Sum

from apps.cart.models import CartItem
from apps.cart.services import SESSION_CART_KEY


def cart_summary(request):
    """
    Make the current cart quantity available to every template.

    Includes all saved items, even those that need stock or
    availability attention.
    """
    if request.user.is_authenticated:
        quantity = (
            CartItem.objects.filter(
                cart__user=request.user,
            ).aggregate(
                total=Sum("quantity"),
            )["total"]
            or 0
        )
    else:
        session_cart = request.session.get(SESSION_CART_KEY, {})

        if not isinstance(session_cart, dict):
            quantity = 0
        else:
            quantity = 0

            for value in session_cart.values():
                try:
                    item_quantity = int(value)

                    if item_quantity > 0:
                        quantity += item_quantity
                except (ValueError, TypeError):
                    continue

    return {"cart_quantity": quantity}
