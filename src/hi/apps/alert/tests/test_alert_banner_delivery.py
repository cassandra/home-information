import json
import logging

from django.urls import reverse

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.alarm import Alarm
from hi.apps.alert.alert_manager import AlertManager
from hi.apps.alert.alert_queue import AlertQueue
from hi.apps.alert.enums import AlarmLevel, AlarmSource
from hi.apps.common.id_replace import ID_REPLACE_HASH_ATTR
from hi.apps.security.enums import SecurityLevel
from hi.constants import DIVID
from hi.testing.view_test_base import SyncViewTestCase

logging.disable(logging.CRITICAL)


class TestAlertBannerDelivery(SyncViewTestCase):
    """
    The alert banner reaches the console through the status poll and the
    acknowledge response. The client replaces it only when its hash changes,
    so an unchanged alert list must hash identically on every poll, and the
    acknowledge response must stamp the hash the next poll will report.
    """

    BANNER_ID = DIVID['ALERT_BANNER_CONTENT']

    def setUp(self):
        super().setUp()
        self.alert_manager = AlertManager()
        self._saved_alert_queue = self.alert_manager._alert_queue
        self.alert_manager._alert_queue = AlertQueue()
        return

    def tearDown(self):
        self.alert_manager._alert_queue = self._saved_alert_queue
        super().tearDown()
        return

    def _add_alert( self, alarm_type : str, title : str ):
        alarm = Alarm(
            alarm_source = AlarmSource.EVENT,
            alarm_type = alarm_type,
            alarm_level = AlarmLevel.CRITICAL,
            title = title,
            sensor_response_list = [],
            security_level = SecurityLevel.LOW,
            alarm_lifetime_secs = 300,
            timestamp = datetimeproxy.now(),
        )
        return self.alert_manager._alert_queue.add_alarm( alarm )

    def _poll_banner( self ):
        response = self.client.get( reverse( 'api_status' ))
        self.assertSuccessResponse( response )
        data = response.json()
        return ( data['idReplaceUpdateMap'][self.BANNER_ID],
                 data['idReplaceHashMap'][self.BANNER_ID] )

    def test_status_poll_delivers_banner(self):
        alert = self._add_alert( alarm_type = 'motion', title = 'Yard Motion' )

        banner_html, _ = self._poll_banner()

        self.assertIn( f'data-alert-id="{alert.id}"', banner_html )
        return

    def test_unchanged_alerts_hash_identically_across_polls(self):
        self._add_alert( alarm_type = 'motion', title = 'Yard Motion' )

        _, first_hash = self._poll_banner()
        _, second_hash = self._poll_banner()

        self.assertEqual( first_hash, second_hash )
        return

    def test_acknowledge_removes_alert_and_stamps_next_poll_hash(self):
        acknowledged_alert = self._add_alert( alarm_type = 'motion', title = 'Yard Motion' )
        other_alert = self._add_alert( alarm_type = 'door', title = 'Front Door' )

        response = self.client.post(
            reverse( 'alert_acknowledge', kwargs = { 'alert_id': acknowledged_alert.id } ))
        self.assertSuccessResponse( response )
        data = json.loads( response.content )
        banner_html = data['replace'][self.BANNER_ID]
        stamped_hash = data['setAttributes'][self.BANNER_ID][ID_REPLACE_HASH_ATTR]

        self.assertTrue( acknowledged_alert.is_acknowledged )
        self.assertNotIn( f'data-alert-id="{acknowledged_alert.id}"', banner_html )
        self.assertIn( f'data-alert-id="{other_alert.id}"', banner_html )

        _, poll_hash = self._poll_banner()
        self.assertEqual( stamped_hash, poll_hash )
        return
