from django.db.models import Sum
from django.utils import timezone

from apps.orders.choices import OrderStatus
from apps.orders.models import OrderItem


def get_reserved_quantity(variant_id, *, now=None):
    """
    Return the quantity reserved by active, unpaid orders.

    Expired reservations are excluded automatically.
    """
    now = now or timezone.now()

    result = OrderItem.objects.filter(
        variant_id=variant_id,
        order__status=OrderStatus.PENDING_PAYMENT,
        order__reservation_expires_at__gt=now,
    ).aggregate(
        total_reserved=Sum("quantity"),
    )

    return result["total_reserved"] or 0


def get_available_stock(variant, *, now=None):
    """Return physical stock minus active reservations."""
    reserved_quantity = get_reserved_quantity(
        variant.pk,
        now=now,
    )

    return max(variant.stock_quantity - reserved_quantity, 0)