"""Template filters for the MGC pages."""
from django import template

register = template.Library()


@register.filter
def sig(value, digits=3):
    """A number to ``digits`` significant figures (``{{ x|sig }}``, ``{{ x|sig:4 }}``)."""
    if value is None or value == "":
        return ""
    try:
        return f"{float(value):.{int(digits)}g}"
    except (TypeError, ValueError):
        return value
