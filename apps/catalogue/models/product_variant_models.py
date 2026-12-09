import uuid

from django.core.validators import MinValueValidator
from django.db import models


class ProductVariant(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    product = models.ForeignKey(
        "catalogue.Product",
        on_delete=models.CASCADE,
        related_name="variants",
    )

    sku = models.CharField(
        max_length=100,
        unique=True,
    )

    price_override = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    stock_quantity = models.PositiveIntegerField(default=0)

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["product", "is_active"]),
        ]

    @property
    def effective_price(self):
        if self.price_override is not None:
            return self.price_override

        return self.product.base_price

    def __str__(self):
        return f"{self.product.name} - {self.sku}"


class VariantOptionValue(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        related_name="option_values",
    )

    option_value = models.ForeignKey(
        "catalogue.ProductOptionValue",
        on_delete=models.PROTECT,
        related_name="variant_assignments",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["variant", "option_value"],
                name="unique_variant_option_value",
            ),
        ]

    def __str__(self):
        return f"{self.variant.sku} - {self.option_value.value}"    