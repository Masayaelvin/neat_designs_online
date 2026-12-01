
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.http import Http404
from django.db.models import Prefetch
from apps.catalogue.models import (
    Product,
    ProductImage,
    ProductOptionAssignment,
    ProductVariant,
    VariantOptionValue,
)

from apps.catalogue.models import Category, Product, ProductImage


def get_product_queryset():
    """
    Return active products with their images prefetched.

    Primary images are ordered first so templates can display the
    main product image without additional database queries.
    """
    product_images = ProductImage.objects.order_by(
        "-is_primary",
        "display_order",
        "uploaded_at",
    )

    return Product.objects.filter(
        status=Product.Status.ACTIVE,
    ).prefetch_related(
        Prefetch(
            "images",
            queryset=product_images,
            to_attr="storefront_images",
        )
    )


def get_active_categories():
    """Return active top-level categories."""
    return Category.objects.filter(
        is_active=True,
        parent__isnull=True,
    ).order_by("display_order", "name")


def render_product_listing(
    request,
    products,
    title,
    description="",
    selected_category=None,
):
    """
    Render a reusable product listing page.

    Supports sorting and pagination through query parameters.
    """
    sort = request.GET.get("sort", "newest")

    if sort == "price_low":
        products = products.order_by("base_price", "name")
    elif sort == "price_high":
        products = products.order_by("-base_price", "name")
    else:
        sort = "newest"
        products = products.order_by("-created_at")

    paginator = Paginator(products, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "title": title,
        "description": description,
        "page_obj": page_obj,
        "products": page_obj.object_list,
        "sort": sort,
        "categories": get_active_categories(),
        "selected_category": selected_category,
    }

    return render(
        request,
        "storefront/product_list.html",
        context,
    )


def home(request):
    """Display the storefront homepage."""
    categories = get_active_categories()[:4]

    active_products = get_product_queryset()

    new_arrivals = active_products.order_by("-created_at")[:8]

    featured_products = active_products.filter(
        is_featured=True,
    ).order_by("-created_at")[:4]

    context = {
        "categories": categories,
        "new_arrivals": new_arrivals,
        "featured_products": featured_products,
    }

    return render(request, "storefront/home.html", context)


def shop(request):
    """Display all active products."""
    products = get_product_queryset()

    return render_product_listing(
        request=request,
        products=products,
        title="Shop All",
        description="Explore the Neat Designs collection.",
    )


def search(request):
    """Search active products by name, brand, description or category."""
    query = request.GET.get("q", "").strip()

    products = get_product_queryset()

    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(brand__icontains=query)
            | Q(description__icontains=query)
            | Q(categories__name__icontains=query)
        ).distinct()
    else:
        products = products.none()

    response = render_product_listing(
        request=request,
        products=products,
        title="Search Results",
        description=f'Results for "{query}"' if query else "Enter a search term.",
    )

    return response


def category_products(request, category_path):
    """
    Display products assigned to a category or any of its descendants.

    Category paths follow the hierarchy, for example:
    women/shoes/
    """
    slugs = [slug for slug in category_path.split("/") if slug]

    # If no slugs are provided, return a 404 page.
    # This prevents the view from displaying all products when the category path is empty.
    if not slugs:
        return render(
            request,
            "404.html",
            status=404,
        )

    # Resolve the category path one level at a time.
    parent = None
    category = None

    for slug in slugs:
        category = get_object_or_404(
            Category,
            slug=slug,
            parent=parent,
            is_active=True,
        )
        parent = category

    # Collect this category and all active descendants.
    category_ids = [category.pk]
    pending_ids = [category.pk]

    while pending_ids:
        children = Category.objects.filter(
            parent_id__in=pending_ids,
            is_active=True,
        ).values_list("id", flat=True)

        pending_ids = list(children)
        category_ids.extend(pending_ids)

    products = get_product_queryset().filter(
        categories__id__in=category_ids,
    ).distinct()

    return render_product_listing(
        request=request,
        products=products,
        title=category.name,
        description=category.description,
        selected_category=category,
    )



def custom_404(request, exception):
    """
    Display the branded 404 page when a requested resource
    or URL cannot be found.
    """
    return render(
        request,
        "404.html",
        status=404,
    )

def product_detail(request, slug):
    """
    Display an active product and its available variants.

    Option assignments and variants are prefetched to avoid
    unnecessary database queries while rendering the page.
    """
    product_images = ProductImage.objects.order_by(
        "-is_primary",
        "display_order",
        "uploaded_at",
    )

    variant_option_values = VariantOptionValue.objects.select_related(
        "option_value",
        "option_value__option",
    )

    variant_images = ProductImage.objects.order_by(
        "-is_primary",
        "display_order",
        "uploaded_at",
    )

    variants = ProductVariant.objects.filter(
        is_active=True,
    ).prefetch_related(
        Prefetch(
            "option_values",
            queryset=variant_option_values,
            to_attr="storefront_option_values",
        ),
        Prefetch(
            "images",
            queryset=variant_images,
            to_attr="storefront_images",
        ),
    )

    assignments = ProductOptionAssignment.objects.select_related(
        "option",
    ).prefetch_related(
        "values",
    )

    product = get_object_or_404(
        Product.objects.filter(
            status=Product.Status.ACTIVE,
        ).prefetch_related(
            Prefetch(
                "images",
                queryset=product_images,
                to_attr="storefront_images",
            ),
            Prefetch(
                "variants",
                queryset=variants,
                to_attr="storefront_variants",
            ),
            Prefetch(
                "option_assignments",
                queryset=assignments,
                to_attr="storefront_option_assignments",
            ),
        ),
        slug=slug,
    )

    # Prepare variant data for the browser's option selector.
    variant_data = []

    for variant in product.storefront_variants:
        option_values = {
            item.option_value.option.slug: str(item.option_value_id)
            for item in variant.storefront_option_values
        }

        variant_data.append({
            "id": str(variant.pk),
            "sku": variant.sku,
            "price": str(variant.effective_price),
            "stock": variant.stock_quantity,
            "options": option_values,
        })

    context = {
        "product": product,
        "images": product.storefront_images,
        "option_assignments": (
            product.storefront_option_assignments
        ),
        "variant_data": variant_data,
    }

    return render(
        request,
        "storefront/product_detail.html",
        context,
    )
