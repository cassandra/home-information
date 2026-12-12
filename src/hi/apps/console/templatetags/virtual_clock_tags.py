from django import template

from hi.apps.common.virtual_clock_status import VirtualClockStatus

register = template.Library()


@register.simple_tag
def is_virtual_clock_active() -> bool:
    """
    Usage: {% is_virtual_clock_active as virtual_time %}

    True only while the DEBUG-only devtools virtual clock has moved the
    server's clock (never without DEBUG).
    """
    return VirtualClockStatus.is_active()
