
from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.catalogue.models import (
    Product,
    ProductOptionValue,
    ProductVariant,
    VariantOptionValue,
)


def validate_variant_combination(
    *,
    product: Product,
    option_values: Iterable[ProductOptionValue | UUID | str],
    exclude_variant: ProductVariant | None = None,
) -> list[ProductOptionValue]:
    """
    Validate an option combination for a product.

    A valid combination contains exactly one permitted value for every
    option assigned to the product. Existing combinations are rejected.
    """
    if not product.pk:
        raise ValidationError(
            "Save the product before creating variants."
        )

    # Get the permitted values for each option assigned to this product.
    assignments = product.option_assignments.prefetch_related("values")

    allowed_values = {
        assignment.option_id: {
            value.pk for value in assignment.values.all()
        }
        for assignment in assignments
    }

    # Normalize submitted values into primary keys.
    submitted_ids = [
        value.pk if isinstance(value, ProductOptionValue) else value
        for value in option_values
    ]

    if len(submitted_ids) != len(set(submitted_ids)):
        raise ValidationError(
            "Duplicate option values were submitted."
        )

    selected_values = list(
        ProductOptionValue.objects.filter(
            pk__in=submitted_ids
        ).select_related("option")
    )

    if len(selected_values) != len(submitted_ids):
        raise ValidationError(
            "One or more selected option values do not exist."
        )

    # Group selected values by their parent option.
    values_by_option = defaultdict(list)

    for value in selected_values:
        values_by_option[value.option_id].append(value)

    # Require exactly the options assigned to this product.
    if set(values_by_option) != set(allowed_values):
        raise ValidationError(
            "A variant must have exactly one value for every "
            "option assigned to its product."
        )

    for option_id, values in values_by_option.items():
        if len(values) != 1:
            raise ValidationError(
                "A variant cannot have multiple values "
                "for the same option."
            )

        if values[0].pk not in allowed_values[option_id]:
            raise ValidationError(
                f"'{values[0]}' is not an allowed value "
                "for this product."
            )

    selected_ids = {value.pk for value in selected_values}

    # Prevent duplicate combinations, including inactive variants.
    existing_variants = ProductVariant.objects.filter(
        product=product
    ).prefetch_related("option_values")

    if exclude_variant and exclude_variant.pk:
        existing_variants = existing_variants.exclude(
            pk=exclude_variant.pk
        )

    for existing_variant in existing_variants:
        existing_ids = {
            assignment.option_value_id
            for assignment in existing_variant.option_values.all()
        }

        if existing_ids == selected_ids:
            raise ValidationError(
                "A variant with this option combination "
                "already exists."
            )

    return selected_values


@transaction.atomic
def create_product_variant(
    *,
    product: Product,
    sku: str,
    option_values: Iterable[ProductOptionValue | UUID | str],
    price_override=None,
    stock_quantity: int = 0,
    is_active: bool = True,
) -> ProductVariant:
    """
    Create a product variant after validating its option combination.

    The product row is locked to prevent concurrent requests from
    creating duplicate variants for the same product.
    """
    if not product.pk:
        raise ValidationError(
            "Save the product before creating variants."
        )

    # Serialize variant creation for this product.
    product = Product.objects.select_for_update().get(pk=product.pk)

    selected_values = validate_variant_combination(
        product=product,
        option_values=option_values,
    )

    variant = ProductVariant(
        product=product,
        sku=sku,
        price_override=price_override,
        stock_quantity=stock_quantity,
        is_active=is_active,
    )

    variant.full_clean()
    variant.save(force_insert=True)

    VariantOptionValue.objects.bulk_create(
        [
            VariantOptionValue(
                variant=variant,
                option_value=value,
            )
            for value in selected_values
        ]
    )

    return variant
