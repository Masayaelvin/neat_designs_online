import uuid

from django.db import models


class ProductOption(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    name = models.CharField(
        max_length=100,
        unique=True,
    )

    slug = models.SlugField(
        max_length=120,
        unique=True,
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ProductOptionValue(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    option = models.ForeignKey(
        ProductOption,
        on_delete=models.CASCADE,
        related_name="values",
    )

    value = models.CharField(max_length=100)

    class Meta:
        ordering = ["value"]
        constraints = [
            models.UniqueConstraint(
                fields=["option", "value"],
                name="unique_product_option_value",
            ),
        ]

    def __str__(self):
        return f"{self.option.name}: {self.value}"


class ProductOptionAssignment(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    product = models.ForeignKey(
        "catalogue.Product",
        on_delete=models.CASCADE,
        related_name="option_assignments",
    )

    option = models.ForeignKey(
        ProductOption,
        on_delete=models.PROTECT,
        related_name="product_assignments",
    )

    values = models.ManyToManyField(
        ProductOptionValue,
        related_name="product_assignments",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "option"],
                name="unique_product_option_assignment",
            ),
        ]

    def __str__(self):
        return f"{self.product.name} - {self.option.name}"  