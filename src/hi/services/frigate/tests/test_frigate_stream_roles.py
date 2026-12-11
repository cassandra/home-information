import logging

from django.test import SimpleTestCase

from hi.apps.entity.enums import VideoQuality

from hi.services.frigate.frigate_stream_roles import FrigateConfiguredStream, FrigateStreamRoles

logging.disable( logging.CRITICAL )


def _streams( *label_name_pairs ):
    return tuple( FrigateConfiguredStream( name = name, label = label ) for label, name in label_name_pairs )


class TestFrigateStreamRoles( SimpleTestCase ):

    def test_roles_from_labels_names_or_config_order(self):
        for configured_streams, expected_full_size, expected_preview in [
                # Conventional labels, in either order.
                ( _streams( ( 'Main', 'cam' ), ( 'Sub', 'cam_2' ) ), 'cam', 'cam_2' ),
                ( _streams( ( 'Sub', 'cam_2' ), ( 'Main', 'cam' ) ), 'cam', 'cam_2' ),
                # Unknown labels; the name suffix decides.
                ( _streams( ( 'Low res', 'cam_sub' ), ( 'Full', 'cam' ) ), 'cam', 'cam_sub' ),
                ( _streams( ( 'x', 'cam_lq' ), ( 'y', 'cam_main' ) ), 'cam_main', 'cam_lq' ),
                # The label wins over a contradicting name.
                ( _streams( ( 'Main', 'cam_sub' ), ( 'Sub', 'cam_main' ) ), 'cam_sub', 'cam_main' ),
                # Nothing recognized: config order.
                ( _streams( ( 'A', 'cam_a' ), ( 'B', 'cam_b' ) ), 'cam_a', 'cam_b' ),
                # One stream, labelled or not, plays in both roles.
                ( _streams( ( 'Sub', 'cam_sub' ) ), 'cam_sub', 'cam_sub' ),
                ( ( FrigateConfiguredStream( name = 'cam' ), ), 'cam', 'cam' ),
                # Three streams: unrecognized ones fill only what is missing.
                ( _streams( ( 'Wide', 'cam_w' ), ( 'Sub', 'cam_sub' ), ( 'Main', 'cam' ) ), 'cam', 'cam_sub' ),
                ( _streams( ( 'Wide', 'cam_w' ), ( 'Zoom', 'cam_z' ), ( 'Sub', 'cam_sub' ) ), 'cam_w', 'cam_sub' ),
        ]:
            with self.subTest( configured_streams = configured_streams ):
                stream_roles = FrigateStreamRoles.from_configured_streams( configured_streams )
                self.assertEqual( stream_roles.full_size_stream_name, expected_full_size )
                self.assertEqual( stream_roles.preview_stream_name, expected_preview )
            continue

    def test_guessed_only_when_nothing_recognized_among_several(self):
        for configured_streams, expected in [
                ( _streams( ( 'A', 'cam_a' ), ( 'B', 'cam_b' ) ), True ),
                ( _streams( ( 'A', 'cam_a' ), ( 'B', 'cam_sub' ) ), False ),
                ( _streams( ( 'Sub', 'cam_2' ), ( 'Main', 'cam' ) ), False ),
                ( _streams( ( 'A', 'cam_a' ) ), False ),
        ]:
            with self.subTest( configured_streams = configured_streams ):
                self.assertEqual( FrigateStreamRoles.is_guessed( configured_streams ), expected )
            continue

    def test_preferred_stream_names_put_quality_first(self):
        stream_roles = FrigateStreamRoles( full_size_stream_name = 'cam', preview_stream_name = 'cam_sub' )
        self.assertEqual( stream_roles.preferred_stream_names( VideoQuality.FULL ), ( 'cam', 'cam_sub' ))
        self.assertEqual( stream_roles.preferred_stream_names( VideoQuality.REDUCED ), ( 'cam_sub', 'cam' ))
