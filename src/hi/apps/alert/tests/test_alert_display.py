from datetime import datetime, timedelta, timezone
import logging
from typing import List
from unittest.mock import Mock, patch

from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from hi.apps.alert.alarm import Alarm
from hi.apps.alert.alert import Alert
from hi.apps.alert.alert_display import AlertDisplay, AlertDisplayBuilder
from hi.apps.alert.enums import AlarmLevel, AlarmSource, AlertVisualType
from hi.apps.entity.enums import EntityStateType, EntityType, VideoStreamType
from hi.apps.entity.models import Entity, EntityState
from hi.apps.entity.transient_models import VideoSnapshot, VideoStream
from hi.apps.security.enums import SecurityLevel
from hi.apps.sense.enums import CorrelationRole
from hi.apps.sense.models import Sensor, SensorHistory
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.transient_models import IntegrationKey

logging.disable( logging.CRITICAL )

T0 = datetime( 2026, 5, 20, 12, 0, 0, tzinfo = timezone.utc )

CLIP = AlertVisualType.CLIP
LIVE_VIEW = AlertVisualType.LIVE_VIEW
SNAPSHOT = AlertVisualType.SNAPSHOT


class _AlertDisplayTestBase( TestCase ):

    def setUp(self):
        self.key = IntegrationKey( integration_id = 'test', integration_name = 'camera.drive' )
        self.entity = Entity.objects.create(
            name = 'Drive',
            entity_type_str = str( EntityType.CAMERA ),
            integration_id = 'test',
            integration_name = 'camera',
            has_video_snapshot = True,
            video_snapshot_stream_fps = 1.0,
        )
        entity_state = EntityState.objects.create(
            entity = self.entity,
            entity_state_type_str = str( EntityStateType.OBJECT_PRESENCE ),
        )
        self.sensor = Sensor.objects.create(
            entity_state = entity_state,
            name = 'Drive Objects',
            integration_id = self.key.integration_id,
            integration_name = self.key.integration_name,
            provides_event_video_clip = True,
        )
        self.other_key = IntegrationKey( integration_id = 'test', integration_name = 'camera.yard' )
        self.other_sensor = Sensor.objects.create(
            entity_state = entity_state,
            name = 'Yard Objects',
            integration_id = self.other_key.integration_id,
            integration_name = self.other_key.integration_name,
            provides_event_video_clip = True,
        )
        self.latest_response_map = {}

        self.are_clips_ready = True
        self.connector = Mock()
        self.connector.get_sensor_response_video_stream.side_effect = self._get_stream
        self.connector.get_sensor_response_event_snapshot_url.side_effect = (
            lambda x : 'http://test/snapshot.jpg' )
        self.connector.get_entity_video_snapshot.return_value = VideoSnapshot(
            source_url = 'http://test/live.jpg',
        )
        gateway = Mock()
        gateway.get_connector.return_value = self.connector
        for target in [
                'hi.apps.console.sensor_response_video.IntegrationManager',
                'hi.apps.console.templatetags.video_tags.IntegrationManager',
        ]:
            patcher = patch( target )
            patcher.start().return_value.get_integration_gateway.return_value = gateway
            self.addCleanup( patcher.stop )
            continue

        patcher = patch(
            'hi.apps.sense.sensor_response_manager.SensorResponseManager'
            '.get_latest_sensor_response_map',
            side_effect = lambda integration_keys : {
                x: self.latest_response_map.get( x ) for x in integration_keys
            },
        )
        patcher.start()
        self.addCleanup( patcher.stop )

        patcher = patch( 'hi.apps.alert.alert_display.datetimeproxy.now' )
        self.mock_now = patcher.start()
        self.mock_now.return_value = T0 + timedelta( seconds = 10 )
        self.addCleanup( patcher.stop )
        return

    def _get_stream( self, sensor_response : SensorResponse ) -> VideoStream:
        if not self.are_clips_ready:
            return None
        return VideoStream(
            stream_type = VideoStreamType.MP4,
            source_url = f'http://test/{sensor_response.correlation_id}.mp4',
        )

    @property
    def latest_response(self):
        return self.latest_response_map.get( self.key )

    @latest_response.setter
    def latest_response( self, response ):
        self.latest_response_map[ self.key ] = response
        return

    def start( self,
               activity_id  : str,
               secs         : float  = 0,
               has_clip     : bool   = False,
               sensor       : Sensor = None ) -> SensorResponse:
        """Response that starts an activity, as an alarm would hold it, and
        as recorded in history."""
        sensor = sensor or self.sensor
        history = SensorHistory.objects.create(
            sensor = sensor,
            value = 'object_person',
            response_datetime = T0 + timedelta( seconds = secs ),
            has_event_video_clip = has_clip,
            has_event_video_snapshot = True,
            correlation_role_str = str( CorrelationRole.START ) if activity_id else None,
            correlation_id = activity_id,
        )
        response = SensorResponse.from_sensor_history( history )
        response.sensor = sensor
        self.latest_response_map[ sensor.integration_key ] = response
        return response

    def end( self,
             activity_id  : str,
             secs         : float,
             has_clip     : bool   = True,
             sensor       : Sensor = None ):
        sensor = sensor or self.sensor
        self.latest_response_map[ sensor.integration_key ] = SensorResponse.from_sensor_history(
            SensorHistory.objects.create(
                sensor = sensor,
                value = 'object_none',
                response_datetime = T0 + timedelta( seconds = secs ),
                has_event_video_clip = has_clip,
                correlation_role_str = str( CorrelationRole.END ),
                correlation_id = activity_id,
            ),
        )
        return

    def display( self, *sensor_responses ) -> AlertDisplay:
        """Of an alert with one alarm per response, in order of arrival."""
        return AlertDisplayBuilder( alert = self.alert( *sensor_responses )).build()

    def alert( self, *sensor_responses ) -> Alert:
        alarms = [
            Alarm(
                alarm_source = AlarmSource.EVENT,
                alarm_type = 'person',
                alarm_level = AlarmLevel.WARNING,
                title = 'Person',
                sensor_response_list = [ sensor_response ],
                security_level = SecurityLevel.LOW,
                alarm_lifetime_secs = 300,
                timestamp = sensor_response.timestamp,
            )
            for sensor_response in sensor_responses
        ]
        alert = Alert( first_alarm = alarms[ 0 ] )
        for alarm in alarms[ 1: ]:
            alert.upsert_alarm( alarm )
            continue
        return alert

    def visual_types( self, display : AlertDisplay ) -> List[ AlertVisualType ]:
        return [ x.visual_type for x in display.visuals ]


