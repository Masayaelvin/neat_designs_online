from django.db import models


class OrderStatus(models.TextChoices):
    AWAITING_DELIVERY_QUOTE = (
        "awaiting_delivery_quote",
        "Awaiting delivery quote",
    )
    PENDING_PAYMENT = "pending_payment", "Pending payment"
    PAID = "paid", "Paid"
    PROCESSING = "processing", "Processing"
    DISPATCHED = "dispatched", "Dispatched"
    DELIVERED = "delivered", "Delivered"
    CANCELLED = "cancelled", "Cancelled"