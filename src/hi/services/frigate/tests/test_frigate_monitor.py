"""Multi-poll tests of FrigateMonitor: what HI emits as a scene unfolds.

Object observation and the activity rules have their own tests; these
cover how the monitor joins them and what its SensorResponses carry.
"""
from datetime import timedelta
import logging
from typing import List
from unittest.mock import AsyncMock, Mock, patch

from hi.apps.entity.enums import EntityStateValue
from hi.apps.sense.enums import CorrelationRole
from hi.apps.sense.transient_models import SensorResponse
from hi.testing.async_task_utils import AsyncTaskFastTestCase

from hi.services.frigate.constants import FrigateDetailKeys, FrigateTimeouts
from hi.services.frigate.frigate_connector import FrigateConnector
from hi.services.frigate.frigate_manager import FrigateManager
from hi.services.frigate.frigate_object_observer import FrigateObjectObserver
from hi.services.frigate.monitors import FrigateMonitor

from .fake_frigate import T0, FakeFrigate

logging.disable( logging.CRITICAL )

PERSON = str( EntityStateValue.OBJECT_PERSON )
CAR = str( EntityStateValue.OBJECT_CAR )
NONE = str( EntityStateValue.OBJECT_NONE )

START = CorrelationRole.START
END = CorrelationRole.END


class _MonitorTestBase( AsyncTaskFastTestCase ):

    def setUp(self):
        super().setUp()
        self.frigate = FakeFrigate()
        self.monitor = self.create_monitor()
        now_patcher = patch( 'hi.services.frigate.monitors.datetimeproxy.now' )
        self.mock_now = now_patcher.start()
        self.addCleanup( now_patcher.stop )
        return

    def create_monitor(self) -> FrigateMonitor:
        monitor = FrigateMonitor()
        monitor._frigate_manager = self.frigate
        monitor._object_observer = FrigateObjectObserver( frigate_manager = self.frigate )
        monitor._was_initialized = True
        return monitor

    def poll( self, secs : float, camera_name : str = 'drive' ) -> List[ SensorResponse ]:
        self.mock_now.return_value = T0 + timedelta( seconds = secs )
        response_map = self.run_async( self.monitor._poll() )
        return response_map.get( FrigateMonitor._to_sensor_key( camera_name ), [] )

    def poll_changes( self, start_secs : float, end_secs : float ) -> List[ SensorResponse ]:
        """Regular 4 s polls, both ends included, without idle responses."""
        changes = []
        secs = start_secs
        while secs <= end_secs:
            changes.extend( x for x in self.poll( secs ) if x.correlation_id )
            secs += 4
            continue
        return changes

    def summarize( self, responses : List[ SensorResponse ] ) -> List:
        return [
            ( x.value, x.correlation_role, round( ( x.timestamp - T0 ).total_seconds() ))
            for x in responses
        ]