class TestVisualForStartWithoutClip( _AlertDisplayTestBase ):

    def test_live_view_while_ongoing(self):
        display = self.display( self.start( 'a' ))
        self.assertEqual( display.primary_visual.visual_type, LIVE_VIEW )
        self.assertEqual( display.primary_visual.entity, self.entity )

    def test_live_view_while_ongoing_at_a_later_state_of_same_activity(self):
        start = self.start( 'a' )
        self.start( 'a', secs = 4 )
        self.assertEqual( self.visual_types( self.display( start )), [ LIVE_VIEW ] )

    def test_activity_clip_once_ended(self):
        start = self.start( 'a' )
        self.end( 'a', 5 )
        visual = self.display( start ).primary_visual
        self.assertEqual( visual.visual_type, CLIP )
        self.assertEqual( visual.sensor_response.correlation_role, CorrelationRole.END )

    def test_clip_is_that_of_its_own_activity(self):
        start = self.start( 'a' )
        self.end( 'a', 5 )
        self.start( 'b', 60 )
        self.end( 'b', 65 )
        visual = self.display( start ).primary_visual
        self.assertEqual( visual.sensor_response.correlation_id, 'a' )

    def test_live_view_until_clip_is_ready_but_not_for_long(self):
        start = self.start( 'a' )
        self.end( 'a', 5 )
        self.are_clips_ready = False
        self.assertEqual( self.visual_types( self.display( start )), [ LIVE_VIEW ] )
        self.mock_now.return_value = T0 + timedelta( seconds = 600 )
        self.assertEqual( self.visual_types( self.display( start )), [ SNAPSHOT ] )

    def test_snapshot_when_ended_without_clip(self):
        start = self.start( 'a' )
        self.end( 'a', 5, has_clip = False )
        self.assertEqual( self.visual_types( self.display( start )), [ SNAPSHOT ] )

    def test_snapshot_when_end_was_never_recorded(self):
        start = self.start( 'a' )
        self.start( 'b', 60 )
        self.assertEqual( self.visual_types( self.display( start )), [ SNAPSHOT ] )
        self.latest_response_map.clear()
        self.assertEqual( self.visual_types( self.display( start )), [ SNAPSHOT ] )

    def test_snapshot_when_camera_has_no_live_view(self):
        start = self.start( 'a' )
        self.entity.has_video_snapshot = False
        self.entity.save()
        start.sensor = Sensor.objects.get( id = self.sensor.id )
        self.assertEqual( self.visual_types( self.display( start )), [ SNAPSHOT ] )


