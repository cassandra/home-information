import logging
import re
from datetime import timedelta

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.alert_helpers import AlertHelpers
from hi.apps.alert.enums import AlarmLevel
from hi.apps.alert.tests.synthetic_data import AlertSyntheticData
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestAlertBannerContent(BaseTestCase):

    def _render( self, alert_list ) -> str:
        return AlertHelpers.alert_list_to_html_str(
            request = self.create_hi_request(),
            alert_list = alert_list,
        )

    def _rendered_alert_ids( self, html_str : str ):
        return re.findall( r'data-alert-id="([^"]+)"', html_str )

    def test_featured_card_is_highest_priority_alert(self):
        now = datetimeproxy.now()
        info = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.INFO, title = 'Info Alarm', timestamp = now,
        )
        critical = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL, title = 'Critical Alarm',
            timestamp = now - timedelta( minutes = 5 ),
        )
        warning = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.WARNING, title = 'Warning Alarm', timestamp = now,
        )
        html_str = self._render([ info, critical, warning ])

        # Featured card first, then the "+N more" rows in display order.
        self.assertEqual( self._rendered_alert_ids( html_str ),
                          [ critical.id, warning.id, info.id ] )
        self.assertIn( 'hi-alert-card hi-alarm-level-critical', html_str )
        self.assertIn( '+2 more alerts', html_str )
        return

    def test_single_alert_has_no_more_section(self):
        alert = AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.WARNING )
        html_str = self._render([ alert ])

        self.assertIn( 'hi-alert-card', html_str )
        self.assertNotIn( 'hi-alert-more', html_str )
        return

    def test_title_omits_level_prefix_and_shows_event_count(self):
        alert = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL, title = 'Yard Motion',
        )
        for _ in range( 2 ):
            alert.upsert_alarm( AlertSyntheticData.create_single_alarm_alert(
                alarm_level = AlarmLevel.CRITICAL, title = 'Yard Motion',
            ).first_alarm )
        html_str = self._render([ alert ])

        self.assertIn( '>Yard Motion</div>', html_str )
        self.assertNotIn( 'Critical: Yard Motion', html_str )
        self.assertIn( '3 events', html_str )
        return

    def test_empty_list_renders_no_card(self):
        html_str = self._render( [] )

        # The banner layer is shown only while it contains a card.
        self.assertNotIn( 'hi-alert-card', html_str )
        self.assertNotIn( 'hi-alert-pill', html_str )
        return
