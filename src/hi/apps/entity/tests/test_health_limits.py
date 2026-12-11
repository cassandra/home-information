import logging

from django.test import SimpleTestCase

from hi.apps.entity.enums import HealthSeverity
from hi.apps.entity.health_limits import HealthLimits

logging.disable(logging.CRITICAL)


class TestHealthLimits( SimpleTestCase ):

    def test_each_limit_is_inclusive( self ):
        limits = HealthLimits( warning_at = 81.0, error_at = 90.0 )
        cases = [
            ( 80.9, HealthSeverity.OK ),
            ( 81.0, HealthSeverity.WARNING ),
            ( 89.9, HealthSeverity.WARNING ),
            ( 90.0, HealthSeverity.ERROR ),
        ]
        for value, expected in cases:
            with self.subTest( value = value ):
                self.assertEqual( limits.severity_of( value ), expected )
