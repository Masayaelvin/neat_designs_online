from allauth.account import signals as allauth_signals
from django.db import transaction
from django.dispatch import receiver

from apps.notifications.services.account_email_service import (
    send_welcome_email,
)
from apps.notifications.services.notification_service import (
    send_account_notification,
)


@receiver(allauth_signals.user_signed_up)
def send_welcome_after_signup(sender, request, user, **kwargs):
    transaction.on_commit(
        lambda: send_account_notification(
            send_welcome_email,
            user,
            "welcome",
        )
    )
