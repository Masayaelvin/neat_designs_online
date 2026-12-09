from django.core.exceptions import ValidationError
from django.db import transaction

from apps.catalogue.models import Product, ProductImage, ProductVariant
from apps.catalogue.services.image_processing_service import (
    generate_image_derivatives,
)


MAX_PRODUCT_IMAGES = 5


@transaction.atomic
def create_product_image(
    *,
    product: Product,
    image,
    variant: ProductVariant | None = None,
    alt_text: str = "",
    is_primary: bool = False,
    display_order: int = 0,
) -> ProductImage:
    """
    Create a product image and generate optimized derivatives.

    The original upload is retained. Display and thumbnail versions
    are generated during upload and stored separately.
    """
    if not product.pk:
        raise ValidationError(
            "Save the product before uploading images."
        )

    # Validate and process the uploaded file before locking the product.
    derivatives = generate_image_derivatives(image)

    # Lock the product to prevent concurrent uploads exceeding the limit.
    product = Product.objects.select_for_update().get(pk=product.pk)

    if variant is not None and variant.product_id != product.pk:
        raise ValidationError(
            "The selected variant does not belong to this product."
        )

    image_count = ProductImage.objects.filter(
        product=product
    ).count()

    if image_count >= MAX_PRODUCT_IMAGES:
        raise ValidationError(
            f"A product cannot have more than "
            f"{MAX_PRODUCT_IMAGES} images."
        )

    has_primary_image = ProductImage.objects.filter(
        product=product,
        is_primary=True,
    ).exists()

    if not has_primary_image:
        is_primary = True

    if is_primary:
        ProductImage.objects.filter(
            product=product,
            is_primary=True,
        ).update(is_primary=False)

    product_image = ProductImage(
        product=product,
        variant=variant,
        image=image,
        alt_text=alt_text,
        is_primary=is_primary,
        display_order=display_order,
    )

    product_image.full_clean()
    product_image.save(force_insert=True)

    # Save both derivatives using the configured Django storage backend.
    product_image.display_image.save(
        f"{product_image.pk}_display.webp",
        derivatives["display_image"],
        save=False,
    )

    product_image.thumbnail_image.save(
        f"{product_image.pk}_thumbnail.webp",
        derivatives["thumbnail_image"],
        save=False,
    )

    product_image.save(
        update_fields=[
            "display_image",
            "thumbnail_image",
        ]
    )

    return product_image


@transaction.atomic
def update_product_image(
    *,
    product_image: ProductImage,
    image=None,
    variant: ProductVariant | None = None,
    alt_text: str = "",
    is_primary: bool = False,
    display_order: int = 0,
) -> ProductImage:
    """
    Update product image metadata and optionally replace its original.

    When the original image changes, regenerate both optimized
    derivatives and remove superseded files after the transaction commits.
    """
    if not product_image.pk:
        raise ValidationError(
            "Save the product image before updating it."
        )

    # Lock the product to serialize image updates.
    product = Product.objects.select_for_update().get(
        pk=product_image.product_id
    )

    product_image = ProductImage.objects.select_for_update().get(
        pk=product_image.pk,
        product=product,
    )

    if variant is not None and variant.product_id != product.pk:
        raise ValidationError(
            "The selected variant does not belong to this product."
        )

    old_files = []

    for image_field in (
        product_image.image,
        product_image.display_image,
        product_image.thumbnail_image,
    ):
        if image_field.name:
            old_files.append(
                (image_field.storage, image_field.name)
            )

    new_files = []

    try:
        if image is not None:
            derivatives = generate_image_derivatives(image)

            # Store the replacement original and both derivatives.
            product_image.image.save(
                image.name,
                image,
                save=False,
            )
            new_files.append(
                (
                    product_image.image.storage,
                    product_image.image.name,
                )
            )

            product_image.display_image.save(
                f"{product_image.pk}_display.webp",
                derivatives["display_image"],
                save=False,
            )
            new_files.append(
                (
                    product_image.display_image.storage,
                    product_image.display_image.name,
                )
            )

            product_image.thumbnail_image.save(
                f"{product_image.pk}_thumbnail.webp",
                derivatives["thumbnail_image"],
                save=False,
            )
            new_files.append(
                (
                    product_image.thumbnail_image.storage,
                    product_image.thumbnail_image.name,
                )
            )

        product_image.variant = variant
        product_image.alt_text = alt_text
        product_image.is_primary = is_primary
        product_image.display_order = display_order

        product_image.full_clean()
        product_image.save()

    except Exception:
        # Clean up newly stored files if the update fails.
        for storage, file_name in new_files:
            storage.delete(file_name)

        raise

    if is_primary:
        ProductImage.objects.filter(
            product=product,
            is_primary=True,
        ).exclude(
            pk=product_image.pk,
        ).update(is_primary=False)

    # Remove superseded files only after a successful commit.
    new_file_names = {
        file_name
        for _, file_name in new_files
    }

    for storage, file_name in old_files:
        if file_name not in new_file_names:
            transaction.on_commit(
                lambda storage=storage, file_name=file_name: (
                    storage.delete(file_name)
                )
            )

    return product_image


