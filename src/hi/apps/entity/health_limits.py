from dataclasses import dataclass

from .enums import HealthSeverity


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
