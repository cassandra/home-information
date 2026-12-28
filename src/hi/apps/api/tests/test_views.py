import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from django.urls import reverse

from hi.apps.alert.alert_manager import AlertManager
import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.config.settings_manager import SettingsManager
from hi.apps.console.console_helper import ConsoleSettingsHelper
from hi.apps.console.console_manager import ConsoleManager
from hi.apps.console.constants import ConsoleConstants
from hi.apps.console.settings import ConsoleSetting
from hi.apps.console.tests.synthetic_data import AutoViewSyntheticData
from hi.apps.console.transient_view_manager import TransientViewManager
from hi.apps.console.view_url_utils import ViewUrlUtils
from hi.testing.view_test_base import AsyncViewTestCase

logging.disable(logging.CRITICAL)


class TestStatusView(AsyncViewTestCase):
    """
    Tests for StatusView - demonstrates asynchronous JSON view testing.
    This critical view is called every 3 seconds from clients and provides
    the main payload that drives client-side view updates.
    """

    def test_status_view_returns_json_with_ajax(self):
        """Test that StatusView returns valid JSON when called with AJAX headers."""
        url = reverse('api_status')
        response = self.async_get(url)
        
        self.assertSuccessResponse(response)
        self.assertJsonResponse(response)
        
        data = response.json()
        # Verify required fields in the status response
        self.assertIn('timestamp', data)
        self.assertIn('startTimestamp', data)
        self.assertIn('alertData', data)
        self.assertIn('entityStateStatusMap', data)
        self.assertIn('idReplaceUpdateMap', data)
        self.assertIn('idReplaceHashMap', data)
        self.assertIn('consoleLocked', data)

    def test_status_view_reports_console_locked_false_by_default(self):
        """Test that status response defaults consoleLocked to False."""
        url = reverse('api_status')
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        data = response.json()
        self.assertFalse(data['consoleLocked'])

    def test_status_view_reports_console_locked_true_when_session_locked(self):
        """Test that status response reflects session lock state."""
        session = self.client.session
        session[ConsoleConstants.CONSOLE_LOCKED_SESSION_VAR] = True
        session.save()

        url = reverse('api_status')
        response = self.async_get(url)

        self.assertSuccessResponse(response)
        data = response.json()
        self.assertTrue(data['consoleLocked'])

    def test_status_view_timestamp_format(self):
        """Test that timestamps in status response are properly formatted."""
        url = reverse('api_status')
        response = self.async_get(url)
        
        self.assertSuccessResponse(response)
        data = response.json()
        
        # Verify timestamps are valid ISO format
        timestamp = data['timestamp']
        start_timestamp = data['startTimestamp']
        
        # Should be able to parse as datetime
        parsed_timestamp = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        parsed_start_timestamp = datetime.fromisoformat(start_timestamp.replace('Z', '+00:00'))
        
        self.assertIsInstance(parsed_timestamp, datetime)
        self.assertIsInstance(parsed_start_timestamp, datetime)

    def test_status_view_with_last_timestamp_parameter(self):
        """Test status view handles lastTimestamp query parameter correctly."""
        last_timestamp = datetime.now(timezone.utc).isoformat()
        url = reverse('api_status')
        response = self.async_get(url, {'lastTimestamp': last_timestamp})
        
        self.assertSuccessResponse(response)
        self.assertJsonResponse(response)
        
        data = response.json()
        self.assertIn('timestamp', data)
        # The response should still contain all required fields
        self.assertIn('alertData', data)

    def test_status_view_with_invalid_timestamp_parameter(self):
        """Test status view handles invalid lastTimestamp parameter with error response."""
        url = reverse('api_status')
        response = self.async_get(url, {'lastTimestamp': 'invalid-date'})
        
        # Should return error response for invalid timestamp
        self.assertErrorResponse(response)

    def test_status_view_hash_map_structure(self):
        """Test that idReplaceHashMap contains valid MD5 hashes."""
        url = reverse('api_status')
        response = self.async_get(url)
        
        self.assertSuccessResponse(response)
        data = response.json()
        
        id_replace_map = data['idReplaceUpdateMap']
        id_replace_hash_map = data['idReplaceHashMap']
        
        # Hash map should have entries for each id_replace_map entry
        for element_id in id_replace_map.keys():
            self.assertIn(element_id, id_replace_hash_map)
            # MD5 hashes should be 32 character hex strings
            hash_value = id_replace_hash_map[element_id]
            self.assertEqual(len(hash_value), 32)
            self.assertTrue(all(c in '0123456789abcdef' for c in hash_value.lower()))

    def test_status_view_alert_data_structure(self):
        """Test that alertData has expected structure."""
        url = reverse('api_status')
        response = self.async_get(url)
        
        self.assertSuccessResponse(response)
        data = response.json()
        
        alert_data = data['alertData']
        self.assertIsInstance(alert_data, dict)
        # AlertData should be a dict (specific structure depends on AlertStatusData.to_dict())


