
import logging

from django.contrib import messages
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from apps.cart.services import (
    SESSION_CART_KEY,
    merge_guest_cart,
)

logger = logging.getLogger(__name__)


@receiver(user_logged_in)
def merge_cart_after_login(sender, request, user, **kwargs):
    """Merge the guest cart after a successful login."""
    if request is None or SESSION_CART_KEY not in request.session:
        return

    try:
        merge_messages = merge_guest_cart(
            user=user,
            session=request.session,
        )
    except Exception:
        logger.exception(
            "Failed to merge guest cart for user %s.",
            user.pk,
        )

        messages.warning(
            request,
            "We couldn't merge your guest cart. "
            "Please review your shopping bag.",
        )
        return

    for message in merge_messages:
        messages.warning(request, message)

    if merge_messages:
        messages.info(
            request,
            "Your shopping bag was updated to reflect current availability.",
        )
    else:
        messages.success(
            request,
            "Your shopping bag has been saved to your account.",
        )
