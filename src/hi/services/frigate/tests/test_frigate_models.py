from datetime import datetime, timezone
import logging

from django.test import SimpleTestCase

from hi.apps.entity.enums import VideoQuality

from hi.services.frigate.enums import FrigateLiveStreamStatus, FrigateObjectMotion, FrigateSeverity
from hi.services.frigate.frigate_models import (
    FrigateCamera,
    FrigateEvent,
    FrigateObjectTimeline,
    FrigateVersion,
)
from hi.services.frigate.frigate_stream_roles import FrigateConfiguredStream

logging.disable( logging.CRITICAL )


class TestFrigateEventFromApiDict( SimpleTestCase ):
    """``FrigateEvent.from_api_dict`` is the wire-to-model boundary
    where bad payloads need to surface with a useful error."""

    def test_parses_open_event(self):
        api_dict = {
            'id': '42',
            'camera': 'front_yard',
            'label': 'person',
            'start_time': 1747750800.0,
            'end_time': None,
            'top_score': None,
            'data': { 'top_score': 0.91, 'max_severity': 'alert' },
            'sub_label': None,
            'zones': [ 'driveway' ],
        }
        event = FrigateEvent.from_api_dict( api_dict )
        self.assertEqual( event.event_id, '42' )
        self.assertEqual( event.camera_name, 'front_yard' )
        self.assertEqual( event.object_class, 'person' )
        self.assertTrue( event.is_open )
        self.assertFalse( event.is_closed )
        self.assertEqual( event.score, 0.91 )
        self.assertEqual( event.zones, [ 'driveway' ] )

    def test_parses_closed_event(self):
        start_epoch = 1747750800.0
        end_epoch = start_epoch + 30
        api_dict = {
            'id': '42',
            'camera': 'front_yard',
            'label': 'car',
            'start_time': start_epoch,
            'end_time': end_epoch,
        }
        event = FrigateEvent.from_api_dict( api_dict )
        self.assertTrue( event.is_closed )
        self.assertFalse( event.is_open )
        self.assertEqual(
            event.start_datetime,
            datetime.fromtimestamp( start_epoch, tz = timezone.utc ),
        )
        self.assertEqual(
            event.end_datetime,
            datetime.fromtimestamp( end_epoch, tz = timezone.utc ),
        )

    def test_missing_required_field_raises(self):
        valid = { 'id': '42', 'camera': 'front_yard', 'label': 'person', 'start_time': 1.0 }
        for name, value in [ ( 'label', None ), ( 'start_time', None ), ( 'start_time', 'x' ) ]:
            with self.subTest( name = name, value = value ):
                api_dict = { **valid, name: value }
                if value is None:
                    del api_dict[ name ]
                with self.assertRaises( ValueError ):
                    FrigateEvent.from_api_dict( api_dict )
            continue
        with self.assertRaises( ValueError ):
            FrigateEvent.from_api_dict( { **valid, 'start_time': None } )

    def test_malformed_optional_fields_are_ignored(self):
        event = FrigateEvent.from_api_dict({
            'id': '42', 'camera': 'front_yard', 'label': 'person', 'start_time': 1.0,
            'data': [ 1 ], 'zones': [ 'porch', None ], 'sub_label': [ 'x' ],
        })
        self.assertIsNone( event.severity )
        self.assertIsNone( event.score )
        self.assertEqual( event.zones, [ 'porch' ] )
        self.assertIsNone( event.sub_label )
        event = FrigateEvent.from_api_dict({
            'id': '42', 'camera': 'front_yard', 'label': 'person', 'start_time': 1.0,
            'data': { 'max_severity': [ 'alert' ], 'top_score': '0.5x' },
        })
        self.assertIsNone( event.severity )
        self.assertIsNone( event.score )


class TestFrigateEventSeverity( SimpleTestCase ):

    def _event( self, **extra ) -> FrigateEvent:
        return FrigateEvent.from_api_dict({
            'id': '42', 'camera': 'front_yard', 'label': 'person',
            'start_time': 1747750800.0,
            **extra,
        })

    def test_alert_and_detection_are_distinguished(self):
        alert = self._event( data = { 'max_severity': 'alert' } )
        detection = self._event( data = { 'max_severity': 'detection' } )
        self.assertTrue( alert.is_alert )
        self.assertEqual( detection.severity, FrigateSeverity.DETECTION )
        self.assertFalse( detection.is_alert )

    def test_no_verdict_is_not_an_alert(self):
        """Objects outside every zone (null), manual events (absent) and
        values unknown to HI must never be treated as alerts."""
        for extra in [
                { 'data': { 'max_severity': None } },
                { 'data': { 'max_severity': 'unknown' } },
                { 'data': {} },
                { 'data': None },
                {},
        ]:
            with self.subTest( extra = extra ):
                event = self._event( **extra )
                self.assertIsNone( event.severity )
                self.assertFalse( event.is_alert )
            continue

    def test_score_comes_from_data(self):
        event = self._event( top_score = None, data = { 'top_score': 0.87 } )
        self.assertEqual( event.score, 0.87 )


