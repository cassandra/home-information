"""Live-stream setups a simulated Frigate camera can report in
``/api/config``: which go2rtc stream names its ``live.streams`` lists,
in what order, and which of them go2rtc restreams. Each setup exercises
one way HI chooses a stream or reports a missing one.

A camera's streams are ``<camera_name>`` (labelled "Main") and
``<camera_name>_sub`` (labelled "Sub"), which HI recognizes, or
``<camera_name>_a`` (labelled "A") and ``<camera_name>_b`` (labelled
"B"), which it does not. The simulator cannot serve
either stream (no WebSockets), so a restreamed stream makes HI show
Reconnecting, then Snapshot.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass( frozen = True )
class FrigateStreamSetup:

    label               : str
    listed_streams      : Tuple[ str, ... ]  # live.streams labels, in config order; empty: no live.streams
    restreamed_streams  : Tuple[ str, ... ]  # labels whose stream go2rtc restreams

    MAIN_LABEL  = 'Main'
    SUB_LABEL   = 'Sub'
    A_LABEL     = 'A'
    B_LABEL     = 'B'

    STREAM_NAME_SUFFIX_BY_LABEL = {
        MAIN_LABEL : '',
        SUB_LABEL  : '_sub',
        A_LABEL    : '_a',
        B_LABEL    : '_b',
    }

    @classmethod
    def stream_name( cls, camera_name : str, label : str ) -> str:
        return f'{camera_name}{cls.STREAM_NAME_SUFFIX_BY_LABEL[ label ]}'

    def live_streams( self, camera_name : str ) -> Optional[ Dict[ str, str ] ]:
        """``live.streams`` (label -> go2rtc stream name, in config
        order), or None for a camera without one, which Frigate plays
        from the stream named after the camera."""
        if not self.listed_streams:
            return None
        return {
            label: self.stream_name( camera_name = camera_name, label = label )
            for label in self.listed_streams
        }

    def restreamed_stream_names( self, camera_name : str ) -> List[ str ]:
        return [
            self.stream_name( camera_name = camera_name, label = label )
            for label in self.restreamed_streams
        ]


MAIN = FrigateStreamSetup.MAIN_LABEL
SUB = FrigateStreamSetup.SUB_LABEL
A = FrigateStreamSetup.A_LABEL
B = FrigateStreamSetup.B_LABEL

DEFAULT_STREAM_SETUP_ID = 'two_streams'

STREAM_SETUP_BY_ID : Dict[ str, FrigateStreamSetup ] = {
    DEFAULT_STREAM_SETUP_ID: FrigateStreamSetup(
        label = 'Two streams',
        listed_streams = ( MAIN, SUB ),
        restreamed_streams = ( MAIN, SUB ),
    ),
    'two_streams_swapped': FrigateStreamSetup(
        label = 'Two streams, sub listed first',
        listed_streams = ( SUB, MAIN ),
        restreamed_streams = ( MAIN, SUB ),
    ),
    'two_streams_unrecognized': FrigateStreamSetup(
        label = 'Two streams, unrecognized labels and names',
        listed_streams = ( A, B ),
        restreamed_streams = ( A, B ),
    ),
    'first_only_restreamed': FrigateStreamSetup(
        label = 'Two streams, only the first restreamed',
        listed_streams = ( MAIN, SUB ),
        restreamed_streams = ( MAIN, ),
    ),
    'second_only_restreamed': FrigateStreamSetup(
        label = 'Two streams, only the second restreamed',
        listed_streams = ( MAIN, SUB ),
        restreamed_streams = ( SUB, ),
    ),
    'none_restreamed': FrigateStreamSetup(
        label = 'Two streams, none restreamed',
        listed_streams = ( MAIN, SUB ),
        restreamed_streams = (),
    ),
    'single_stream': FrigateStreamSetup(
        label = 'One stream, named after the camera',
        listed_streams = (),
        restreamed_streams = ( MAIN, ),
    ),
    'snapshot_only': FrigateStreamSetup(
        label = 'No live stream (snapshots only)',
        listed_streams = (),
        restreamed_streams = (),
    ),
}

STREAM_SETUP_CHOICES : List[ Tuple[ str, str ] ] = [
    ( setup_id, setup.label ) for setup_id, setup in STREAM_SETUP_BY_ID.items()
]


def get_stream_setup( setup_id : str ) -> FrigateStreamSetup:
    """The setup for a stored id; the default for an unknown one."""
    return STREAM_SETUP_BY_ID.get( setup_id, STREAM_SETUP_BY_ID[ DEFAULT_STREAM_SETUP_ID ] )
