
from django.contrib.auth.signals import user_logged_in
from django.contrib.sessions.models import Session
from django.dispatch import receiver

from .models import UserSession


def get_device_name(user_agent):
    """Return a simple, readable browser and operating-system description."""
    agent = (user_agent or "").lower()

    if "edg/" in agent:
        browser = "Microsoft Edge"
    elif "chrome/" in agent:
        browser = "Google Chrome"
    elif "firefox/" in agent:
        browser = "Mozilla Firefox"
    elif "safari/" in agent and "chrome/" not in agent:
        browser = "Safari"
    else:
        browser = "Unknown browser"

    if "windows" in agent:
        operating_system = "Windows"
    elif "android" in agent:
        operating_system = "Android"
    elif "iphone" in agent or "ipad" in agent:
        operating_system = "iOS"
    elif "mac os" in agent or "macintosh" in agent:
        operating_system = "macOS"
    elif "linux" in agent:
        operating_system = "Linux"
    else:
        operating_system = "Unknown device"

    return f"{browser} on {operating_system}"


@receiver(user_logged_in)
def register_user_session(sender, request, user, **kwargs):
    """Create or refresh a device record after a successful login."""

    session_key = request.session.session_key

    if not session_key:
        request.session.save()
        session_key = request.session.session_key

    if not session_key:
        return

    session = Session.objects.filter(
        session_key=session_key
    ).first()

    if session is None:
        return

    user_agent = request.META.get("HTTP_USER_AGENT", "")

    # Use the direct connection address. Do not trust forwarded
    # headers unless the application is behind a trusted proxy.
    ip_address = request.META.get("REMOTE_ADDR")

    UserSession.objects.update_or_create(
        session=session,
        defaults={
            "user": user,
            "device_name": get_device_name(user_agent),
            "user_agent": user_agent,
            "ip_address": ip_address,
        },
    )
