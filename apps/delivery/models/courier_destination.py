
import uuid

from django.core.validators import MinValueValidator
from django.db import models


class CourierDestination(models.Model):
    """A destination or collection point served by a courier."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    courier = models.ForeignKey(
        "delivery.Courier",
        on_delete=models.PROTECT,
        related_name="destinations",
    )
    county = models.CharField(max_length=100)
    town = models.CharField(max_length=100)
    destination_name = models.CharField(
        max_length=150,
        help_text="Collection station, parcel office, or destination name.",
    )
    destination_address = models.CharField(
        max_length=255,
        blank=True,
        help_text="Physical address or directions for collecting the parcel.",
    )
    courier_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text="Amount charged to Neat Designs by the courier.",
    )
    handling_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=60.00,
        validators=[MinValueValidator(0)],
        help_text="Additional amount charged by Neat Designs.",
    )
    estimated_delivery_days = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Estimated delivery time in days, if known.",
    )
    is_active = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("display_order", "county", "town", "destination_name")
        constraints = [
            models.UniqueConstraint(
                fields=(
                    "courier",
                    "county",
                    "town",
                    "destination_name",
                ),
                name="unique_courier_destination",
            ),
        ]
        indexes = [
            models.Index(fields=("courier", "is_active")),
            models.Index(fields=("county", "town")),
        ]

    @property
    def customer_delivery_fee(self):
        """Return the total delivery amount charged to the customer."""
        return self.courier_fee + self.handling_fee

    def __str__(self):
        return (
            f"{self.courier.name} - {self.destination_name} "
            f"({self.town}, {self.county})"
        )
