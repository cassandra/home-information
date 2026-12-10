import logging
import re
from datetime import timedelta, timezone as dt_timezone

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.alert_helpers import AlertHelpers
from hi.apps.alert.enums import AlarmLevel
from hi.apps.alert.tests.synthetic_data import AlertSyntheticData
from hi.apps.common.id_replace import id_replace_hash
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestAlertBannerContent(BaseTestCase):

    def _render( self, alert_list, request = None ) -> str:
        return AlertHelpers.alert_list_to_html_str(
            request = request or self.create_hi_request(),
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

        # alert-card.js announces newly arrived alerts from these.
        self.assertEqual(
            re.findall( r'data-alert-summary="([^"]+)"', html_str ),
            [ 'Critical alert: Critical Alarm', 'Warning alert: Warning Alarm', 'Info alert: Info Alarm' ],
        )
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

    def test_empty_list_renders_empty_content_element(self):
        html_str = self._render( [] )

        # The content element is always rendered, since it is replaced by
        # id; the banner layer is shown only while it contains a card.
        self.assertIn( 'id="hi-alert-banner-content"', html_str )
        self.assertNotIn( 'hi-alert-card', html_str )
        self.assertNotIn( 'hi-alert-pill', html_str )
        return

    def test_ages_are_left_for_the_client_to_render(self):
        alert = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL,
            timestamp = datetimeproxy.now() - timedelta( minutes = 5 ),
        )
        html_str = self._render([ alert ])

        time_elements = re.findall( r'<time class="hi-relative-time"[^>]*>([^<]*)</time>', html_str )
        self.assertEqual( time_elements, [ '' ] )
        return

    def test_age_datetime_is_utc_without_fractional_seconds(self):
        """ Six-digit fractional seconds are not in the date format every
        browser's Date.parse must accept. """
        start_datetime = datetimeproxy.now().replace( microsecond = 123456 )
        alert = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL, timestamp = start_datetime,
        )
        html_str = self._render([ alert ])

        expected = start_datetime.astimezone( dt_timezone.utc ).strftime( '%Y-%m-%dT%H:%M:%SZ' )
        self.assertIn( f'<time class="hi-relative-time" datetime="{expected}"', html_str )
        return

    def test_same_alert_list_hashes_identically(self):
        """ The status poll's hash check depends on this: any per-render
        variation (e.g., relative ages) would replace the banner on every
        poll. The raw HTML still differs by the re-masked CSRF tokens,
        which the hash ignores. """
        alert_list = [
            AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.CRITICAL ),
            AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.WARNING ),
        ]
        request = self.create_hi_request()
        first_html_str = self._render( alert_list, request = request )
        datetimeproxy.increment( seconds = 90 )
        try:
            second_html_str = self._render( alert_list, request = request )
        finally:
            datetimeproxy.reset()

        self.assertEqual( id_replace_hash( first_html_str ), id_replace_hash( second_html_str ))
        return

    def test_acknowledge_forms_carry_csrf_token(self):
        alert_list = [
            AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.CRITICAL ),
            AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.WARNING ),
        ]
        html_str = self._render( alert_list )

        self.assertEqual( html_str.count( 'class="hi-alert-ack-form"' ), 2 )
        self.assertEqual( html_str.count( 'name="csrfmiddlewaretoken"' ), 2 )
        return

    def test_hash_changes_when_alert_list_changes(self):
        alert = AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL, title = 'Yard Motion',
        )
        other_alert = AlertSyntheticData.create_single_alarm_alert( alarm_level = AlarmLevel.INFO )
        original_hash = id_replace_hash( self._render([ alert ]) )

        self.assertNotEqual( id_replace_hash( self._render([ alert, other_alert ]) ), original_hash )
        self.assertNotEqual( id_replace_hash( self._render( [] ) ), original_hash )

        alert.upsert_alarm( AlertSyntheticData.create_single_alarm_alert(
            alarm_level = AlarmLevel.CRITICAL, title = 'Yard Motion',
        ).first_alarm )
        self.assertNotEqual( id_replace_hash( self._render([ alert ]) ), original_hash )
        return
