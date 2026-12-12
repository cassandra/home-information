import datetime
from typing import List

from hi.apps.config.settings_manager import SettingsManager
from hi.apps.console.console_helper import ConsoleSettingsHelper
from hi.apps.console.tests.devtools.waypoints import TimeWaypoint
from hi.apps.security.security_schedule import SecuritySchedule


def get_time_waypoints( now : datetime.datetime ) -> List[ TimeWaypoint ]:
    security_schedule = SecuritySchedule.from_settings(
        settings_manager = SettingsManager(),
        tz_name = ConsoleSettingsHelper().get_tz_name(),
    )
    return [
        TimeWaypoint(
            label = f'Security: {state_start.security_state.label} starts',
            waypoint_datetime = state_start.start_datetime,
        )
        for state_start in security_schedule.next_starts_after( now )
    ]
