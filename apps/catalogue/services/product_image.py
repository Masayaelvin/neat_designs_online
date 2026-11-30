
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.catalogue.models import Product, ProductImage, ProductVariant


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
    Create a product image while enforcing the product image limit.

    The product row is locked to serialize uploads for the same product
    and prevent concurrent requests from exceeding the image limit.
    """
    if not product.pk:
        raise ValidationError(
            "Save the product before uploading images."
        )

    # Lock the product to prevent concurrent uploads exceeding the limit.
    product = Product.objects.select_for_update().get(pk=product.pk)

    # Confirm that the selected variant belongs to this product.
    if variant is not None:
        if variant.product_id != product.pk:
            raise ValidationError(
                "The selected variant does not belong to this product."
            )

    # Count all product images, including variant-specific images.
    image_count = ProductImage.objects.filter(
        product=product
    ).count()

    if image_count >= MAX_PRODUCT_IMAGES:
        raise ValidationError(
            f"A product cannot have more than "
            f"{MAX_PRODUCT_IMAGES} images."
        )

    # The first image automatically becomes the primary image.
    has_primary_image = ProductImage.objects.filter(
        product=product,
        is_primary=True,
    ).exists()

    if not has_primary_image:
        is_primary = True

    # If this image is primary, remove the primary designation
    # from any existing image belonging to this product.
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

    # Run model and field validation before saving.
    product_image.full_clean()
    product_image.save(force_insert=True)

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