@transaction.atomic
def set_primary_product_image(
    *,
    product_image: ProductImage,
) -> ProductImage:
    """
    Set an existing image as the primary image for its product.

    Only one image per product can be primary.
    """
    if not product_image.pk:
        raise ValidationError(
            "Save the image before setting it as primary."
        )

    # Lock the parent product to serialize primary-image changes.
    Product.objects.select_for_update().get(
        pk=product_image.product_id
    )

    # Clear the previous primary image.
    ProductImage.objects.filter(
        product_id=product_image.product_id,
        is_primary=True,
    ).update(is_primary=False)

    # Mark the selected image as primary.
    ProductImage.objects.filter(
        pk=product_image.pk,
        product_id=product_image.product_id,
    ).update(is_primary=True)

    product_image.is_primary = True

    return product_image


@transaction.atomic
def delete_product_image(*, product_image: ProductImage) -> None:
    """
    Delete a product image while preserving catalogue image rules.

    Active products must retain at least one image. If the deleted
    image is primary, another image is promoted automatically.

    The physical file is deleted only after the database transaction
    successfully commits.
    """
    if not product_image.pk:
        raise ValidationError(
            "Save the image before attempting to delete it."
        )

    # Lock the product so image creation, deletion and activation
    # operations cannot conflict with one another.
    product = Product.objects.select_for_update().get(
        pk=product_image.product_id
    )

    # Retrieve the image again inside the transaction.
    image = ProductImage.objects.select_for_update().filter(
        pk=product_image.pk,
        product=product,
    ).first()

    if image is None:
        raise ValidationError(
            "The selected product image does not exist."
        )

    images = ProductImage.objects.filter(product=product)
    image_count = images.count()

    # An active product must always retain at least one image.
    if (
        product.status == Product.Status.ACTIVE
        and image_count <= 1
    ):
        raise ValidationError(
            "An active product must have at least one image."
        )

    was_primary = image.is_primary

    # Capture storage information before deleting the database record.
    image_files = []

    for image_field in (
        image.image,
        image.display_image,
        image.thumbnail_image,
    ):
        if image_field.name:
            image_files.append(
                (image_field.storage, image_field.name)
            )

    # Delete the image record.
    image.delete()

    # Promote another image if the deleted image was primary.
    if was_primary:
        next_image = (
            ProductImage.objects.filter(product=product)
            .order_by("display_order", "uploaded_at", "pk")
            .first()
        )

        if next_image:
            next_image.is_primary = True
            next_image.save(update_fields=["is_primary"])

    # Delete the physical file only after the transaction commits.
    # Delete all physical image files only after the transaction commits.
    for storage, file_name in image_files:
        transaction.on_commit(
            lambda storage=storage, file_name=file_name: (
                storage.delete(file_name)
            )
        )