class TestVisualOtherwise( _AlertDisplayTestBase ):

    def test_own_clip_is_used_even_while_ongoing(self):
        start = self.start( 'a', has_clip = True )
        visual = self.display( start ).primary_visual
        self.assertEqual( visual.visual_type, CLIP )
        self.assertIs( visual.sensor_response, start )

    def test_unavailable_own_clip_falls_back_to_snapshot(self):
        self.are_clips_ready = False
        display = self.display( self.start( 'a', has_clip = True ))
        self.assertEqual( self.visual_types( display ), [ SNAPSHOT ] )

    def test_snapshot_without_correlation(self):
        response = self.start( None )
        self.assertEqual( self.visual_types( self.display( response )), [ SNAPSHOT ] )

    def test_nothing_without_media_or_sensor(self):
        response = self.start( 'a' )
        response.sensor = None
        response.has_event_video_snapshot = False
        display = self.display( response )
        self.assertEqual( display.visuals, [] )
        self.assertIsNone( display.primary_visual )


class TestMultipleAlarms( _AlertDisplayTestBase ):

    def _clip_responses( self, count : int ) -> List[ SensorResponse ]:
        return [ self.start( str( i ), secs = i, has_clip = True ) for i in range( count ) ]

    def test_newer_unrelated_alarm_does_not_hide_live_view(self):
        camera = self.start( 'a' )
        door = SensorResponse(
            integration_key = IntegrationKey( integration_id = 'test', integration_name = 'door' ),
            value = 'open',
            timestamp = T0 + timedelta( seconds = 3 ),
        )
        display = self.display( camera, door )
        self.assertEqual( self.visual_types( display ), [ LIVE_VIEW ] )
        self.assertFalse( display.is_primary_from_latest_alarm )

    def test_only_one_live_view(self):
        first = self.start( 'a' )
        second = self.start( 'b', 4, sensor = self.other_sensor )
        self.assertEqual( self.visual_types( self.display( first, second )), [ LIVE_VIEW, SNAPSHOT ] )

    def test_end_of_another_sensor_with_same_id_is_not_used(self):
        start = self.start( 'a' )
        self.end( 'a', 5, sensor = self.other_sensor )
        self.assertEqual( self.visual_types( self.display( start )), [ LIVE_VIEW ] )

    def test_same_id_on_two_sensors_is_two_activities(self):
        first = self.start( 'a' )
        self.end( 'a', 5 )
        second = self.start( 'a', 6, sensor = self.other_sensor )
        self.end( 'a', 9, sensor = self.other_sensor )
        self.assertEqual( self.visual_types( self.display( first, second )), [ CLIP, CLIP ] )

    def test_latest_snapshot_is_primary(self):
        first = self.start( None )
        latest = self.start( None, 60 )
        self.assertIs( self.display( first, latest ).primary_visual.sensor_response, latest )

    def test_live_view_with_earlier_clip_shows_the_clip_inline(self):
        first = self.start( 'a' )
        self.end( 'a', 5 )
        latest = self.start( 'b', 8 )
        display = self.display( first, latest )
        self.assertEqual( self.visual_types( display ), [ LIVE_VIEW, CLIP ] )
        self.assertEqual( display.primary_visual.visual_type, LIVE_VIEW )
        self.assertTrue( display.is_primary_from_latest_alarm )
        self.assertEqual( [ x.visual_type for x in display.secondary_clips ], [ CLIP ] )
        self.assertTrue( display.shows_visuals_inline )
        self.assertEqual( display.listed_clips, [] )

    def test_alarm_of_lost_activity_gets_no_live_view(self):
        first = self.start( 'a' )
        latest = self.start( 'b', 8 )
        self.assertEqual( self.visual_types( self.display( first, latest )), [ LIVE_VIEW, SNAPSHOT ] )

    def test_activity_of_several_alarms_is_shown_once(self):
        first = self.start( 'a' )
        second = self.start( 'a', 4 )
        self.assertEqual( self.visual_types( self.display( first, second )), [ LIVE_VIEW ] )
        self.end( 'a', 5 )
        self.assertEqual( self.visual_types( self.display( first, second )), [ CLIP ] )

    def test_sole_clip_of_earlier_alarm_is_primary(self):
        first = self.start( 'a', has_clip = True )
        latest = self.start( None, 60 )
        display = self.display( first, latest )
        self.assertIs( display.primary_visual.sensor_response, first )
        self.assertFalse( display.is_primary_from_latest_alarm )
        self.assertEqual( display.secondary_clips, [] )
        self.assertFalse( display.shows_visuals_inline )

    def test_few_clips_are_inline_and_many_are_listed(self):
        for count, is_inline, listed_count in [ ( 2, True, 0 ), ( 3, True, 0 ), ( 4, False, 4 ) ]:
            with self.subTest( count = count ):
                display = self.display( *self._clip_responses( count ))
                self.assertIsNone( display.primary_visual )
                self.assertEqual( display.shows_visuals_inline, is_inline )
                self.assertEqual( len( display.listed_clips ), listed_count )
            continue


