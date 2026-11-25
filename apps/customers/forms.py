from django import forms
from phonenumber_field.formfields import PhoneNumberField

from .models import Address
from django.contrib.auth import get_user_model

User = get_user_model()

User = get_user_model()


class PersonalDetailsForm(forms.ModelForm):
    phone_number = PhoneNumberField(
        region="KE",
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "0712345678",
                "autocomplete": "tel",
            }
        ),
    )

    date_of_birth = forms.DateField(
        required=False,
        widget=forms.DateInput(
            attrs={
                "class": "form-input",
                "type": "date",
            }
        ),
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name"]

        widgets = {
            "first_name": forms.TextInput(
                attrs={
                    "class": "form-input",
                    "placeholder": "First name",
                    "autocomplete": "given-name",
                }
            ),
            "last_name": forms.TextInput(
                attrs={
                    "class": "form-input",
                    "placeholder": "Last name",
                    "autocomplete": "family-name",
                }
            ),
        }

    # save the phone number and date of birth to the related CustomerProfile model
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        profile = self.instance.customer_profile
        self.fields["phone_number"].initial = profile.phone_number
        self.fields["date_of_birth"].initial = profile.date_of_birth

    
    def save(self, commit=True):
        user = super().save(commit=commit)

        if commit:
            profile = user.customer_profile
            profile.phone_number = self.cleaned_data["phone_number"]
            profile.date_of_birth = self.cleaned_data["date_of_birth"]
            profile.save(
                update_fields=["phone_number", "date_of_birth", "updated_at"]
            )

        return user


class AddressForm(forms.ModelForm):
    recipient_phone = PhoneNumberField(
        region="KE",
        widget=forms.TextInput(
            attrs={
                "placeholder": "0712345678",
                "class": "form-input",
                "autocomplete": "tel",
            }
        ),
    )

    class Meta:
        model = Address
        fields = [
            "label",
            "recipient_name",
            "recipient_phone",
            "county",
            "town",
            "estate",
        ]

        widgets = {
            "label": forms.Select(attrs={"class": "form-input"}),
            "recipient_name": forms.TextInput(
                attrs={
                    "class": "form-input",
                    "placeholder": "Your name or the recipient's name",
                }
            ),
            "county": forms.TextInput(
                attrs={
                    "class": "form-input",
                    "placeholder": "e.g. Kiambu, Nairobi, Mombasa",
                }
            ),
            "town": forms.TextInput(
                attrs={
                    "class": "form-input",
                    "placeholder": "e.g. Ruiru, umoja, tudor",
                }
            ),
            "estate": forms.TextInput(
                attrs={
                    "class": "form-input",
                    "placeholder": "e.g. Gwa Kairo, umoja 1, tudor estate",
                }
            ),
        }


