"""
The alarm the security subsystem raises to remind that security is still
disabled.

Disabled never ends on its own (unlike Snooze), so the SecurityMonitor
raises this at each security schedule start time that passes while the
user has security disabled: the moments when the schedule would otherwise
have changed the state. The alert system owns display and lifecycle; the
security subsystem only defines the alarm and clears it by signature,
both to re-raise it at the next start time (an acknowledged alert would
otherwise absorb it) and once security is no longer disabled.
"""
from datetime import datetime

from hi.apps.alert.alarm import Alarm, AlarmSignature
from hi.apps.alert.enums import AlarmLevel, AlarmSource

from .enums import SecurityLevel


class SecurityDisabledReminder:

    ALARM_SOURCE = AlarmSource.SECURITY
    ALARM_TYPE = 'security.disabled_reminder'
    ALARM_LEVEL = AlarmLevel.INFO
    ALARM_LIFETIME_SECS = 12 * 60 * 60
    TITLE = 'Security is still disabled — press Resume to re-enable'

    @classmethod
    def signature(cls) -> AlarmSignature:
        return AlarmSignature(
            alarm_source = cls.ALARM_SOURCE,
            alarm_type = cls.ALARM_TYPE,
            alarm_level = cls.ALARM_LEVEL,
        )

    @classmethod
    def create_alarm( cls, timestamp : datetime ) -> Alarm:
        return Alarm(
            alarm_source = cls.ALARM_SOURCE,
            alarm_type = cls.ALARM_TYPE,
            alarm_level = cls.ALARM_LEVEL,
            title = cls.TITLE,
            sensor_response_list = [],
            # Must show while security is off.
            security_level = SecurityLevel.OFF,
            alarm_lifetime_secs = cls.ALARM_LIFETIME_SECS,
            timestamp = timestamp,
        )
