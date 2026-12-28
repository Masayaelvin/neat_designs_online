import uuid

from django.contrib.auth.models import AbstractUser
from django.contrib.sessions.models import Session
from django.db import models

from .managers import UserManager


class User(AbstractUser):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    username = None  # type: ignore[assignment]
    email = models.EmailField(unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()  # type: ignore[misc, assignment]

    def __str__(self):
        return self.email


class UserSession(models.Model):
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="active_sessions",
    )

    session = models.OneToOneField(
        Session,
        on_delete=models.CASCADE,
        related_name="user_session",
    )

    device_name = models.CharField(max_length=150, blank=True)
    user_agent = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    last_activity = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_activity"]
        verbose_name = "User session"
        verbose_name_plural = "User sessions"

    def __str__(self):
        return f"{self.user.email} - {self.device_name or 'Unknown device'}"
