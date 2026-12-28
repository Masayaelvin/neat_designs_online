"""Access control for the staff dashboard."""

from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse


def staff_required(view):
    """Require an authenticated staff account.

    Anonymous visitors are sent to the existing allauth sign-in page
    with a ``next`` parameter; signed-in non-staff users get a 403.
    """

    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            login_url = reverse("dashboard:login")
            return redirect(f"{login_url}?next={request.get_full_path()}")
        if not request.user.is_active or not request.user.is_staff:
            raise PermissionDenied("Staff access only.")
        return view(request, *args, **kwargs)

    return _wrapped


def dashboard_permission_required(*permissions):
    """Require one or more Django model permissions, or superuser access."""

    def decorator(view):
        @staff_required
        @wraps(view)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_superuser and not request.user.has_perms(
                permissions
            ):
                raise PermissionDenied("You do not have permission for this action.")
            return view(request, *args, **kwargs)

        return _wrapped

    return decorator


def superuser_required(view):
    """Allow staff management and privileged configuration only to the main admin."""

    @staff_required
    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied(
                "Only the main administrator can perform this action."
            )
        return view(request, *args, **kwargs)

    return _wrapped
