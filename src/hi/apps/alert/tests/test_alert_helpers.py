import logging
from datetime import timedelta

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.alarm import Alarm
from hi.apps.alert.alert import Alert
from hi.apps.alert.alert_helpers import AlertHelpers
from hi.apps.alert.enums import AlarmLevel, AlarmSource
from hi.apps.security.enums import SecurityLevel
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestAlertHelpersSortForDisplay(BaseTestCase):

    def _create_alert( self, title : str, alarm_level : AlarmLevel, age_secs : int ) -> Alert:
        alarm = Alarm(
            alarm_source = AlarmSource.EVENT,
            alarm_type = title,
            alarm_level = alarm_level,
            title = title,
            sensor_response_list = [],
            security_level = SecurityLevel.LOW,
            alarm_lifetime_secs = 300,
            timestamp = datetimeproxy.now() - timedelta( seconds = age_secs ),
        )
        return Alert( alarm )

    def test_orders_by_priority_then_newest_first(self):
        old_warning = self._create_alert( 'old-warning', AlarmLevel.WARNING, age_secs = 600 )
        info = self._create_alert( 'info', AlarmLevel.INFO, age_secs = 5 )
        critical = self._create_alert( 'critical', AlarmLevel.CRITICAL, age_secs = 300 )
        new_warning = self._create_alert( 'new-warning', AlarmLevel.WARNING, age_secs = 10 )

        sorted_list = AlertHelpers.sort_for_display(
            [ old_warning, info, critical, new_warning ]
        )

        self.assertEqual(
            [ alert.display_title for alert in sorted_list ],
            [ 'critical', 'new-warning', 'old-warning', 'info' ],
        )
        return

    def test_empty_list(self):
        self.assertEqual( AlertHelpers.sort_for_display( [] ), [] )
        return
