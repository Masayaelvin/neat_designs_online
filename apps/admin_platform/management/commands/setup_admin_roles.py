from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError

from apps.catalogue.models import (
    Category,
    Product,
    ProductImage,
    ProductOption,
    ProductOptionAssignment,
    ProductOptionValue,
    ProductVariant,
)
from apps.customers.models import Address, CustomerProfile
from apps.delivery.models import Courier, CourierDestination
from apps.orders.models import Order, OrderItem, Payment


ROLE_PERMISSIONS = {
    "Admin": {
        Category: ("view", "add", "change"),
        Product: ("view", "add", "change"),
        ProductImage: ("view", "add", "change"),
        ProductOption: ("view", "add", "change"),
        ProductOptionAssignment: ("view", "add", "change"),
        ProductOptionValue: ("view", "add", "change"),
        ProductVariant: ("view", "add", "change"),
        Order: ("view", "change"),
        OrderItem: ("view",),
        Payment: ("view", "change"),
        CustomerProfile: ("view", "change"),
        Address: ("view", "change"),
        Courier: ("view", "add", "change"),
        CourierDestination: ("view", "add", "change"),
    },
    "Manager": {
        Category: ("view", "add", "change"),
        Product: ("view", "add", "change"),
        ProductImage: ("view", "add", "change"),
        ProductOption: ("view", "add", "change"),
        ProductOptionAssignment: ("view", "add", "change"),
        ProductOptionValue: ("view", "add", "change"),
        ProductVariant: ("view", "add", "change"),
        Order: ("view", "change"),
        OrderItem: ("view",),
        Payment: ("view",),
        CustomerProfile: ("view",),
        Address: ("view",),
        Courier: ("view", "change"),
        CourierDestination: ("view", "change"),
    },
    "Order Staff": {
        Order: ("view", "change"),
        OrderItem: ("view",),
        Payment: ("view",),
        CustomerProfile: ("view",),
        Address: ("view",),
        CourierDestination: ("view",),
    },
}


class Command(BaseCommand):
    help = (
        "Create or update the Admin, Manager, and Order Staff groups. "
        "Permissions are additive by default; --replace removes any "
        "permissions not in this command's role matrix."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--replace",
            action="store_true",
            help=(
                "Replace each role group's permissions with the role matrix. "
                "This removes manually added permissions from those groups."
            ),
        )

    def handle(self, *_args, **options):
        if _args:
            raise CommandError(
                "This command does not accept positional arguments."
            )

        replace = options["replace"]

        for role_name, model_permissions in ROLE_PERMISSIONS.items():
            group, created = Group.objects.get_or_create(name=role_name)
            permissions = []

            for model, actions in model_permissions.items():
                opts = model._meta
                for action in actions:
                    codename = f"{action}_{opts.model_name}"
                    try:
                        permission = Permission.objects.get(
                            content_type__app_label=opts.app_label,
                            codename=codename,
                        )
                    except Permission.DoesNotExist as error:
                        raise CommandError(
                            f"Missing permission {opts.app_label}.{codename}. "
                            "Run migrations before configuring admin roles."
                        ) from error
                    permissions.append(permission)

            if replace:
                group.permissions.set(permissions)
            else:
                group.permissions.add(*permissions)

            action = "Created" if created else "Updated"
            self.stdout.write(
                f"{action} {role_name}: assigned "
                f"{len(permissions)} managed permissions."
            )
