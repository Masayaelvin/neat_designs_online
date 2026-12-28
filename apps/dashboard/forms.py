"""Forms used by the staff dashboard.

Product forms validate inputs before delegating persistence to catalogue
services. Delivery forms validate courier and destination records.
"""

from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.text import slugify

from apps.catalogue.models import (
    Product,
    ProductOption,
    ProductOptionValue,
    ProductVariant,
)
from apps.delivery.models import Courier, CourierDestination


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


class CourierForm(forms.ModelForm):
    """Create a courier service and derive its unique slug from its name."""

    class Meta:
        model = Courier
        fields = ("name", "description", "is_active")
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "input",
                    "placeholder": "e.g. ParcelGrid",
                    "autocomplete": "off",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "input input--area",
                    "rows": 3,
                    "placeholder": "Optional notes about this delivery service.",
                }
            ),
        }

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        slug = slugify(name)

        if not slug:
            raise forms.ValidationError(
                "Use a name that can be converted into a service identifier."
            )
        if Courier.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError("A service with this name already exists.")
        if Courier.objects.filter(slug=slug).exists():
            raise forms.ValidationError(
                "A service with this name or identifier already exists."
            )

        return name


class CourierDestinationForm(forms.ModelForm):
    """Add a courier collection point and its customer-facing fee components."""

    class Meta:
        model = CourierDestination
        fields = (
            "courier",
            "county",
            "town",
            "destination_name",
            "destination_address",
            "courier_fee",
            "handling_fee",
            "estimated_delivery_days",
            "display_order",
            "is_active",
        )
        widgets = {
            "courier": forms.Select(attrs={"class": "select"}),
            "county": forms.TextInput(
                attrs={"class": "input", "placeholder": "e.g. Nairobi"}
            ),
            "town": forms.TextInput(
                attrs={"class": "input", "placeholder": "e.g. Westlands"}
            ),
            "destination_name": forms.TextInput(
                attrs={
                    "class": "input",
                    "placeholder": "e.g. ParcelGrid Westlands office",
                }
            ),
            "destination_address": forms.TextInput(
                attrs={
                    "class": "input",
                    "placeholder": "Street address or collection directions",
                }
            ),
            "courier_fee": forms.NumberInput(
                attrs={"class": "input", "min": "0", "step": "0.01"}
            ),
            "handling_fee": forms.NumberInput(
                attrs={"class": "input", "min": "0", "step": "0.01"}
            ),
            "estimated_delivery_days": forms.NumberInput(
                attrs={"class": "input", "min": "0"}
            ),
            "display_order": forms.NumberInput(attrs={"class": "input", "min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["courier"].queryset = Courier.objects.order_by("name")
        self.fields["courier"].empty_label = "Choose a delivery service"
        self.fields["courier_fee"].min_value = 0
        self.fields["handling_fee"].min_value = 0
        self.fields["estimated_delivery_days"].required = False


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
        widget=forms.TextInput(attrs={"class": "input", "placeholder": "e.g. Size"}),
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
                value.lower() for value in option.values.values_list("value", flat=True)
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


class StaffAccountForm(forms.ModelForm):
    """Create a scoped staff account."""

    first_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "given-name"}),
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "family-name"}),
    )
    password1 = forms.CharField(
        label="Temporary password",
        widget=forms.PasswordInput(
            attrs={"class": "input", "autocomplete": "new-password"}
        ),
    )
    password2 = forms.CharField(
        label="Confirm temporary password",
        widget=forms.PasswordInput(
            attrs={"class": "input", "autocomplete": "new-password"}
        ),
    )
    manage_orders = forms.BooleanField(required=False, initial=True)
    manage_products = forms.BooleanField(required=False)
    view_customers = forms.BooleanField(required=False)
    view_analytics = forms.BooleanField(required=False)

    class Meta:
        model = get_user_model()
        fields = ("email", "first_name", "last_name")
        widgets = {
            "email": forms.EmailInput(
                attrs={"class": "input", "autocomplete": "email"}
            ),
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("The two password fields do not match.")
        if password1:
            try:
                validate_password(password1)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        user.is_staff = True
        user.is_active = True
        user.is_superuser = False
        if commit:
            user.save()

            from django.contrib.auth.models import Permission

            permissions = []
            permission_names = []
            if self.cleaned_data["manage_orders"]:
                permission_names.extend(
                    [
                        ("orders", "view_order"),
                        ("orders", "change_order"),
                    ]
                )
            if self.cleaned_data["manage_products"]:
                permission_names.extend(
                    [
                        ("catalogue", "view_product"),
                        ("catalogue", "add_product"),
                        ("catalogue", "change_product"),
                        ("catalogue", "delete_product"),
                    ]
                )
            if self.cleaned_data["view_customers"]:
                permission_names.extend(
                    [
                        ("accounts", "view_user"),
                        ("customers", "view_customerprofile"),
                    ]
                )
            if self.cleaned_data["view_analytics"]:
                permission_names.append(("orders", "view_order"))

            for app_label, codename in set(permission_names):
                permission = Permission.objects.filter(
                    content_type__app_label=app_label,
                    codename=codename,
                ).first()
                if permission:
                    permissions.append(permission)
            user.user_permissions.set(permissions)
        return user
