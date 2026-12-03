
import uuid
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import models
from django.db import transaction


def product_image_upload_path(instance, filename):
    """
    Generate a unique upload path for each product image.

    Original filenames are not retained to avoid filename collisions
    and exposing uploaded filenames.
    """
    extension = Path(filename).suffix.lower()

    return (
        f"products/{instance.product_id}/"
        f"{uuid.uuid4().hex}{extension}"
    )

def product_image_derivative_upload_path(instance, filename):
    """Generate a unique storage path for image derivatives."""
    return (
        f"products/{instance.product_id}/derivatives/"
        f"{instance.pk}/{filename}"
    )


class ProductImage(models.Model):
    """Store images belonging to a product or one of its variants."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    product = models.ForeignKey(
        "catalogue.Product",
        on_delete=models.CASCADE,
        related_name="images",
    )

    variant = models.ForeignKey(
        "catalogue.ProductVariant",
        on_delete=models.CASCADE,
        related_name="images",
        null=True,
        blank=True,
    )

    image = models.ImageField(
        upload_to=product_image_upload_path,
    )

    display_image = models.ImageField(
        upload_to=product_image_derivative_upload_path,
        blank=True,
        editable=False,
        max_length=500,  # Allow for long paths in derivative storage.
    )

    thumbnail_image = models.ImageField(
        upload_to=product_image_derivative_upload_path,
        blank=True,
        editable=False,
        max_length=500,  # Allow for long paths in derivative storage.
    )

    alt_text = models.CharField(
        max_length=255,
        blank=True,
    )

    is_primary = models.BooleanField(default=False)

    display_order = models.PositiveSmallIntegerField(default=0)

    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("display_order", "uploaded_at")

        indexes = [
            models.Index(
                fields=("product", "display_order"),
            ),
            models.Index(
                fields=("product", "is_primary"),
            ),
        ]

    def clean(self):
        """Ensure a variant image belongs to the selected product."""
        super().clean()

        if (
            self.variant_id
            and self.product_id
            and self.variant.product_id != self.product_id
        ):
            raise ValidationError({
                "variant": (
                    "The selected variant must belong "
                    "to the selected product."
                )
            })

    def __str__(self):
        return f"Image for {self.product.name}"
