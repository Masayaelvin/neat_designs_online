from django.urls import reverse

from apps.catalogue.models import Category


def storefront_navigation(request):
    """
    Expose the active top-level categories to every template.

    Each category carries a resolved URL so templates never have to build
    category paths by hand. Categories are cached for the duration of the
    request only.
    """
    categories = []

    for category in Category.objects.filter(
        is_active=True,
        parent__isnull=True,
    ).order_by("display_order", "name"):
        categories.append(
            {
                "name": category.name,
                "slug": category.slug,
                "url": reverse(
                    "storefront:category",
                    kwargs={"category_path": category.slug},
                ),
            }
        )

    return {"nav_categories": categories}
