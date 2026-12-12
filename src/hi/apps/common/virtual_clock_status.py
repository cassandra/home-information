from django.conf import settings


class VirtualClockStatus:
    """
    Whether the DEBUG-only virtual clock (console devtools) has moved this
    process's clock away from real time. Production code may read it; only
    the devtools controller sets it, so nothing here depends on the clock
    library. Without DEBUG it always reports inactive.
    """

    _is_active = False

    @classmethod
    def is_active( cls ) -> bool:
        return bool( settings.DEBUG and cls._is_active )

    @classmethod
    def set_active( cls, is_active : bool ):
        cls._is_active = is_active
        return
