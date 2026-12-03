
from django.db import models


class DeliveryMethod(models.TextChoices):
    PARCELGRID = "parcelgrid", "ParcelGrid delivery"
    SHOP_COLLECTION = "shop_collection", "Neat Designs shop collection"
    MANUAL_QUOTE = "manual_quote", "Delivery quotation"