class TestScenes( _MonitorTestBase ):

    def test_car_parks_driver_walks_in_then_car_leaves(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1, label = 'car' )
        changes = self.poll_changes( 4, 12 )
        self.frigate.stop( 'a', 14 )
        changes += self.poll_changes( 16, 16 )
        self.frigate.appear( 'b', 18, label = 'person' )
        changes += self.poll_changes( 20, 36 )
        self.frigate.leave( 'b', 38 )
        changes += self.poll_changes( 40, 1000 )
        self.assertEqual( self.summarize( changes ), [
            ( CAR, START, 4 ),
            ( PERSON, None, 20 ),
            ( NONE, END, 36 ),
        ])
        self.assertEqual( len( { x.correlation_id for x in changes } ), 1 )

        self.frigate.resume( 'a', 1001 )
        self.frigate.leave( 'a', 1003 )
        departure = self.poll_changes( 1004, 1100 )
        self.assertEqual( self.summarize( departure ), [
            ( CAR, START, 1004 ),
            ( NONE, END, 1004 ),
        ])
        self.assertNotEqual( departure[ 0 ].correlation_id, changes[ 0 ].correlation_id )

    def test_person_leaving_returns_to_none_within_two_polls(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1, label = 'person' )
        self.poll( 4 )
        self.frigate.leave( 'a', 5 )
        self.assertEqual( self.poll( 8 ), [] )
        self.assertEqual( self.summarize( self.poll( 12 )), [ ( NONE, END, 4 ) ] )

    def test_second_arrival_after_the_hold_is_a_new_activity(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1, label = 'car' )
        changes = self.poll_changes( 4, 12 )
        self.frigate.stop( 'a', 14 )
        changes += self.poll_changes( 16, 28 )
        self.frigate.appear( 'b', 30, label = 'person' )
        changes += self.poll_changes( 32, 36 )
        self.assertEqual( self.summarize( changes ), [
            ( CAR, START, 4 ),
            ( NONE, END, 12 ),
            ( PERSON, START, 32 ),
        ])

    def test_objects_that_are_not_alerts_leave_camera_idle(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1, severity = 'detection' )
        self.frigate.appear( 'b', 1, severity = None )
        self.assertEqual( self.summarize( self.poll( 4 )), [ ( NONE, None, 4 ) ] )

    def test_cameras_are_independent(self):
        self.frigate.camera_names = [ 'drive', 'yard' ]
        self.poll( 0 )
        self.frigate.appear( 'a', 1, camera = 'drive', label = 'car' )
        self.assertEqual( self.summarize( self.poll( 4, 'drive' )), [ ( CAR, START, 4 ) ] )
        self.assertEqual( self.summarize( self.poll( 8, 'yard' )), [ ( NONE, None, 8 ) ] )

    def test_slow_polling_still_sees_objects_that_came_and_went(self):
        self.frigate.polling_interval_secs = 60
        self.poll( 0 )
        self.frigate.appear( 'a', 10 )
        self.frigate.leave( 'a', 20 )
        self.assertEqual( self.summarize( self.poll( 60 )), [ ( CAR, START, 60 ) ] )
        self.assertEqual( self.summarize( self.poll( 120 )), [ ( NONE, END, 60 ) ] )

    def test_changes_are_ordered_and_distinct_in_time(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.leave( 'a', 2 )
        self.frigate.appear( 'b', 3, label = 'person' )
        changes = self.poll_changes( 4, 4 )
        self.frigate.leave( 'b', 5 )
        changes += self.poll_changes( 8, 20 )
        self.frigate.appear( 'c', 41 )
        self.frigate.leave( 'c', 42 )
        changes += self.poll_changes( 44, 60 )
        self.assertEqual( len( changes ), 4 )
        timestamps = [ x.timestamp for x in changes ]
        self.assertEqual( timestamps, sorted( timestamps ))
        self.assertEqual( len( set( timestamps )), len( timestamps ))

    def test_slow_polling_does_not_make_every_poll_an_activity(self):
        self.frigate.polling_interval_secs = 60
        self.frigate.appear( 'a', -1 )
        changes = []
        for secs in range( 0, 601, 60 ):
            changes += self.poll( secs )
            continue
        self.assertEqual( self.summarize( changes ), [ ( CAR, START, 0 ) ] )


class TestIdle( _MonitorTestBase ):

    def test_idle_camera_is_reported_every_poll_without_correlation(self):
        for secs in [ 0, 4 ]:
            responses = self.poll( secs )
            self.assertEqual( self.summarize( responses ), [ ( NONE, None, secs ) ] )
            self.assertIsNone( responses[ 0 ].correlation_id )
            continue

    def test_nothing_is_reported_while_active_and_unchanged(self):
        self.frigate.appear( 'a', -1 )
        self.poll( 0 )
        self.assertEqual( self.poll( 4 ), [] )
        self.frigate.stop( 'a', 6 )
        self.assertEqual( self.poll( 8 ), [] )

    def test_camera_removed_from_frigate_ends_then_goes_silent(self):
        self.frigate.appear( 'a', -1 )
        self.poll( 0 )
        self.frigate.leave( 'a', 1 )
        self.frigate.camera_names = []
        self.assertEqual(
            self.summarize( self.poll_changes( 4, 60 )),
            [ ( NONE, END, 0 ) ],
        )
        self.assertEqual( self.poll( 64 ), [] )


class TestResponseContent( _MonitorTestBase ):

    def test_details_describe_the_representative_object(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1, label = 'truck' )
        self.frigate.appear( 'b', 1, label = 'person', zones = [ 'porch', 'walk' ] )
        started = self.poll( 4 )[ 0 ]
        self.assertEqual( started.detail_attrs, {
            FrigateDetailKeys.EVENT_ID: 'b',
            FrigateDetailKeys.START_TIME: ( T0 + timedelta( seconds = 1 )).isoformat(),
            FrigateDetailKeys.OBJECT_CLASS: 'person',
            FrigateDetailKeys.OBJECTS_SEEN: 'truck, person',
            FrigateDetailKeys.SCORE: '0.85',
            FrigateDetailKeys.ZONES: 'porch, walk',
        })
        self.assertTrue( started.has_event_video_snapshot )
        self.assertLessEqual( len( started.correlation_id ), 32 )

    def test_start_of_a_resumed_object_is_when_it_moved_again(self):
        self.frigate.appear( 'a', -3600 )
        self.frigate.stop( 'a', -3500 )
        self.poll( 0 )
        self.frigate.resume( 'a', 2 )
        started = self.poll( 4 )[ 0 ]
        self.assertEqual(
            started.detail_attrs[ FrigateDetailKeys.START_TIME ],
            ( T0 + timedelta( seconds = 2 )).isoformat(),
        )

    def test_sub_label_and_single_object_details(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1, label = 'person' )
        self.frigate.set_field( 'a', 'sub_label', 'jane' )
        attrs = self.poll( 4 )[ 0 ].detail_attrs
        self.assertEqual( attrs[ FrigateDetailKeys.SUB_LABEL ], 'jane' )
        self.assertNotIn( FrigateDetailKeys.OBJECTS_SEEN, attrs )
        self.assertNotIn( FrigateDetailKeys.ZONES, attrs )

    def test_end_response_gives_the_activity_clip(self):
        """Joins what the monitor emits with what the connector reads."""
        self.poll( 0 )
        self.frigate.appear( 'a', 1, label = 'person' )
        self.poll( 4 )
        self.frigate.leave( 'a', 5 )
        ended = self.poll_changes( 8, 12 )[ 0 ]
        clip_ready_datetime = T0 + timedelta( seconds = 600 )
        with patch.object( FrigateManager, 'get_recording_clip_url', return_value = 'url' ) as get_url, \
             patch( 'hi.services.frigate.frigate_connector.datetimeproxy.now',
                    return_value = clip_ready_datetime ):
            stream = FrigateConnector().get_sensor_response_video_stream( sensor_response = ended )
        self.assertEqual( stream.source_url, 'url' )
        padding = timedelta( seconds = FrigateTimeouts.CLIP_PADDING_SECS )
        get_url.assert_called_once_with(
            camera_name = 'drive',
            start_datetime = T0 + timedelta( seconds = 1 ) - padding,
            end_datetime = T0 + timedelta( seconds = 4 ) + padding,
        )

    def test_duration_is_known_only_at_the_end(self):
        self.frigate.appear( 'a', -1 )
        started = self.poll_changes( 0, 20 )[ 0 ]
        self.assertNotIn( FrigateDetailKeys.DURATION_SECS, started.detail_attrs )
        self.frigate.stop( 'a', 22 )
        ended = self.poll_changes( 24, 80 )[ 0 ]
        self.assertEqual( ended.detail_attrs[ FrigateDetailKeys.DURATION_SECS ], '21.0' )

    def test_only_the_end_has_a_clip(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1, label = 'car' )
        changes = self.poll_changes( 4, 4 )
        self.frigate.appear( 'b', 5, label = 'person' )
        changes += self.poll_changes( 8, 8 )
        self.frigate.leave( 'a', 9 )
        self.frigate.leave( 'b', 9 )
        changes += self.poll_changes( 12, 40 )
        self.assertEqual( [ x.has_event_video_clip for x in changes ], [ False, False, True ] )
        self.assertTrue( all( x.has_event_video_snapshot for x in changes ))

    def test_no_clip_from_camera_that_does_not_record(self):
        self.frigate.is_recording = False
        self.frigate.appear( 'a', -1 )
        self.poll( 0 )
        self.frigate.leave( 'a', 1 )
        ended = self.poll_changes( 4, 40 )[ 0 ]
        self.assertFalse( ended.has_event_video_clip )


class TestBoundaries( _MonitorTestBase ):

    def test_hi_start_clears_stale_state_when_nothing_moves(self):
        self.frigate.appear( 'a', -3600 )
        self.frigate.stop( 'a', -3500 )
        self.assertEqual( self.summarize( self.poll( 0 )), [ ( NONE, None, 0 ) ] )

    def test_hi_restart_during_activity_begins_a_new_one_that_ends(self):
        self.frigate.appear( 'a', -1, label = 'person' )
        before = self.poll( 0 )
        self.monitor = self.create_monitor()
        after = self.poll( 10 )
        self.assertEqual( self.summarize( after ), [ ( PERSON, START, 10 ) ] )
        self.assertNotEqual( before[ 0 ].correlation_id, after[ 0 ].correlation_id )
        self.frigate.stop( 'a', 12 )
        ended = self.poll_changes( 14, 80 )
        self.assertEqual( self.summarize( ended ), [ ( NONE, END, 10 ) ] )
        self.assertEqual( ended[ 0 ].correlation_id, after[ 0 ].correlation_id )

    def test_outage_emits_nothing_then_resolves_stale_activity(self):
        self.frigate.appear( 'a', -1 )
        self.poll( 0 )
        self.frigate.are_lists_failing = True
        with self.assertRaises( ValueError ):
            self.poll( 4 )
        self.frigate.are_lists_failing = False
        self.frigate.leave( 'a', 30 )
        self.frigate.appear( 'b', 100 )
        self.frigate.leave( 'b', 110 )
        self.assertEqual( self.summarize( self.poll( 120 )), [ ( NONE, END, 0 ) ] )
        self.assertEqual( self.summarize( self.poll( 124 )), [ ( NONE, None, 124 ) ] )

    def test_clock_going_back_ends_the_activity(self):
        self.frigate.appear( 'a', -1 )
        self.poll( 0 )
        self.frigate.stop( 'a', 1 )
        self.assertEqual( self.summarize( self.poll( -100 )), [ ( NONE, END, 0 ) ] )

    def test_camera_list_failure_loses_no_movement(self):
        self.poll( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.leave( 'a', 3 )
        self.frigate.are_cameras_failing = True
        with self.assertRaises( ValueError ):
            self.poll( 4 )
        self.frigate.are_cameras_failing = False
        self.assertEqual( self.summarize( self.poll( 8 )), [ ( CAR, START, 8 ) ] )

    def test_malformed_records_do_not_stop_other_cameras(self):
        self.frigate.camera_names = [ 'drive', 'yard' ]
        self.poll( 0 )
        self.frigate.appear( 'bad', 1, camera = 'drive' )
        self.frigate.remove_field( 'bad', 'label' )
        self.frigate.appear( 'a', 1, camera = 'yard', label = 'person' )
        self.assertEqual( self.summarize( self.poll( 4, 'yard' )), [ ( PERSON, START, 4 ) ] )

    def test_short_outage_does_not_split_activity(self):
        self.frigate.appear( 'a', -1 )
        self.poll( 0 )
        self.assertEqual( self.poll( 30 ), [] )


class FakeSensorResponseManager:
    """Records what would become state changes: like the real one, it skips a
    response whose value equals the latest. Can be made to fail."""

    def __init__(self):
        self.latest_value_map = {}
        self.recorded = []
        self.failures_remaining = 0
        return

    async def update_with_latest_sensor_response_lists( self, sensor_response_list_map ):
        if self.failures_remaining:
            self.failures_remaining -= 1
            raise RuntimeError( 'database is locked' )
        for integration_key, responses in sensor_response_list_map.items():
            for response in sorted( responses, key = lambda x : x.timestamp ):
                if response.value != self.latest_value_map.get( integration_key ):
                    self.latest_value_map[ integration_key ] = response.value
                    self.recorded.append( response )
                continue
            continue
        return


class TestDoWork( _MonitorTestBase ):

    def setUp(self):
        super().setUp()
        self.sensor_response_manager = FakeSensorResponseManager()
        self.monitor._sensor_response_manager = self.sensor_response_manager
        return

    def do_work( self, secs : float ):
        self.mock_now.return_value = T0 + timedelta( seconds = secs )
        try:
            self.run_async( self.monitor.do_work() )
        except RuntimeError:
            pass
        return

    def recorded_changes(self) -> List:
        return self.summarize([ x for x in self.sensor_response_manager.recorded if x.correlation_id ])

    def test_unsupported_version_is_an_error_until_upgraded(self):
        self.frigate.version = '0.14.1-f4f3cfa'
        with patch.object( self.monitor, 'record_error' ) as mock_record_error:
            self.do_work( 0 )
        mock_record_error.assert_called_once()
        self.assertEqual( self.sensor_response_manager.recorded, [] )
        self.frigate.version = '0.15.0'
        self.do_work( 4 )
        self.assertEqual( len( self.sensor_response_manager.recorded ), 1 )

    def test_unrecognized_version_is_allowed(self):
        self.frigate.version = 'dev'
        self.do_work( 0 )
        self.assertEqual( len( self.sensor_response_manager.recorded ), 1 )

    def test_changes_that_could_not_be_saved_are_saved_with_the_next_poll(self):
        self.do_work( 0 )
        self.frigate.appear( 'a', 1, label = 'person' )
        self.sensor_response_manager.failures_remaining = 1
        self.do_work( 4 )
        self.do_work( 8 )
        self.frigate.leave( 'a', 9 )
        self.sensor_response_manager.failures_remaining = 2
        for secs in [ 12, 16, 20 ]:
            self.do_work( secs )
            continue
        self.assertEqual( self.recorded_changes(), [
            ( PERSON, START, 4 ),
            ( NONE, END, 8 ),
        ])

    def test_failed_object_requests_are_a_warning_not_healthy(self):
        self.do_work( 0 )
        self.frigate.appear( 'a', 1 )
        self.frigate.failing_timeline_ids = { 'a' }
        with patch.object( self.monitor, 'record_warning' ) as mock_record_warning, \
             patch.object( self.monitor, 'record_healthy' ) as mock_record_healthy:
            self.do_work( 4 )
        mock_record_warning.assert_called_once()
        mock_record_healthy.assert_not_called()

    def test_settings_change_starts_afresh_and_checks_version_again(self):
        self.monitor = FrigateMonitor()
        self.monitor.frigate_manager_async = AsyncMock( return_value = self.frigate )
        self.monitor.frigate_manager = Mock( return_value = self.frigate )
        self.monitor.sensor_response_manager_async = AsyncMock(
            return_value = self.sensor_response_manager )
        self.monitor._sensor_response_manager = self.sensor_response_manager
        self.frigate.register_change_listener = Mock()
        self.frigate.add_subordinate_health_status_provider = Mock()
        self.frigate.get_version_async = AsyncMock( return_value = '0.18.2' )
        self.frigate.appear( 'a', -1, label = 'person' )
        self.do_work( 0 )
        self.frigate.register_change_listener.assert_called_with( self.monitor.refresh )
        first_activity_id = self.monitor._activity_trackers[ 'drive' ].activity.activity_id
        self.monitor.refresh()
        self.do_work( 4 )
        self.assertEqual( self.frigate.get_version_async.await_count, 2 )
        self.assertNotEqual(
            self.monitor._activity_trackers[ 'drive' ].activity.activity_id,
            first_activity_id,
        )
