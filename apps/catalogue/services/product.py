
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.catalogue.models import Product, ProductImage


@transaction.atomic
def activate_product(*, product: Product) -> Product:
    """
    Activate a product only when it has at least one image.

    The product row is locked to prevent concurrent activation
    and image-management operations from racing each other.
    """
    if not product.pk:
        raise ValidationError(
            "Save the product before activating it."
        )

    # Lock the product while checking its images and changing status.
    product = Product.objects.select_for_update().get(
        pk=product.pk
    )

    has_images = ProductImage.objects.filter(
        product=product
    ).exists()

    if not has_images:
        raise ValidationError(
            "A product must have at least one image before "
            "it can be activated."
        )

    product.status = Product.Status.ACTIVE
    product.save(update_fields=["status", "updated_at"])

    return product
