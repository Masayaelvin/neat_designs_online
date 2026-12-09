from django.db import transaction

from ..models import Address


@transaction.atomic
def create_address(customer, **address_data):
    addresses = Address.objects.select_for_update().filter(
        customer=customer
    )

    has_addresses = addresses.exists()

    if not has_addresses:
        address_data["is_default"] = True

    elif address_data.get("is_default", False):
        addresses.update(is_default=False)

    return Address.objects.create(
        customer=customer,
        **address_data,
    )


@transaction.atomic
def set_default_address(customer, address):
    addresses = Address.objects.select_for_update().filter(
        customer=customer
    )

    if not addresses.filter(pk=address.pk).exists():
        raise ValueError("This address does not belong to this customer.")

    addresses.update(is_default=False)

    address.is_default = True
    address.save(update_fields=["is_default", "updated_at"])

    return address


@transaction.atomic
def delete_address(customer, address):
    addresses = Address.objects.select_for_update().filter(
        customer=customer
    )

    if not addresses.filter(pk=address.pk).exists():
        raise ValueError("This address does not belong to this customer.")

    was_default = address.is_default
    address.delete()

    if was_default:
        next_address = addresses.order_by("created_at", "pk").first()

        if next_address:
            next_address.is_default = True
            next_address.save(update_fields=["is_default", "updated_at"])