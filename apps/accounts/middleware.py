
from django.contrib import auth
from django.contrib.sessions.models import Session
from django.utils import timezone
from django.conf import settings
from .models import UserSession
from .signals import get_device_name


class SessionActivityMiddleware:
    """
    Track authenticated sessions and reject sessions that
    have been revoked or expired.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            session_key = request.session.session_key
            now = timezone.now()

            session = Session.objects.filter(
                session_key=session_key,
                expire_date__gt=now,
            ).first() if session_key else None

            if session is None:
                # The underlying Django session has expired or
                # has been revoked.
                auth.logout(request)

            else:
                user_session, created = UserSession.objects.get_or_create(
                    session=session,
                    defaults={
                        "user": request.user,
                        "device_name": get_device_name(
                            request.META.get("HTTP_USER_AGENT", "")
                        ),
                        "user_agent": request.META.get(
                            "HTTP_USER_AGENT", ""
                        ),
                        "ip_address": request.META.get("REMOTE_ADDR"),
                    },
                )

                if user_session.user_id != request.user.pk:
                    auth.logout(request)
                else:
                    request.session.set_expiry(settings.SESSION_COOKIE_AGE)

                    UserSession.objects.filter(
                        pk=user_session.pk
                    ).update(last_activity=now)

        response = self.get_response(request)
        return response
