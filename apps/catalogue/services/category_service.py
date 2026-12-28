from collections.abc import Iterable

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.catalogue.models.category_models import Category


def validate_product_categories(
    categories: Iterable[Category],
) -> list[Category]:
    """
    Validate category assignments for a product.

    Rules:
    - All categories must belong to the same top-level category.
    - Parent and descendant categories cannot both be assigned.
    - Selected categories and their ancestors must be active.
    """

    category_list = list(categories)

    # Remove duplicate category selections.
    unique_categories = {category.pk: category for category in category_list}

    category_list = list(unique_categories.values())

    if not category_list:
        return []

    selected_ids = set(unique_categories.keys())
    root_ids = set()

    for category in category_list:
        if category.pk is None:
            raise ValidationError("All assigned categories must be saved first.")

        if not category.is_active:
            raise ValidationError(
                f"'{category.name}' is inactive and cannot be assigned."
            )

        current = category

        while current.parent_id:
            parent = current.parent

            if parent is None:
                raise ValidationError("Category hierarchy contains a missing parent.")

            if not parent.is_active:
                raise ValidationError(
                    f"'{parent.name}' is inactive. "
                    "Categories under inactive parents cannot be assigned."
                )

            if parent.pk in selected_ids:
                raise ValidationError(
                    "A product cannot be assigned both a parent category "
                    "and one of its subcategories."
                )

            current = parent

        if current.pk is None:
            raise ValidationError("All assigned categories must be saved first.")

        root_ids.add(current.pk)

    if len(root_ids) > 1:
        raise ValidationError(
            "All product categories must belong to the same top-level category."
        )

    return category_list


@transaction.atomic
def assign_product_categories(
    product,
    categories: Iterable[Category],
) -> None:
    """
    Validate and assign categories to an existing product.
    """

    if not product.pk:
        raise ValidationError("Save the product before assigning categories.")

    valid_categories = validate_product_categories(categories)

    product.categories.set(valid_categories)
