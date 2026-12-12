import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytz

from hi.apps.security.enums import SecurityState
from hi.apps.security.security_schedule import SecuritySchedule
from hi.apps.security.settings import SecuritySetting
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestSecuritySchedule(BaseTestCase):

    TZ_NAME = 'America/Chicago'

    def _schedule( self,
                   day_start      : str,
                   night_start    : str,
                   evening_start  : str  = None ) -> SecuritySchedule:
        settings_manager = Mock()
        settings_manager.get_setting_value.side_effect = {
            SecuritySetting.SECURITY_DAY_START: day_start,
            SecuritySetting.SECURITY_EVENING_START: evening_start,
            SecuritySetting.SECURITY_NIGHT_START: night_start,
        }.get
        return SecuritySchedule.from_settings(
            settings_manager = settings_manager,
            tz_name = self.TZ_NAME,
        )

    def _local( self, *args ) -> datetime:
        return pytz.timezone( self.TZ_NAME ).localize( datetime( *args ))

    def test_active_state_ordinary_order(self):
        schedule = self._schedule( day_start = '08:00', night_start = '23:00' )
        expected_list = [
            ( self._local( 2026, 3, 10, 2, 0 ), SecurityState.NIGHT ),
            ( self._local( 2026, 3, 10, 8, 0 ), SecurityState.DAY ),
            ( self._local( 2026, 3, 10, 12, 0 ), SecurityState.DAY ),
            ( self._local( 2026, 3, 10, 23, 0 ), SecurityState.NIGHT ),
            ( self._local( 2026, 3, 10, 23, 30 ), SecurityState.NIGHT ),
        ]
        for at_datetime, expected_state in expected_list:
            with self.subTest( at_datetime = at_datetime ):
                self.assertEqual( schedule.active_state_at( at_datetime ), expected_state )
            continue
        return

    def test_active_state_with_evening(self):
        schedule = self._schedule( day_start = '08:00', evening_start = '20:00', night_start = '23:30' )
        expected_list = [
            ( self._local( 2026, 3, 10, 2, 0 ), SecurityState.NIGHT ),
            ( self._local( 2026, 3, 10, 12, 0 ), SecurityState.DAY ),
            ( self._local( 2026, 3, 10, 21, 0 ), SecurityState.EVENING ),
            ( self._local( 2026, 3, 10, 23, 45 ), SecurityState.NIGHT ),
        ]
        for at_datetime, expected_state in expected_list:
            with self.subTest( at_datetime = at_datetime ):
                self.assertEqual( schedule.active_state_at( at_datetime ), expected_state )
            continue
        return

    def test_evening_equal_to_night_start_is_never_active(self):
        # How the migration leaves existing installs: unchanged Day/Night behavior.
        schedule = self._schedule( day_start = '08:00', evening_start = '23:00', night_start = '23:00' )
        expected_list = [
            ( self._local( 2026, 3, 10, 2, 0 ), SecurityState.NIGHT ),
            ( self._local( 2026, 3, 10, 22, 59 ), SecurityState.DAY ),
            ( self._local( 2026, 3, 10, 23, 0 ), SecurityState.NIGHT ),
        ]
        for at_datetime, expected_state in expected_list:
            with self.subTest( at_datetime = at_datetime ):
                self.assertEqual( schedule.active_state_at( at_datetime ), expected_state )
            continue
        return

    def test_active_state_inverted_order(self):
        # Night shift: the low security hours are during the night.
        schedule = self._schedule( day_start = '22:00', night_start = '09:00' )
        expected_list = [
            ( self._local( 2026, 3, 10, 2, 0 ), SecurityState.DAY ),
            ( self._local( 2026, 3, 10, 12, 0 ), SecurityState.NIGHT ),
            ( self._local( 2026, 3, 10, 23, 0 ), SecurityState.DAY ),
        ]
        for at_datetime, expected_state in expected_list:
            with self.subTest( at_datetime = at_datetime ):
                self.assertEqual( schedule.active_state_at( at_datetime ), expected_state )
            continue
        return

    def test_active_state_equal_start_times_later_state_wins(self):
        schedule = self._schedule( day_start = '23:00', night_start = '23:00' )
        for hour in [ 0, 12, 23 ]:
            with self.subTest( hour = hour ):
                self.assertEqual( schedule.active_state_at( self._local( 2026, 3, 10, hour, 0 )),
                                  SecurityState.NIGHT )
            continue
        return

    def test_active_state_uses_configured_timezone(self):
        schedule = self._schedule( day_start = '08:00', night_start = '23:00' )
        # 14:00 UTC is 09:00 in Chicago (CDT); 04:00 UTC is 23:00 the previous day.
        self.assertEqual( schedule.active_state_at( datetime( 2026, 6, 10, 14, 0, tzinfo = timezone.utc )),
                          SecurityState.DAY )
        self.assertEqual( schedule.active_state_at( datetime( 2026, 6, 10, 4, 0, tzinfo = timezone.utc )),
                          SecurityState.NIGHT )
        return

    def test_missing_start_time_is_left_out(self):
        schedule = self._schedule( day_start = '08:00', night_start = None )
        self.assertEqual( schedule.active_state_at( self._local( 2026, 3, 10, 2, 0 )), SecurityState.DAY )

        empty_schedule = self._schedule( day_start = None, night_start = '' )
        self.assertIsNone( empty_schedule.active_state_at( self._local( 2026, 3, 10, 2, 0 )))
        self.assertFalse( empty_schedule.has_start_between(
            self._local( 2026, 3, 10, 0, 0 ), self._local( 2026, 3, 11, 0, 0 ),
        ))
        return

    def test_has_start_between_interval_bounds(self):
        # The interval is (start, end]: a start time exactly at the
        # previous check was already handled by that check.
        schedule = self._schedule( day_start = '08:00', night_start = '23:00' )
        day_start = self._local( 2026, 3, 10, 8, 0 )
        self.assertTrue( schedule.has_start_between( day_start - timedelta( seconds = 5 ), day_start ))
        self.assertFalse( schedule.has_start_between( day_start, day_start + timedelta( seconds = 5 )))
        self.assertFalse( schedule.has_start_between(
            self._local( 2026, 3, 10, 12, 0 ), self._local( 2026, 3, 10, 12, 0, 5 ),
        ))
        return

    def test_has_start_between_across_midnight(self):
        schedule = self._schedule( day_start = '08:00', night_start = '00:00' )
        self.assertTrue( schedule.has_start_between(
            self._local( 2026, 3, 10, 23, 59, 58 ), self._local( 2026, 3, 11, 0, 0, 3 ),
        ))
        return

    def test_several_start_times_in_one_interval_resolve_to_latest(self):
        schedule = self._schedule( day_start = '08:00', night_start = '08:15' )
        start_datetime = self._local( 2026, 3, 10, 7, 0 )
        end_datetime = self._local( 2026, 3, 10, 9, 0 )
        self.assertTrue( schedule.has_start_between( start_datetime, end_datetime ))
        self.assertEqual( schedule.active_state_at( end_datetime ), SecurityState.NIGHT )
        return

    def test_next_starts_after_in_schedule_order_wrapping_to_next_day(self):
        schedule = self._schedule( day_start = '08:00', evening_start = '18:00', night_start = '23:00' )
        next_starts = schedule.next_starts_after( self._local( 2026, 3, 10, 18, 0 ))
        self.assertEqual(
            [ ( x.security_state, x.start_datetime ) for x in next_starts ],
            [
                ( SecurityState.DAY, self._local( 2026, 3, 11, 8, 0 )),
                # A start exactly at the given time is not "after" it.
                ( SecurityState.EVENING, self._local( 2026, 3, 11, 18, 0 )),
                ( SecurityState.NIGHT, self._local( 2026, 3, 10, 23, 0 )),
            ],
        )

    def test_next_starts_after_with_nothing_scheduled(self):
        schedule = self._schedule( day_start = None, night_start = None )
        self.assertEqual( schedule.next_starts_after( self._local( 2026, 3, 10, 12, 0 )), [] )