class TestFrigateObjectTimelineMotion( SimpleTestCase ):

    def _motion( self, *class_types ) -> FrigateObjectMotion:
        return FrigateObjectTimeline.from_api_list([
            { 'timestamp': float( index ), 'class_type': class_type }
            for index, class_type in enumerate( class_types )
        ]).motion

    def test_unknown_without_motion_entries(self):
        for class_types in [ [], [ 'visible' ], [ 'visible', 'entered_zone' ] ]:
            with self.subTest( class_types = class_types ):
                self.assertIsNone( self._motion( *class_types ))
            continue

    def test_latest_motion_entry_wins(self):
        self.assertEqual(
            self._motion( 'visible', 'stationary' ),
            FrigateObjectMotion.STATIONARY,
        )
        self.assertEqual(
            self._motion( 'visible', 'stationary', 'active' ),
            FrigateObjectMotion.MOVING,
        )

    def test_entries_unrelated_to_motion_do_not_change_it(self):
        self.assertEqual(
            self._motion( 'visible', 'stationary', 'attribute', 'gone' ),
            FrigateObjectMotion.STATIONARY,
        )

    def test_order_is_by_timestamp(self):
        timeline = FrigateObjectTimeline.from_api_list([
            { 'timestamp': 20.0, 'class_type': 'active' },
            { 'timestamp': 10.0, 'class_type': 'stationary' },
        ])
        self.assertEqual( timeline.motion, FrigateObjectMotion.MOVING )

    def test_malformed_entry_is_skipped(self):
        timeline = FrigateObjectTimeline.from_api_list([
            { 'timestamp': 10.0, 'class_type': 'stationary' },
            { 'class_type': 'active' },
            { 'timestamp': None, 'class_type': 'active' },
            { 'timestamp': 20.0, 'class_type': [ 'active' ] },
            'active',
        ])
        self.assertEqual( timeline.motion, FrigateObjectMotion.STATIONARY )


