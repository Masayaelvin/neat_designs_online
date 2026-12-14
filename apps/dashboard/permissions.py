"""Access control for the staff dashboard."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def staff_required(view):
    """Require an authenticated staff account.

    Anonymous visitors are sent to the existing allauth sign-in page
    with a ``next`` parameter; signed-in non-staff users get a 403.
    """

    @login_required
    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied("Staff access only.")
        return view(request, *args, **kwargs)

    return _wrapped
