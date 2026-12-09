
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


@transaction.atomic
def delete_product(*, product: Product) -> None:
    """
    Delete a product and its related image files safely.

    Database records are deleted inside the transaction.
    Physical image files are deleted only after the transaction
    successfully commits.
    """
    if not product.pk:
        raise ValidationError(
            "Save the product before attempting to delete it."
        )

    # Lock the product to prevent concurrent catalogue operations.
    try:
        product = Product.objects.select_for_update().get(
            pk=product.pk
        )
    except Product.DoesNotExist as exc:
        raise ValidationError(
            "The selected product does not exist."
        ) from exc

    # Capture the storage backend and file names before deletion.
    image_files = []

    images = ProductImage.objects.filter(
        product=product
    ).only(
        "image",
        "display_image",
        "thumbnail_image",
    )

    for image in images:
        for image_field in (
            image.image,
            image.display_image,
            image.thumbnail_image,
        ):
            if image_field.name:
                image_files.append(
                    (image_field.storage, image_field.name)
                )

    # Delete the product and its related database records.
    product.delete()

    # Remove physical files only after a successful commit.
    for storage, file_name in image_files:
        transaction.on_commit(
            lambda storage=storage, file_name=file_name: (
                storage.delete(file_name)
            )
        )