class TestStatusViewAutoView( AsyncViewTestCase ):
    """ From an alarm reaching the alert queue to what each console is sent. """

    DURATION_SECS = int( ConsoleSetting.AUTO_VIEW_DURATION.definition.initial_value )
    SAVED_SET_SESSION_VAR = 'multi_stream_entity_ids'

    def setUp( self ):
        super().setUp()
        for singleton_class in ( AlertManager,
                                 ConsoleSettingsHelper,
                                 SettingsManager,
                                 TransientViewManager ):
            singleton_class._instance = None
            self.addCleanup( setattr, singleton_class, '_instance', None )
            continue
        # The singleton's camera cache outlives a test.
        ConsoleManager()._invalidate_camera_control_cache()
        self.addCleanup( ConsoleManager()._invalidate_camera_control_cache )
        self.addCleanup( datetimeproxy.reset )
        self.start_datetime = datetimeproxy.now()
        self.porch = AutoViewSyntheticData.create_motion_sensor( 'Porch' )
        self.garage = AutoViewSyntheticData.create_motion_sensor( 'Garage' )

    def _raise_alarm( self, sensor ):
        alarm = AutoViewSyntheticData.create_alarm(
            sensors = [ sensor ],
            timestamp = datetimeproxy.now(),
        )
        AlertManager().upsert_alarm( alarm )

    def _poll( self, seconds : int, previous_timestamp : str = None ) -> Dict[ str, Any ]:
        datetimeproxy.set( self.start_datetime + timedelta( seconds = seconds ))
        response = self.async_get( reverse( 'api_status' ), {
            'lastTimestamp': previous_timestamp or self.start_datetime.isoformat(),
        })
        self.assertSuccessResponse( response )
        return response.json()

    def _view_url( self, *sensors ):
        return ViewUrlUtils.get_live_view_url(
            sorted( sensor.entity_state.entity.id for sensor in sensors ) )

    def test_new_alarm_is_delivered_by_the_same_poll( self ):
        self._raise_alarm( self.porch )
        first_poll = self._poll( seconds = 2 )
        self.assertEqual( first_poll['transientViewSuggestion'], {
            'url': self._view_url( self.porch ),
            'durationSeconds': self.DURATION_SECS,
        })
        second_poll = self._poll( seconds = 4, previous_timestamp = first_poll['timestamp'] )
        self.assertNotIn( 'transientViewSuggestion', second_poll )

    def test_console_polling_later_reverts_at_the_same_time( self ):
        self._raise_alarm( self.porch )
        self._poll( seconds = 2 )
        suggestion = self._poll( seconds = 12 )['transientViewSuggestion']
        self.assertAlmostEqual( suggestion['durationSeconds'], self.DURATION_SECS - 10, delta = 1 )

    def test_alarm_merged_into_existing_alert_adds_its_stream( self ):
        self._raise_alarm( self.porch )
        first_poll = self._poll( seconds = 2 )
        self._raise_alarm( self.garage )
        self.assertEqual( len( AlertManager().unacknowledged_alert_list ), 1 )

        second_poll = self._poll( seconds = 4, previous_timestamp = first_poll['timestamp'] )
        self.assertEqual( second_poll['transientViewSuggestion']['url'],
                          self._view_url( self.porch, self.garage ) )

    def test_acknowledged_alert_is_not_shown( self ):
        self._raise_alarm( self.porch )
        for alert in AlertManager().unacknowledged_alert_list:
            AlertManager().acknowledge_alert( alert.id )
            continue
        self.assertNotIn( 'transientViewSuggestion', self._poll( seconds = 2 ) )

    def test_suggested_view_opens_and_leaves_saved_grid_selection( self ):
        session = self.client.session
        session[self.SAVED_SET_SESSION_VAR] = [ 101, 102 ]
        session.save()
        self._raise_alarm( self.porch )
        self._raise_alarm( self.garage )

        suggestion = self._poll( seconds = 2 )['transientViewSuggestion']
        self.assertSuccessResponse( self.async_get( suggestion['url'] ) )
        self.assertEqual( self.client.session[self.SAVED_SET_SESSION_VAR], [ 101, 102 ] )
