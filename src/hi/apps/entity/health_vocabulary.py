"""
Health vocabulary: the words integrations use to report the health of
something, and the severity each one means to HI.

Integration-neutral: a converter hands over the set of values a
discrete state can take (e.g., the ``options`` of a Home Assistant
``enum`` sensor), and the vocabulary says whether that set reads as
health, and which kind:

* A **severity scale** (values only from ``ok/warning/error/critical``)
  is an overall verdict, e.g. a server's roll-up status. Role
  HEALTH_STATUS: colored and alarm-worthy.
* **Component health** (values from the wider vocabulary) is the
  condition of one part, e.g. a RAID array or a set of disks. Role
  COMPONENT_HEALTH: colored only.

Detection is conservative: every value must be known, and ``ok`` must
be among them, so an unrelated enum that happens to share a word or
two is not mistaken for health. Values are matched exactly (no case
folding); add new words to the table below as integrations need them.
"""

from typing import Iterable, List, Optional

from .enums import EntityStateRole, HealthSeverity


class HealthVocabulary:

    OK_VALUE = 'ok'

    # The roles ``role_for_values`` assigns: states whose values are
    # health words, colored by their severity.
    HEALTH_ROLES = frozenset({
        EntityStateRole.HEALTH_STATUS,
        EntityStateRole.COMPONENT_HEALTH,
    })

    SEVERITY_SCALE_TO_SEVERITY = {
        'ok'       : HealthSeverity.OK,
        'warning'  : HealthSeverity.WARNING,
        'error'    : HealthSeverity.ERROR,
        'critical' : HealthSeverity.ERROR,
    }

    # Words for one part's condition. Severities follow the Server
    # Health script's roll-up (RAID_LEVEL / DISK_LEVEL): ``degraded``
    # means redundancy is lost, so it is an error, not a warning.
    COMPONENT_VALUE_TO_SEVERITY = {
        'none'       : HealthSeverity.OK,
        'standby'    : HealthSeverity.OK,
        'checking'   : HealthSeverity.OK,
        'rebuilding' : HealthSeverity.WARNING,
        'unreadable' : HealthSeverity.WARNING,
        'degraded'   : HealthSeverity.ERROR,
        'failing'    : HealthSeverity.ERROR,
        'failed'     : HealthSeverity.ERROR,
    }

    VALUE_TO_SEVERITY = {
        **SEVERITY_SCALE_TO_SEVERITY,
        **COMPONENT_VALUE_TO_SEVERITY,
    }

    @classmethod
    def role_for_values( cls, values : Iterable[ str ] ) -> Optional[ EntityStateRole ]:
        """The health role for a discrete state that can take
        ``values``, or None when they don't read as health."""
        value_set = set( values or [] )
        if cls.OK_VALUE not in value_set:
            return None
        if value_set <= cls.SEVERITY_SCALE_TO_SEVERITY.keys():
            return EntityStateRole.HEALTH_STATUS
        if value_set <= cls.VALUE_TO_SEVERITY.keys():
            return EntityStateRole.COMPONENT_HEALTH
        return None

    @classmethod
    def severity_of( cls, value : Optional[ str ] ) -> Optional[ HealthSeverity ]:
        return cls.VALUE_TO_SEVERITY.get( value )

    @classmethod
    def severity_scale_values( cls, severity : HealthSeverity ) -> List[ str ]:
        """The values of a HEALTH_STATUS state that mean ``severity``."""
        return [
            value for value, value_severity in cls.SEVERITY_SCALE_TO_SEVERITY.items()
            if value_severity == severity
        ]
