
import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.orders.payment_choices import PaymentMethod, PaymentStatus


class Payment(models.Model):
    """A payment attempt associated with a customer order."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
    )
    status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    currency = models.CharField(max_length=3, default="KES")
    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
    )

    # References returned by the payment provider.
    provider_reference = models.CharField(
        max_length=150,
        blank=True,
        db_index=True,
    )
    provider_request_id = models.CharField(
        max_length=150,
        blank=True,
        db_index=True,
    )
    provider_transaction_id = models.CharField(
        max_length=150,
        blank=True,
        db_index=True,
    )
    provider_phone_number = models.CharField(
        max_length=20,
        blank=True,
    )
    provider_metadata = models.JSONField(
        default=dict,
        blank=True,
    )

    reconciliation_status = models.CharField(
        max_length=20,
        choices=[
            ("not_required", "Not required"),
            ("pending", "Pending"),
            ("manual_review", "Manual review"),
            ("resolved", "Resolved"),
        ],
        default="not_required",
        db_index=True,
    )
    failure_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gte=Decimal("0.00")),
                name="payment_amount_nonnegative",
            ),
        ]
        indexes = [
            models.Index(fields=("order", "status")),
        ]

    def __str__(self):
        return f"{self.order.order_number} - {self.get_method_display()}"
