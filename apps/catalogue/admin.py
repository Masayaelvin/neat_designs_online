from django import forms
from django.contrib import admin
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.db import transaction
from django.forms.models import BaseInlineFormSet

from apps.catalogue.services.product_service import (
    activate_product,
    delete_product,
)

from apps.catalogue.services.product_image_service import (
    create_product_image,
    delete_product_image,
    set_primary_product_image,
    update_product_image,
)

from apps.catalogue.services.variant_service import (
    create_product_variant,
    validate_variant_combination,
)

from .models import (
    Category,
    Product,
    ProductImage,
    ProductOption,
    ProductOptionAssignment,
    ProductOptionValue,
    ProductVariant,
)



@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    """Admin configuration for product categories."""

    list_display = (
        "name",
        "parent",
        "is_active",
        "display_order",
        "created_at",
    )

    list_filter = (
        "is_active",
        "parent",
    )

    search_fields = (
        "name",
        "slug",
    )

    prepopulated_fields = {
        "slug": ("name",),
    }

    ordering = (
        "display_order",
        "name",
    )

    list_editable = (
        "is_active",
        "display_order",
    )

    autocomplete_fields = ("parent",)



class ProductImageInlineFormSet(BaseInlineFormSet):
    """Route new inline image uploads through the image service."""

    def save_new(self, form, commit=True):
        """Create a new image using the catalogue image service."""
        if not commit:
            return super().save_new(form, commit=False)

        image = form.save(commit=False)

        return create_product_image(
            product=self.instance,
            variant=image.variant,
            image=image.image,
            alt_text=image.alt_text,
            is_primary=image.is_primary,
            display_order=image.display_order,
        )

    def save_existing(self, form, instance, commit=True):
        """Update an existing image through the catalogue service."""
        if not commit:
            return form.save(commit=False)

        image = (
            form.cleaned_data["image"]
            if "image" in form.changed_data
            else None
        )

        updated_image = update_product_image(
            product_image=instance,
            image=image,
            variant=form.cleaned_data["variant"],
            alt_text=form.cleaned_data["alt_text"],
            is_primary=form.cleaned_data["is_primary"],
            display_order=form.cleaned_data["display_order"],
        )

        return updated_image
    
    def clean(self):
        """
        Ensure active products retain at least one image
        after inline additions and deletions.
        """
        super().clean()

        if self.instance.status != Product.Status.ACTIVE:
            return

        remaining_images = 0

        for form in self.forms:
            if not hasattr(form, "cleaned_data"):
                continue

            if form.cleaned_data.get("DELETE", False):
                continue

            if form.cleaned_data.get("image"):
                remaining_images += 1

        if remaining_images == 0:
            raise forms.ValidationError(
                "An active product must have at least one image."
            )

    def delete_existing(self, obj, commit=True):
        """
        Route inline image deletion through the catalogue service.
        """
        if not commit:
            return

        delete_product_image(product_image=obj)


class ProductImageInline(admin.TabularInline):
    """Allow product images to be managed on the product form."""

    model = ProductImage
    formset = ProductImageInlineFormSet

    fields = (
        "image",
        "variant",
        "alt_text",
        "is_primary",
        "display_order",
    )

    extra = 1
    max_num = 5
    validate_max = True
    can_delete = True


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """Admin configuration for catalogue products."""

    inlines = [ProductImageInline]

    list_display = (
        "name",
        "brand",
        "status",
        "is_featured",
        "created_at",
    )

    list_filter = (
        "status",
        "is_featured",
        "categories",
    )

    search_fields = (
        "name",
        "brand",
        "slug",
    )

    prepopulated_fields = {
        "slug": ("name",),
    }

    filter_horizontal = ("categories",)

    ordering = ("-created_at",)

    def save_related(self, request, form, formsets, change):
        """
        Save related objects before activating the product.

        Product images are saved through their inline formset.
        Activation is then checked by the catalogue service.
        """
        super().save_related(request, form, formsets, change)

        if form.instance.status == Product.Status.ACTIVE:
            activate_product(product=form.instance)

    def delete_model(self, request, obj):
        """Delete a product through the catalogue service."""
        delete_product(product=obj)

    def delete_queryset(self, request, queryset):
        """
        Delete selected products atomically through the service.

        If one deletion fails, the entire bulk operation rolls back.
        """
        with transaction.atomic():
            for product in queryset.iterator():
                delete_product(product=product)


@admin.register(ProductOption)
class ProductOptionAdmin(admin.ModelAdmin):
    """Manage reusable product options such as Size and Colour."""

    list_display = (
        "name",
        "slug",
    )

    search_fields = (
        "name",
        "slug",
    )

    prepopulated_fields = {
        "slug": ("name",),
    }

    ordering = ("name",)


@admin.register(ProductOptionValue)
class ProductOptionValueAdmin(admin.ModelAdmin):
    """Manage values belonging to reusable product options."""

    list_display = (
        "value",
        "option",
    )

    list_filter = ("option",)

    search_fields = (
        "value",
        "option__name",
    )

    autocomplete_fields = ("option",)

    ordering = (
        "option__name",
        "value",
    )


class ProductOptionAssignmentForm(forms.ModelForm):
    """Validate option values assigned to a particular product."""

    class Meta:
        model = ProductOptionAssignment
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()

        option = cleaned_data.get("option")
        values = cleaned_data.get("values")

        if option and values:
            # Every selected value must belong to the chosen option.
            invalid_values = values.exclude(option=option)

            if invalid_values.exists():
                raise forms.ValidationError(
                    "All selected values must belong to the selected option."
                )

        return cleaned_data