class TestFrigateCamera( SimpleTestCase ):

    def test_records_unless_disabled(self):
        for config, expected in [
                ( { 'record': { 'enabled': False } }, False ),
                ( { 'record': { 'enabled': True } }, True ),
                ( {}, True ),
                ( { 'record': True }, True ),
                ( None, True ),
                ( [], True ),
        ]:
            with self.subTest( config = config ):
                camera = FrigateCamera.from_api_dict( { 'name': 'drive', 'config': config } )
                self.assertEqual( camera.is_recording, expected )
            continue

    def test_configured_stream_names_in_config_order(self):
        """Every configured name is restreamed here, so the result is
        exactly what the config parses to."""
        all_names = [ 'drive', 'drive_main', 'drive_sub' ]
        for config, expected in [
                ( { 'live': { 'streams': { 'Main': 'drive_main', 'Sub': 'drive_sub' } } },
                  ( 'drive_main', 'drive_sub' ) ),
                ( { 'live': { 'streams': { 'Sub': 'drive_sub', 'Main': 'drive_main' } } },
                  ( 'drive_sub', 'drive_main' ) ),
                ( { 'live': { 'streams': { 'Main': '', 'Sub': 'drive_sub', 'Bad': 7 } } },
                  ( 'drive_sub', ) ),
                ( { 'live': { 'streams': {} } }, ( 'drive', ) ),
                ( { 'live': { 'streams': [ 'drive_main' ] } }, ( 'drive', ) ),
                ( { 'live': { 'stream_name': 'drive_main' } }, ( 'drive_main', ) ),  # 0.15
                ( { 'live': { 'stream_name': '' } }, ( 'drive', ) ),
                ( { 'live': None }, ( 'drive', ) ),
                ( {}, ( 'drive', ) ),
                ( None, ( 'drive', ) ),
        ]:
            with self.subTest( config = config ):
                camera = FrigateCamera.from_api_dict( {
                    'name': 'drive',
                    'config': config,
                    'go2rtc_stream_names': all_names,
                } )
                self.assertEqual( camera.restreamed_stream_names, expected )
            continue

    def test_configured_streams_keep_their_labels(self):
        for config, expected in [
                ( { 'live': { 'streams': { 'Main': 'drive_main', 'Sub': 'drive_sub' } } },
                  ( FrigateConfiguredStream( name = 'drive_main', label = 'Main' ),
                    FrigateConfiguredStream( name = 'drive_sub', label = 'Sub' ) ) ),
                ( { 'live': { 'stream_name': 'drive_main' } },
                  ( FrigateConfiguredStream( name = 'drive_main' ), ) ),
                ( {}, ( FrigateConfiguredStream( name = 'drive' ), ) ),
        ]:
            with self.subTest( config = config ):
                camera = FrigateCamera.from_api_dict( { 'name': 'drive', 'config': config } )
                self.assertEqual( camera.configured_streams, expected )
            continue

    def test_display_name_prefers_friendly_name(self):
        for config, expected in [
                ( { 'friendly_name': 'Driveway' }, 'Driveway' ),
                ( { 'friendly_name': '' }, 'drive' ),
                ( {}, 'drive' ),
        ]:
            with self.subTest( config = config ):
                camera = FrigateCamera.from_api_dict( { 'name': 'drive', 'config': config } )
                self.assertEqual( camera.display_name, expected )
            continue

    def test_live_stream_name_by_restreamed_streams(self):
        live_config = { 'live': { 'streams': { 'Main': 'drive_main', 'Sub': 'drive_sub' } } }
        for config, go2rtc_stream_names, expected_full, expected_reduced in [
                ( live_config, [ 'drive_main', 'drive_sub' ], 'drive_main', 'drive_sub' ),
                ( live_config, [ 'drive_main' ], 'drive_main', 'drive_main' ),
                ( live_config, [ 'drive_sub' ], 'drive_sub', 'drive_sub' ),
                ( live_config, [ 'other' ], None, None ),
                ( {}, [ 'drive' ], 'drive', 'drive' ),
                ( {}, [], None, None ),
                ( {}, None, None, None ),
        ]:
            with self.subTest( config = config, go2rtc_stream_names = go2rtc_stream_names ):
                camera = FrigateCamera.from_api_dict( {
                    'name': 'drive',
                    'config': config,
                    'go2rtc_stream_names': go2rtc_stream_names,
                } )
                stream_roles = camera.recognized_stream_roles
                self.assertEqual( camera.live_stream_name( VideoQuality.FULL, stream_roles ), expected_full )
                self.assertEqual( camera.live_stream_name( VideoQuality.REDUCED, stream_roles ), expected_reduced )
                self.assertEqual( camera.has_live_stream, expected_full is not None )
            continue

    def test_live_stream_name_falls_back_past_both_roles(self):
        """A third stream still plays when neither role's stream is
        restreamed."""
        camera = FrigateCamera.from_api_dict( {
            'name': 'drive',
            'config': { 'live': { 'streams': { 'Main': 'drive', 'Sub': 'drive_sub', 'Wide': 'drive_wide' } } },
            'go2rtc_stream_names': [ 'drive_wide' ],
        } )
        stream_roles = camera.recognized_stream_roles
        self.assertEqual( camera.live_stream_name( VideoQuality.FULL, stream_roles ), 'drive_wide' )
        self.assertEqual( camera.live_stream_name( VideoQuality.REDUCED, stream_roles ), 'drive_wide' )

    def test_live_stream_status_by_restreamed_streams(self):
        two_streams = { 'live': { 'streams': { 'Main': 'drive', 'Sub': 'drive_sub' } } }
        swapped = { 'live': { 'streams': { 'Sub': 'drive_sub', 'Main': 'drive' } } }
        for config, go2rtc_stream_names, expected in [
                ( two_streams, [ 'drive', 'drive_sub' ], FrigateLiveStreamStatus.OK ),
                ( two_streams, [ 'drive' ], FrigateLiveStreamStatus.OK ),
                ( {}, [ 'drive' ], FrigateLiveStreamStatus.OK ),
                ( two_streams, [ 'drive_sub' ], FrigateLiveStreamStatus.FULL_SIZE_NOT_RESTREAMED ),
                ( swapped, [ 'drive' ], FrigateLiveStreamStatus.OK ),
                ( swapped, [ 'drive_sub' ], FrigateLiveStreamStatus.FULL_SIZE_NOT_RESTREAMED ),
                ( two_streams, [], FrigateLiveStreamStatus.NONE_RESTREAMED ),
                ( {}, [], FrigateLiveStreamStatus.NONE_RESTREAMED ),
        ]:
            with self.subTest( config = config, go2rtc_stream_names = go2rtc_stream_names ):
                camera = FrigateCamera.from_api_dict( {
                    'name': 'drive',
                    'config': config,
                    'go2rtc_stream_names': go2rtc_stream_names,
                } )
                self.assertEqual( camera.live_stream_status( camera.recognized_stream_roles ), expected )
            continue

    def test_qualified_name_adds_technical_name_when_different(self):
        for config, expected in [
                ( { 'friendly_name': 'Driveway' }, 'Driveway (drive)' ),
                ( { 'friendly_name': 'drive' }, 'drive' ),
                ( {}, 'drive' ),
        ]:
            with self.subTest( config = config ):
                camera = FrigateCamera.from_api_dict( { 'name': 'drive', 'config': config } )
                self.assertEqual( camera.qualified_name, expected )
            continue

    def test_name_is_required(self):
        for api_dict in [ {}, { 'name': None }, { 'name': '' }, [] ]:
            with self.subTest( api_dict = api_dict ):
                with self.assertRaises( ValueError ):
                    FrigateCamera.from_api_dict( api_dict )
            continue


class TestFrigateVersion( SimpleTestCase ):

    def test_support_boundary(self):
        for version_str, expected in [
                ( '0.14.1-f4f3cfa', False ),
                ( '0.15.0', True ),
                ( '0.18.2-cfa08c5', True ),
                ( '1.0.0', True ),
        ]:
            with self.subTest( version_str = version_str ):
                version = FrigateVersion.from_string( version_str )
                self.assertEqual( version.is_supported, expected )
            continue

    def test_unrecognized_version_raises(self):
        with self.assertRaises( ValueError ):
            FrigateVersion.from_string( 'dev' )
