import datetime
from dataclasses import dataclass
from typing import List, Optional

import pytz

from hi.apps.config.settings_manager import SettingsManager

from .enums import SecurityState
from .settings import SecuritySetting


@dataclass( frozen = True )
class ScheduledSecurityState:
    security_state  : SecurityState
    start_time      : datetime.time


@dataclass( frozen = True )
class SecurityStateStart:
    security_state  : SecurityState
    start_datetime  : datetime.datetime


class SecuritySchedule:
    """
    The time-of-day schedule for the security states that automation
    switches between.  Each state starts at its configured time of day and
    lasts until the next state's start time, wrapping around midnight.  No
    particular ordering of the start times is assumed (e.g., someone
    working a night shift may have an inverted sense of the lower security
    hours).

    When start times are equal, the state later in the schedule wins, so
    the earlier state is in effect for no time at all.
    """

    SCHEDULE_ORDER = [
        ( SecuritySetting.SECURITY_DAY_START, SecurityState.DAY ),
        ( SecuritySetting.SECURITY_EVENING_START, SecurityState.EVENING ),
        ( SecuritySetting.SECURITY_NIGHT_START, SecurityState.NIGHT ),
    ]

    def __init__( self,
                  scheduled_state_list  : List[ ScheduledSecurityState ],
                  tz_name               : str ):
        self._scheduled_state_list = scheduled_state_list
        self._timezone = pytz.timezone( tz_name )
        return

    @classmethod
    def from_settings( cls,
                       settings_manager  : SettingsManager,
                       tz_name           : str ) -> 'SecuritySchedule':
        """
        A missing start time is a legitimate configuration (unconfigured,
        blanked by the user, fresh install before initial population), so
        that state is just left out of the schedule.
        """
        scheduled_state_list = list()
        for security_setting, security_state in cls.SCHEDULE_ORDER:
            time_of_day_str = settings_manager.get_setting_value( security_setting )
            if not time_of_day_str:
                continue
            start_time = datetime.datetime.strptime( time_of_day_str, '%H:%M' ).time()
            scheduled_state_list.append( ScheduledSecurityState(
                security_state = security_state,
                start_time = start_time,
            ))
            continue
        return cls(
            scheduled_state_list = scheduled_state_list,
            tz_name = tz_name,
        )

    def active_state_at( self, at_datetime : datetime.datetime ) -> Optional[ SecurityState ]:
        """ The state whose start time most recently passed, if any are scheduled. """
        active_security_state = None
        latest_start_datetime = None
        for scheduled_state in self._scheduled_state_list:
            start_datetime = self._latest_start_datetime(
                start_time = scheduled_state.start_time,
                at_datetime = at_datetime,
            )
            # Using ">=" lets the later state in the schedule win ties.
            if ( latest_start_datetime is None ) or ( start_datetime >= latest_start_datetime ):
                active_security_state = scheduled_state.security_state
                latest_start_datetime = start_datetime
            continue
        return active_security_state

    def has_start_between( self,
                           start_datetime  : datetime.datetime,
                           end_datetime    : datetime.datetime ) -> bool:
        """ Whether any state starts in the interval (start_datetime, end_datetime]. """
        for scheduled_state in self._scheduled_state_list:
            latest_start_datetime = self._latest_start_datetime(
                start_time = scheduled_state.start_time,
                at_datetime = end_datetime,
            )
            if latest_start_datetime > start_datetime:
                return True
            continue
        return False

    def next_starts_after( self, at_datetime : datetime.datetime ) -> List[ SecurityStateStart ]:
        """ Each scheduled state's next start strictly after at_datetime, soonest first. """
        state_start_list = [
            SecurityStateStart(
                security_state = scheduled_state.security_state,
                start_datetime = self._next_start_datetime(
                    start_time = scheduled_state.start_time,
                    after_datetime = at_datetime,
                ),
            )
            for scheduled_state in self._scheduled_state_list
        ]
        state_start_list.sort( key = lambda state_start: state_start.start_datetime )
        return state_start_list

    def _next_start_datetime( self,
                              start_time      : datetime.time,
                              after_datetime  : datetime.datetime ) -> datetime.datetime:
        """ The next occurrence of the time of day strictly after after_datetime. """
        local_date = after_datetime.astimezone( self._timezone ).date()
        start_datetime = self._timezone.localize( datetime.datetime.combine( local_date, start_time ))
        if start_datetime <= after_datetime:
            next_date = local_date + datetime.timedelta( days = 1 )
            start_datetime = self._timezone.localize( datetime.datetime.combine( next_date, start_time ))
        return start_datetime

    def _latest_start_datetime( self,
                                start_time   : datetime.time,
                                at_datetime  : datetime.datetime ) -> datetime.datetime:
        """ The most recent occurrence of the time of day at or before at_datetime. """
        local_date = at_datetime.astimezone( self._timezone ).date()
        start_datetime = self._timezone.localize( datetime.datetime.combine( local_date, start_time ))
        if start_datetime > at_datetime:
            previous_date = local_date - datetime.timedelta( days = 1 )
            start_datetime = self._timezone.localize( datetime.datetime.combine( previous_date, start_time ))
        return start_datetime
