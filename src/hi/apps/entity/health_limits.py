from dataclasses import dataclass
from typing import Optional

from .enums import EntityStateRole, HealthSeverity


@dataclass( frozen = True )
class HealthLimits:
    """Where a numeric reading stops being OK: at or above
    ``warning_at`` it is a warning, at or above ``error_at`` an error.
    Both are in the unit the reading is compared in."""

    warning_at  : float
    error_at    : float

    def severity_of( self, value : float ) -> HealthSeverity:
        if value >= self.error_at:
            return HealthSeverity.ERROR
        if value >= self.warning_at:
            return HealthSeverity.WARNING
        return HealthSeverity.OK


class EquipmentHealthLimits:
    """Limits for the roles whose numeric readings are judged by
    health severity rather than their type's usual scale. Limits are in
    the state's stored unit (canonical °C for temperatures, the
    per-thread ratio for CPU load, percent for disk space used). They start from the Server Health
    script's thresholds (warning = 90% of critical; disks use the ATA
    limits) but are not tied to them: HI only uses them for display."""

    ROLE_TO_LIMITS = {
        EntityStateRole.CPU_TEMPERATURE  : HealthLimits( warning_at = 81.0, error_at = 90.0 ),
        EntityStateRole.DISK_TEMPERATURE : HealthLimits( warning_at = 54.0, error_at = 60.0 ),
        EntityStateRole.CPU_LOAD         : HealthLimits( warning_at = 1.8, error_at = 2.0 ),
        EntityStateRole.DISK_SPACE_USED  : HealthLimits( warning_at = 85.5, error_at = 95.0 ),
    }

    @classmethod
    def for_role( cls, entity_state_role : EntityStateRole ) -> Optional[ HealthLimits ]:
        return cls.ROLE_TO_LIMITS.get( entity_state_role )
