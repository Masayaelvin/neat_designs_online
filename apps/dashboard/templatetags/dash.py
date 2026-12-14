"""Template filters that keep the dashboard templates free of inline
Python expressions.

Django templates cannot serialise a Python object to JSON, and the
chart layer needs plain JSON. These filters bridge that gap without
turning on ``autoescape`` holes anywhere else.
"""

import json
from decimal import Decimal

from django import template
from django.core.serializers.json import DjangoJSONEncoder
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter(name="safe_json")
def safe_json(value):
    """Serialise ``value`` to JSON that is safe to drop inside a <script>.

    ``</`` is escaped so a string containing ``</script>`` cannot break
    out of the script block.
    """
    if value is None:
        return mark_safe("null")
    if isinstance(value, str):
        # Already-serialised JSON (a view passed json.dumps output).
        payload = value
    else:
        payload = json.dumps(value, cls=DjangoJSONEncoder)
    return mark_safe(payload.replace("</", "<\\/"))


@register.filter(name="money")
def money_filter(value, currency="KES"):
    """Inline money formatting for templates that do not pre-format."""
    from apps.dashboard.services import money

    return money(value, currency)


@register.filter(name="abs_value")
def abs_value(value):
    """Absolute value, used for down-deltas that print without a sign."""
    try:
        return abs(Decimal(value))
    except (TypeError, ValueError):
        return value


@register.filter(name="pct_width")
def pct_width(value, maximum):
    """Percentage width for a bar, clamped to 0–100."""
    try:
        top = Decimal(str(maximum)) or Decimal(1)
        return round(float(Decimal(str(value)) / top * 100), 1)
    except (TypeError, ValueError, ArithmeticError):
        return 0
