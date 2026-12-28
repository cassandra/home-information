from datetime import datetime, timedelta, timezone
from typing import List

from hi.apps.alert.alert import Alert
from hi.apps.alert.enums import AlarmLevel
from hi.apps.console.auto_view_stream_ranker import AutoViewStream, AutoViewStreamRanker
from hi.apps.console.console_manager import ConsoleManager
from hi.apps.entity.models import Entity
from hi.apps.sense.models import Sensor
from hi.testing.base_test_case import BaseTestCase

from .synthetic_data import AutoViewSyntheticData


class TestAutoViewStreamRanker( BaseTestCase ):

    T0 = datetime( 2026, 12, 2, 12, 0, 0, tzinfo = timezone.utc )

    def setUp( self ):
        super().setUp()
        # The singleton's camera cache outlives a test.
        ConsoleManager()._invalidate_camera_control_cache()
        self.addCleanup( ConsoleManager()._invalidate_camera_control_cache )
        self.porch = AutoViewSyntheticData.create_motion_sensor( 'Porch' )
        self.garage = AutoViewSyntheticData.create_motion_sensor( 'Garage' )
        self.yard = AutoViewSyntheticData.create_motion_sensor( 'Yard' )

    def _alarm( self, *sensors : Sensor, seconds : int = 0, level : AlarmLevel = AlarmLevel.WARNING ):
        return AutoViewSyntheticData.create_alarm(
            sensors = list( sensors ),
            timestamp = self.T0 + timedelta( seconds = seconds ),
            alarm_level = level,
        )

    def _alert( self, *sensors : Sensor, **kwargs ) -> Alert:
        return Alert( self._alarm( *sensors, **kwargs ) )

    def _get_ranked_streams( self, alert_list : List[ Alert ] ) -> List[ AutoViewStream ]:
        return AutoViewStreamRanker.get_ranked_streams(
            AutoViewStreamRanker.get_entity_alarm_ranks( alert_list ) )

    def _assert_ranked( self, alert_list : List[ Alert ], expected : List[ Sensor ] ):
        stream_list = self._get_ranked_streams( alert_list )
        self.assertEqual( [ stream.entity_id for stream in stream_list ],
                          [ sensor.entity_state.entity.id for sensor in expected ] )

    def test_priority_ranks_before_recency( self ):
        self._assert_ranked(
            alert_list = [
                self._alert( self.porch, seconds = 60, level = AlarmLevel.INFO ),
                self._alert( self.garage, seconds = 0, level = AlarmLevel.CRITICAL ),
                self._alert( self.yard, seconds = 30, level = AlarmLevel.CRITICAL ),
            ],
            expected = [ self.yard, self.garage, self.porch ],
        )

    def test_every_alarm_merged_into_an_alert_counts( self ):
        alert = self._alert( self.porch )
        alert.upsert_alarm( self._alarm( self.garage, seconds = 10 ))
        alert.upsert_alarm( self._alarm( self.yard, seconds = 5 ))
        self._assert_ranked( [ alert ], expected = [ self.garage, self.yard, self.porch ] )

    def test_every_sensor_in_an_alarm_counts( self ):
        stream_list = self._get_ranked_streams(
            [ self._alert( self.porch, self.garage ) ] )
        self.assertEqual( { stream.entity_id for stream in stream_list },
                          { self.porch.entity_state.entity.id, self.garage.entity_state.entity.id } )

    def test_entity_in_several_alerts_takes_highest_priority_and_newest_alarm( self ):
        second_porch_sensor = AutoViewSyntheticData.add_motion_sensor( self.porch.entity_state.entity )
        stream_list = self._get_ranked_streams([
            self._alert( self.porch, seconds = 0, level = AlarmLevel.CRITICAL ),
            self._alert( self.porch, seconds = 40, level = AlarmLevel.INFO ),
            self._alert( second_porch_sensor, seconds = 90, level = AlarmLevel.INFO ),
        ])
        self.assertEqual( len( stream_list ), 1 )
        self.assertEqual( stream_list[0].alarm_rank.priority, AlarmLevel.CRITICAL.priority )
        self.assertEqual( stream_list[0].alarm_rank.latest_datetime, self.T0 + timedelta( seconds = 90 ))

    def test_only_enabled_entities_with_a_live_feed( self ):
        no_video = AutoViewSyntheticData.create_motion_sensor( 'Hall', has_video_stream = False )
        still_only = AutoViewSyntheticData.create_motion_sensor(
            'Attic', has_video_stream = False, has_video_snapshot = True )
        disabled = AutoViewSyntheticData.create_motion_sensor( 'Shed', is_disabled = True )
        polled_snapshot = AutoViewSyntheticData.create_motion_sensor(
            'Gate',
            has_video_stream = False,
            has_video_snapshot = True,
            video_snapshot_stream_fps = 1,
        )
        self._assert_ranked(
            alert_list = [ self._alert( no_video, still_only, disabled, polled_snapshot ) ],
            expected = [ polled_snapshot ],
        )

    def test_alarms_without_a_sensor_are_ignored( self ):
        no_responses = self._alert()
        self._assert_ranked( [ self._alert( None, self.porch ), no_responses ],
                             expected = [ self.porch ] )
        self._assert_ranked( [ no_responses ], expected = [] )

    def test_uses_current_entity_data_rather_than_the_alarm_copy( self ):
        alert = self._alert( self.porch, self.garage, self.yard )
        Entity.objects.filter( id = self.porch.entity_state.entity_id ).update( has_video_stream = False )
        Entity.objects.filter( id = self.garage.entity_state.entity_id ).delete()
        self._assert_ranked( [ alert ], expected = [ self.yard ] )

    def test_status_polls_do_not_query_once_cameras_are_cached( self ):
        alert_list = [ self._alert( self.porch, self.garage ), self._alert( self.yard, self.garage ) ]
        self._get_ranked_streams( alert_list )
        with self.assertNumQueries( 0 ):
            stream_list = self._get_ranked_streams( alert_list )
        self.assertEqual( len( stream_list ), 3 )
