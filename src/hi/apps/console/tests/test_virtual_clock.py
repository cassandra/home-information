import datetime
import time

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.common.virtual_clock_status import VirtualClockStatus
from hi.apps.console.tests.devtools.virtual_clock import VirtualClock


@override_settings( DEBUG = True )
class TestVirtualClock( SimpleTestCase ):

    TARGET = datetime.datetime( 2030, 6, 1, 12, 0, tzinfo = datetime.timezone.utc )
    TOLERANCE = datetime.timedelta( seconds = 5 )

    def setUp( self ):
        super().setUp()
        self.virtual_clock = VirtualClock()
        self.addCleanup( self.virtual_clock.reset )
        return

    def assertNear( self, actual, expected ):
        self.assertLess( abs( actual - expected ), self.TOLERANCE )
        return

    def test_set_moves_wall_clock_but_not_elapsed_clock(self):
        monotonic_before = time.monotonic()
        self.virtual_clock.set( self.TARGET )

        self.assertNear( timezone.now(), self.TARGET )
        self.assertNear( datetimeproxy.now(), self.TARGET )
        self.assertLess( time.monotonic() - monotonic_before, self.TOLERANCE.total_seconds() )
        self.assertTrue( VirtualClockStatus.is_active() )

    def test_set_again_and_step_move_from_the_current_virtual_time(self):
        self.virtual_clock.set( self.TARGET )
        self.virtual_clock.set( self.TARGET + datetime.timedelta( days = 1 ))
        self.virtual_clock.step( datetime.timedelta( hours = 1 ))
        self.assertNear( timezone.now(), self.TARGET + datetime.timedelta( days = 1, hours = 1 ))

    def test_step_from_real_time_starts_virtual_time(self):
        self.virtual_clock.step( datetime.timedelta( days = 1 ))
        self.assertNear( self.virtual_clock.offset, datetime.timedelta( days = 1 ))
        self.assertTrue( VirtualClockStatus.is_active() )

    def test_reset_returns_to_real_time(self):
        self.virtual_clock.set( self.TARGET )
        self.virtual_clock.reset()

        self.assertNear( timezone.now(), self.virtual_clock.real_now )
        self.assertFalse( self.virtual_clock.is_active )
        self.assertFalse( VirtualClockStatus.is_active() )

    def test_refused_and_reported_inactive_without_debug(self):
        with override_settings( DEBUG = False ):
            with self.assertRaises( RuntimeError ):
                self.virtual_clock.set( self.TARGET )
            self.assertFalse( self.virtual_clock.is_active )

        self.virtual_clock.set( self.TARGET )
        with override_settings( DEBUG = False ):
            self.assertFalse( VirtualClockStatus.is_active() )
