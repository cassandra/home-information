import logging

from django.test import SimpleTestCase

from hi.services.frigate.enums import FrigateStreamRole
from hi.services.frigate.frigate_stream_roles import FrigateConfiguredStream, FrigateStreamRoles

logging.disable( logging.CRITICAL )

FULL_SIZE = FrigateStreamRole.FULL_SIZE
PREVIEW = FrigateStreamRole.PREVIEW


def _streams( *label_name_pairs ):
    return tuple( FrigateConfiguredStream( name = name, label = label ) for label, name in label_name_pairs )


class TestFrigateStreamRoles( SimpleTestCase ):

    def test_roles_from_labels_names_or_config_order(self):
        for configured_streams, expected_full_size, expected_preview, expected_guessed in [
                # Conventional labels, in either order.
                ( _streams( ( 'Main', 'cam_1' ), ( 'Sub', 'cam_2' ) ), 'cam_1', 'cam_2', set() ),
                ( _streams( ( 'Sub', 'cam_2' ), ( 'Main', 'cam_1' ) ), 'cam_1', 'cam_2', set() ),
                # Unknown labels; the name suffix decides.
                ( _streams( ( 'Low res', 'cam_sub' ), ( 'Full', 'cam' ) ), 'cam', 'cam_sub', set() ),
                ( _streams( ( 'x', 'cam_lq' ), ( 'y', 'cam_main' ) ), 'cam_main', 'cam_lq', set() ),
                # The label wins over a contradicting name.
                ( _streams( ( 'Main', 'cam_sub' ), ( 'Sub', 'cam_main' ) ), 'cam_sub', 'cam_main', set() ),
                # Nothing recognized: config order, a guess for both.
                ( _streams( ( 'A', 'cam_a' ), ( 'B', 'cam_b' ) ), 'cam_a', 'cam_b', { FULL_SIZE, PREVIEW } ),
                # One recognized, one left: no guess.
                ( _streams( ( 'A', 'cam_a' ), ( 'Sub', 'cam_s' ) ), 'cam_a', 'cam_s', set() ),
                # One recognized, several left: the other role is a guess.
                ( _streams( ( 'Wide', 'cam_w' ), ( 'Zoom', 'cam_z' ), ( 'Sub', 'cam_s' ) ),
                  'cam_w', 'cam_s', { FULL_SIZE } ),
                # One stream, labelled or not, plays in both roles.
                ( _streams( ( 'Sub', 'cam_s' ) ), 'cam_s', 'cam_s', set() ),
                ( ( FrigateConfiguredStream( name = 'cam' ), ), 'cam', 'cam', set() ),
        ]:
            with self.subTest( configured_streams = configured_streams ):
                stream_roles = FrigateStreamRoles.from_configured_streams( configured_streams )
                self.assertEqual( stream_roles.full_size_stream_name, expected_full_size )
                self.assertEqual( stream_roles.preview_stream_name, expected_preview )
                self.assertEqual( stream_roles.guessed_roles, expected_guessed )
            continue

    def test_kept_roles_are_fixed_and_others_avoid_their_streams(self):
        main_sub = _streams( ( 'Main', 'cam' ), ( 'Sub', 'cam_low' ) )
        for configured_streams, kept, expected_full_size, expected_preview in [
                # A kept swap: the open role skips the recognized stream already taken.
                ( main_sub, { PREVIEW: 'cam' }, 'cam_low', 'cam' ),
                ( main_sub, { FULL_SIZE: 'cam_low' }, 'cam_low', 'cam' ),
                # Unrecognized streams: the open role takes the one left.
                ( _streams( ( 'A', 'cam_a' ), ( 'C', 'cam_c' ) ), { PREVIEW: 'cam_a' }, 'cam_c', 'cam_a' ),
                # Nothing left: share the kept stream.
                ( _streams( ( 'A', 'cam_a' ) ), { FULL_SIZE: 'cam_a' }, 'cam_a', 'cam_a' ),
        ]:
            with self.subTest( kept = kept, configured_streams = configured_streams ):
                stream_roles = FrigateStreamRoles.from_configured_streams( configured_streams, kept )
                self.assertEqual( stream_roles.full_size_stream_name, expected_full_size )
                self.assertEqual( stream_roles.preview_stream_name, expected_preview )
                self.assertEqual( stream_roles.guessed_roles, set() )
            continue
