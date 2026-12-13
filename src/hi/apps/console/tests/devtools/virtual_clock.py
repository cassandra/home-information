import datetime
import time
from threading import Lock

import time_machine

from django.conf import settings
from django.utils import timezone

from hi.apps.common.singleton import Singleton
from hi.apps.common.virtual_clock_status import VirtualClockStatus

from .external_request_guard import ExternalRequestGuard


class VirtualClock( Singleton ):
    """
    DEBUG-only control of this process's wall clock. Everything that reads
    the wall clock (datetime, time.time, timezone.now, datetimeproxy, ...)
    follows it, while elapsed-time clocks (time.monotonic) are left alone so
    timers and periodic monitors keep running normally. The virtual time
    keeps ticking from wherever it was set. While it is active, requests to
    public internet hosts are blocked (see ExternalRequestGuard).
    """

    def __init_singleton__( self ):
        self._traveller = None
        self._coordinates = None
        self._lock = Lock()
        return

    @property
    def is_active( self ) -> bool:
        return bool( self._traveller is not None )

    @property
    def real_now( self ) -> datetime.datetime:
        # The escape hatch reads the real clock, but only while travelling.
        if time_machine.escape_hatch.is_travelling():
            real_timestamp = time_machine.escape_hatch.time.time()
        else:
            real_timestamp = time.time()
        return datetime.datetime.fromtimestamp( real_timestamp, tz = datetime.timezone.utc )

    @property
    def offset( self ) -> datetime.timedelta:
        return timezone.now() - self.real_now

    def set( self, target_datetime : datetime.datetime ):
        if not settings.DEBUG:
            raise RuntimeError( 'The virtual clock is only available with DEBUG on.' )
        with self._lock:
            if self._coordinates is None:
                self._traveller = time_machine.travel( target_datetime, tick = True )
                self._coordinates = self._traveller.start()
            else:
                self._coordinates.move_to( target_datetime )
            ExternalRequestGuard.install()
            VirtualClockStatus.set_active( True )
        return

    def step( self, delta : datetime.timedelta ):
        self.set( timezone.now() + delta )
        return

    def reset( self ):
        with self._lock:
            if self._traveller is not None:
                self._traveller.stop()
            self._traveller = None
            self._coordinates = None
            ExternalRequestGuard.uninstall()
            VirtualClockStatus.set_active( False )
        return