class TestAlertDetailsTemplate( _AlertDisplayTestBase ):

    def render( self, *sensor_responses ) -> str:
        alert = self.alert( *sensor_responses )
        return render_to_string( 'alert/modals/alert_details.html', {
            'alert': alert,
            'alert_display': AlertDisplayBuilder( alert = alert ).build(),
            'USER_TIMEZONE': 'UTC',
        })

    def test_live_view_names_its_camera(self):
        content = self.render( self.start( 'a' ))
        self.assertIn( 'http://test/live.jpg', content )
        self.assertIn( 'Live View: Drive', content )
        self.assertNotIn( '<video', content )

    def test_live_view_and_inline_clip_each_appear_once(self):
        first = self.start( 'a' )
        self.end( 'a', 5 )
        content = self.render( first, self.start( 'b', 8 ))
        self.assertEqual( content.count( 'http://test/live.jpg' ), 1 )
        self.assertEqual( content.count( 'http://test/a.mp4' ), 1 )

    def test_listed_clips_are_named_by_number(self):
        responses = [ self.start( f'x{i}', secs = i, has_clip = True ) for i in range( 4 ) ]
        content = self.render( *responses )
        for i in range( 1, 5 ):
            self.assertIn( f'aria-label="Source {i}"', content )
            continue

    def test_clip_once_ended(self):
        start = self.start( 'a' )
        self.end( 'a', 5 )
        content = self.render( start )
        self.assertEqual( content.count( 'http://test/a.mp4' ), 1 )
        self.assertNotIn( 'http://test/live.jpg', content )

    def test_snapshot(self):
        content = self.render( self.start( None ))
        self.assertIn( 'http://test/snapshot.jpg', content )

    def test_inline_and_listed_clips_each_appear_once(self):
        for count in [ 2, 5 ]:
            with self.subTest( count = count ):
                responses = [
                    self.start( f'x{i}', secs = i, has_clip = True ) for i in range( count )
                ]
                content = self.render( *responses )
                for i in range( count ):
                    self.assertEqual( content.count( f'http://test/x{i}.mp4' ), 1 )
                    continue
            continue


class TestAlertDetailsView( _AlertDisplayTestBase ):

    def test_shows_the_alert_visual(self):
        alert = self.alert( self.start( 'a' ))
        with patch( 'hi.apps.alert.views.AlertDetailsView.alert_manager' ) as alert_manager:
            alert_manager.return_value.get_alert.return_value = alert
            response = self.client.get( reverse( 'alert_details', kwargs = { 'alert_id': alert.id } ))
        self.assertEqual( response.status_code, 200 )
        self.assertIn( b'http://test/live.jpg', response.content )
