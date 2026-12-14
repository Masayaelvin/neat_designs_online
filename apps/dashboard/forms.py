"""Forms used by the staff product creation flow.

These forms only validate and normalise input. All persistence is
delegated to the existing catalogue services so the business rules
(image limits, category rules, variant combinations) stay in one place.
"""

from decimal import Decimal

from django import forms
from django.utils.text import slugify

from apps.catalogue.models import (
    Product,
    ProductOption,
    ProductOptionValue,
    ProductVariant,
)


class ProductDetailsForm(forms.ModelForm):
    """Step 1 — the product record itself."""

    class Meta:
        model = Product
        fields = (
            "name",
            "brand",
            "description",
            "base_price",
            "status",
            "is_featured",
        )
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "input",
                    "placeholder": "e.g. Signature Varsity \u2014 Noir",
                    "autocomplete": "off",
                }
            ),
            "brand": forms.TextInput(
                attrs={
                    "class": "input",
                    "placeholder": "e.g. Neat Designs",
                    "autocomplete": "off",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "input input--area",
                    "rows": 5,
                    "placeholder": "Fabric, fit, care and the story behind the piece.",
                }
            ),
            "base_price": forms.NumberInput(
                attrs={
                    "class": "input",
                    "placeholder": "0.00",
                    "step": "0.01",
                    "min": "0",
                }
            ),
            "status": forms.Select(attrs={"class": "select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["base_price"].required = True
        self.fields["description"].required = False
        self.fields["brand"].required = False
        self.fields["base_price"].initial = Decimal("0.00")

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Give the product a name.")

        qs = Product.objects.filter(slug=slugify(name))
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError(
                "Another product already uses this name. "
                "Add a distinguishing word (colour, collection, season)."
            )
        return name

    def clean_base_price(self):
        price = self.cleaned_data["base_price"]
        if price is None:
            raise forms.ValidationError("Enter the base price.")
        if price < 0:
            raise forms.ValidationError("The base price cannot be negative.")
        return price


class OptionValueChoiceForm(forms.Form):
    """Step 4 — which permitted values of an option this product offers."""

    values = forms.ModelMultipleChoiceField(
        queryset=ProductOptionValue.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, option=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.option = option
        if option is not None:
            self.fields["values"].queryset = option.values.order_by("value")

    def clean_values(self):
        return self.cleaned_data["values"]


class NewOptionForm(forms.Form):
    """Create a reusable option (and its values) from the wizard."""

    name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(
            attrs={"class": "input", "placeholder": "e.g. Size"}
        ),
    )

    values = forms.CharField(
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "placeholder": "Comma separated, e.g. S, M, L, XL",
            }
        ),
    )

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Name the option.")
        if ProductOption.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError(
                f"An option called \u201c{name}\u201d already exists \u2014 "
                "pick it from the list instead."
            )
        return name

    def clean_values(self):
        raw = self.cleaned_data["values"]
        values = []
        for chunk in raw.split(","):
            value = chunk.strip()
            if value and value not in values:
                values.append(value)
        if not values:
            raise forms.ValidationError("Add at least one value.")
        return values


class NewOptionValueForm(forms.Form):
    """Add one or more values to an existing option from the wizard."""

    option = forms.ModelChoiceField(
        queryset=ProductOption.objects.order_by("name"),
        empty_label="Choose an option\u2026",
        widget=forms.Select(attrs={"class": "select"}),
    )

    values = forms.CharField(
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "placeholder": "Comma separated, e.g. Red, Navy, Olive",
            }
        ),
    )

    def clean_values(self):
        """Split the input and drop values the option already has."""
        raw = self.cleaned_data["values"]
        option = self.cleaned_data.get("option")

        existing = set()
        if option is not None:
            existing = {
                value.lower()
                for value in option.values.values_list("value", flat=True)
            }

        values = []
        for chunk in raw.split(","):
            value = chunk.strip()
            if value and value.lower() not in existing and value not in values:
                values.append(value)
        if not values:
            raise forms.ValidationError(
                "Add at least one new value \u2014 these are already on the option."
            )
        return values


class VariantRowForm(forms.Form):
    """A single generated variant row inside the options step."""

    key = forms.CharField(widget=forms.HiddenInput)
    sku = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"class": "input input--sm", "data-sku": ""}),
    )
    stock_quantity = forms.IntegerField(
        min_value=0,
        widget=forms.NumberInput(
            attrs={"class": "input input--sm", "min": "0", "data-stock": ""}
        ),
    )
    price_override = forms.DecimalField(
        required=False,
        min_value=Decimal("0.00"),
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "class": "input input--sm",
                "step": "0.01",
                "min": "0",
                "placeholder": "Base",
                "data-price": "",
            }
        ),
    )
    is_active = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, value_ids=None, **kwargs):
        self.value_ids = value_ids or []
        super().__init__(*args, **kwargs)

    def clean_sku(self):
        sku = (self.cleaned_data["sku"] or "").strip()
        if not sku:
            raise forms.ValidationError("Every variant needs a SKU.")
        if ProductVariant.objects.filter(sku__iexact=sku).exists():
            raise forms.ValidationError(f"SKU \u201c{sku}\u201d is already taken.")
        return sku
