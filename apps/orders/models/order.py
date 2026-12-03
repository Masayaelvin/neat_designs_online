
import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from django.conf import settings
from apps.delivery.choices import DeliveryMethod
from apps.orders.choices import OrderStatus


class Order(models.Model):
    """
        Create an order from an authenticated customer's database cart.

        Revalidate cart items, stock, prices, address, and delivery details
        before creating the order. Stock is deducted and cart items are
        deleted within the same database transaction. Both changes roll
        back if order creation fails.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    order_number = models.CharField(
        max_length=30,
        unique=True,
        blank=True,
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="orders",
    )

    # Customer details captured when the order is placed.
    customer_name = models.CharField(max_length=150)
    customer_email = models.EmailField()
    customer_phone = models.CharField(max_length=30)

    # Delivery method and destination snapshots.
    delivery_method = models.CharField(
        max_length=30,
        choices=DeliveryMethod.choices,
    )
    courier_destination = models.ForeignKey(
        "delivery.CourierDestination",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    courier_name = models.CharField(max_length=150, blank=True)
    destination_name = models.CharField(max_length=150, blank=True)
    destination_address = models.CharField(max_length=255, blank=True)

    # Customer delivery address snapshot.
    recipient_name = models.CharField(max_length=150, blank=True)
    recipient_phone = models.CharField(max_length=30, blank=True)
    delivery_county = models.CharField(max_length=100, blank=True)
    delivery_town = models.CharField(max_length=100, blank=True)
    delivery_estate = models.CharField(max_length=150, blank=True)

    # Delivery cost snapshots.
    courier_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    handling_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    delivery_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )

    # Order totals.
    subtotal = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    total = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="KES")

    status = models.CharField(
        max_length=30,
        choices=OrderStatus.choices,
        default=OrderStatus.PENDING_PAYMENT,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("customer", "created_at")),
            models.Index(fields=("status", "created_at")),
        ]

    def save(self, *args, **kwargs):
        if not self.order_number:
            date_part = timezone.now().strftime("%Y%m%d")
            reference = uuid.uuid4().hex[:8].upper()
            self.order_number = f"ND-{date_part}-{reference}"

        super().save(*args, **kwargs)

    def __str__(self):
        return self.order_number or str(self.id)
