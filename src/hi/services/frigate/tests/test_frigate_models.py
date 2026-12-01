import logging

from django.test import SimpleTestCase

from hi.services.frigate.enums import FrigateObjectMotion, FrigateSeverity
from hi.services.frigate.frigate_models import (
    FrigateCamera,
    FrigateEvent,
    FrigateObjectTimeline,
    FrigateVersion,
)

logging.disable( logging.CRITICAL )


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

    def test_moving_until_stationary_entry(self):
        for class_types in [ [], [ 'visible' ], [ 'visible', 'entered_zone' ] ]:
            with self.subTest( class_types = class_types ):
                self.assertEqual( self._motion( *class_types ), FrigateObjectMotion.MOVING )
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
        ])
        self.assertEqual( timeline.motion, FrigateObjectMotion.STATIONARY )


class TestFrigateCamera( SimpleTestCase ):

    def test_cutoff_from_config(self):
        camera = FrigateCamera.from_api_dict({
            'name': 'drive',
            'config': { 'review': { 'alerts': { 'cutoff_time': 25 } } },
        })
        self.assertEqual( camera.alert_cutoff_secs, 25 )

    def test_cutoff_defaults_when_config_lacks_it(self):
        for config in [ None, {}, { 'review': None }, { 'review': { 'alerts': {} } } ]:
            with self.subTest( config = config ):
                camera = FrigateCamera.from_api_dict({ 'name': 'drive', 'config': config })
                self.assertEqual( camera.alert_cutoff_secs, 40 )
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