@admin.register(ProductOptionAssignment)
class ProductOptionAssignmentAdmin(admin.ModelAdmin):
    """Assign reusable options and their permitted values to products."""

    form = ProductOptionAssignmentForm

    list_display = (
        "product",
        "option",
    )

    list_filter = ("option",)

    search_fields = (
        "product__name",
        "option__name",
    )

    autocomplete_fields = (
        "product",
        "option",
    )

    filter_horizontal = ("values",)



class ProductVariantAdminForm(forms.ModelForm):
    """Form for creating and updating product variants."""

    option_values = forms.ModelMultipleChoiceField(
        queryset=ProductOptionValue.objects.select_related("option"),
        widget=FilteredSelectMultiple(
            "Option values",
            is_stacked=False,
        ),
        required=True,
        help_text=(
            "Select exactly one value for every option "
            "assigned to the selected product."
        ),
    )

    class Meta:
        model = ProductVariant
        fields = (
            "product",
            "sku",
            "price_override",
            "stock_quantity",
            "is_active",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Existing variant combinations cannot be changed.
        if self.instance and not self.instance._state.adding:
            self.fields["option_values"].initial = (
                self.instance.option_values.values_list(
                    "option_value_id",
                    flat=True,
                )
            )
            self.fields["option_values"].disabled = True
            self.fields["product"].disabled = True

    def clean(self):
        """Validate the selected combination before saving."""
        cleaned_data = super().clean()

        # Existing variants retain their original combinations.
        if self.instance and not self.instance._state.adding:
            return cleaned_data

        product = cleaned_data.get("product")
        option_values = cleaned_data.get("option_values")

        if product and option_values is not None:
            validate_variant_combination(
                product=product,
                option_values=option_values,
            )

        return cleaned_data



@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    """Manage product variants and their operational details."""

    form = ProductVariantAdminForm

    list_display = (
        "sku",
        "product",
        "display_options",
        "effective_price",
        "stock_quantity",
        "is_active",
    )

    list_filter = (
        "is_active",
        "product",
    )

    search_fields = (
        "sku",
        "product__name",
        "option_values__option_value__value",
    )

    autocomplete_fields = ("product",)

    ordering = (
        "product__name",
        "sku",
    )

    @admin.display(description="Options")
    def display_options(self, obj):
        """Display the selected option values for a variant."""
        values = obj.option_values.select_related(
            "option_value__option"
        )

        return ", ".join(
            f"{item.option_value.option.name}: "
            f"{item.option_value.value}"
            for item in values
        )

    @admin.display(description="Effective price")
    def effective_price(self, obj):
        """Display the actual selling price of the variant."""
        return obj.effective_price

    def save_model(self, request, obj, form, change):
        """
        Create variants through the service layer.

        Existing variants can update their operational fields,
        but their product and option combinations remain unchanged.
        """
        if change:
            super().save_model(request, obj, form, change)
            return

        created_variant = create_product_variant(
            product=obj.product,
            sku=obj.sku,
            option_values=form.cleaned_data["option_values"],
            price_override=obj.price_override,
            stock_quantity=obj.stock_quantity,
            is_active=obj.is_active,
        )

        # Synchronize the admin form instance with the saved object.
        obj.pk = created_variant.pk
        obj._state.adding = False
        obj._state.db = created_variant._state.db
        obj.created_at = created_variant.created_at
        obj.updated_at = created_variant.updated_at



class ProductImageAdminForm(forms.ModelForm):
    """Validate product images before they are saved."""

    class Meta:
        model = ProductImage
        fields = (
            "product",
            "variant",
            "image",
            "alt_text",
            "is_primary",
            "display_order",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Prevent an existing image from being moved to another product.
        if self.instance and self.instance.pk:
            self.fields["product"].disabled = True

    def clean(self):
        """Validate image count and variant ownership."""
        cleaned_data = super().clean()

        product = cleaned_data.get("product")
        variant = cleaned_data.get("variant")

        # A variant must belong to the selected product.
        if (
            product
            and variant
            and variant.product_id != product.pk
        ):
            raise forms.ValidationError(
                "The selected variant must belong "
                "to the selected product."
            )

        return cleaned_data


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    """Admin configuration for standalone product image management."""

    form = ProductImageAdminForm

    list_display = (
        "product",
        "variant",
        "is_primary",
        "display_order",
        "uploaded_at",
    )

    list_filter = (
        "is_primary",
        "uploaded_at",
    )

    search_fields = (
        "product__name",
        "alt_text",
    )

    ordering = (
        "product",
        "display_order",
    )

    def save_model(self, request, obj, form, change):
        """Create or update images through the catalogue service."""
        if not change:
            created_image = create_product_image(
                product=obj.product,
                variant=obj.variant,
                image=obj.image,
                alt_text=obj.alt_text,
                is_primary=obj.is_primary,
                display_order=obj.display_order,
            )

            # Synchronize the admin instance with the saved object.
            obj.pk = created_image.pk
            obj._state.adding = False
            obj._state.db = created_image._state.db

            obj.image = created_image.image
            obj.display_image = created_image.display_image
            obj.thumbnail_image = created_image.thumbnail_image
            obj.uploaded_at = created_image.uploaded_at

            return

        image = (
            form.cleaned_data["image"]
            if "image" in form.changed_data
            else None
        )

        updated_image = update_product_image(
            product_image=obj,
            image=image,
            variant=obj.variant,
            alt_text=obj.alt_text,
            is_primary=obj.is_primary,
            display_order=obj.display_order,
        )

        obj.image = updated_image.image
        obj.display_image = updated_image.display_image
        obj.thumbnail_image = updated_image.thumbnail_image

    def delete_model(self, request, obj):
        """Delete an image through the catalogue service."""
        delete_product_image(product_image=obj)

    def delete_queryset(self, request, queryset):
        """Delete selected images through the catalogue service."""
        for image in queryset.select_related("product").iterator():
            delete_product_image(product_image=image)