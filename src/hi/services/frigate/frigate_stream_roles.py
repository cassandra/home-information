from dataclasses import dataclass
from typing import ClassVar, Dict, Optional, Tuple

from hi.apps.entity.enums import VideoQuality

from .enums import FrigateStreamRole


@dataclass( frozen = True )
class FrigateConfiguredStream:
    """One entry of a camera's ``live.streams``: the operator's free-text
    label and the go2rtc stream name. Frigate 0.15's single
    ``live.stream_name``, and the default stream named after the camera,
    have no label."""

    name   : str
    label  : Optional[ str ] = None


@dataclass( frozen = True )
class FrigateStreamRoles:
    """Which go2rtc stream a camera plays in full-size views and which in
    previews. A one-stream camera plays the same stream in both.

    Frigate lists the main stream first by convention, but nothing
    enforces it and its API reports no stream resolution, so
    ``from_configured_streams`` first looks for a recognized label or
    stream name and only then falls back to config order."""

    # Exact matches only: labels are free text and stream names are the
    # operator's own, so anything not listed here is left to config order.
    ROLE_BY_LABEL : ClassVar[ Dict[ str, FrigateStreamRole ] ] = {
        'Main': FrigateStreamRole.FULL_SIZE,
        'main': FrigateStreamRole.FULL_SIZE,
        'MAIN': FrigateStreamRole.FULL_SIZE,
        'HD': FrigateStreamRole.FULL_SIZE,
        'High': FrigateStreamRole.FULL_SIZE,
        'high': FrigateStreamRole.FULL_SIZE,
        'Clear': FrigateStreamRole.FULL_SIZE,
        'Record': FrigateStreamRole.FULL_SIZE,
        'record': FrigateStreamRole.FULL_SIZE,
        'Sub': FrigateStreamRole.PREVIEW,
        'sub': FrigateStreamRole.PREVIEW,
        'SUB': FrigateStreamRole.PREVIEW,
        'SD': FrigateStreamRole.PREVIEW,
        'Low': FrigateStreamRole.PREVIEW,
        'low': FrigateStreamRole.PREVIEW,
        'Fluent': FrigateStreamRole.PREVIEW,
        'Detect': FrigateStreamRole.PREVIEW,
        'detect': FrigateStreamRole.PREVIEW,
    }
    ROLE_BY_NAME_SUFFIX : ClassVar[ Dict[ str, FrigateStreamRole ] ] = {
        '_main': FrigateStreamRole.FULL_SIZE,
        '_hd': FrigateStreamRole.FULL_SIZE,
        '_high': FrigateStreamRole.FULL_SIZE,
        '_sub': FrigateStreamRole.PREVIEW,
        '_sd': FrigateStreamRole.PREVIEW,
        '_low': FrigateStreamRole.PREVIEW,
        '_lq': FrigateStreamRole.PREVIEW,
    }

    full_size_stream_name  : str
    preview_stream_name    : str

    def stream_name( self, video_quality : VideoQuality ) -> str:
        if video_quality == VideoQuality.REDUCED:
            return self.preview_stream_name
        return self.full_size_stream_name

    def stream_name_for_role( self, stream_role : FrigateStreamRole ) -> str:
        if stream_role == FrigateStreamRole.PREVIEW:
            return self.preview_stream_name
        return self.full_size_stream_name

    def preferred_stream_names( self, video_quality : VideoQuality ) -> Tuple[ str, ... ]:
        """This quality's stream, then the other role's: the order to try
        them in when one is not restreamed."""
        if video_quality == VideoQuality.REDUCED:
            return ( self.preview_stream_name, self.full_size_stream_name )
        return ( self.full_size_stream_name, self.preview_stream_name )

    @classmethod
    def from_config_order( cls, configured_streams : Tuple[ FrigateConfiguredStream, ... ] ) -> 'FrigateStreamRoles':
        """First-listed for full size, second (else first) for previews."""
        first_name = configured_streams[ 0 ].name
        second_name = configured_streams[ 1 ].name if len( configured_streams ) > 1 else first_name
        return cls( full_size_stream_name = first_name, preview_stream_name = second_name )

    @classmethod
    def from_configured_streams( cls,
                                 configured_streams : Tuple[ FrigateConfiguredStream, ... ] ) -> 'FrigateStreamRoles':
        """Roles from recognized labels and stream names; a role nothing
        identifies takes the first remaining stream, and config order
        decides when nothing is recognized."""
        full_size_name = cls._first_name_with_role( configured_streams, FrigateStreamRole.FULL_SIZE )
        preview_name = cls._first_name_with_role( configured_streams, FrigateStreamRole.PREVIEW )
        if ( full_size_name is None ) and ( preview_name is None ):
            return cls.from_config_order( configured_streams = configured_streams )
        if full_size_name is None:
            full_size_name = cls._first_name_other_than( configured_streams, preview_name )
        if preview_name is None:
            preview_name = cls._first_name_other_than( configured_streams, full_size_name )
        return cls( full_size_stream_name = full_size_name, preview_stream_name = preview_name )

    @classmethod
    def is_guessed( cls, configured_streams : Tuple[ FrigateConfiguredStream, ... ] ) -> bool:
        """True when there is a choice to make and nothing is recognized,
        so the roles come from config order alone."""
        if len( configured_streams ) < 2:
            return False
        return all( cls.recognized_role( configured_stream ) is None for configured_stream in configured_streams )

    @classmethod
    def recognized_role( cls, configured_stream : FrigateConfiguredStream ) -> Optional[ FrigateStreamRole ]:
        """The label decides when recognized, else the stream name's suffix."""
        role = cls.ROLE_BY_LABEL.get( configured_stream.label )
        if role is not None:
            return role
        for suffix, suffix_role in cls.ROLE_BY_NAME_SUFFIX.items():
            if configured_stream.name.endswith( suffix ):
                return suffix_role
            continue
        return None

    @classmethod
    def _first_name_with_role( cls,
                               configured_streams  : Tuple[ FrigateConfiguredStream, ... ],
                               role                : FrigateStreamRole ) -> Optional[ str ]:
        for configured_stream in configured_streams:
            if cls.recognized_role( configured_stream ) == role:
                return configured_stream.name
            continue
        return None

    @staticmethod
    def _first_name_other_than( configured_streams  : Tuple[ FrigateConfiguredStream, ... ],
                                stream_name         : str ) -> str:
        """A one-stream camera has no other, so it plays its only stream."""
        for configured_stream in configured_streams:
            if configured_stream.name != stream_name:
                return configured_stream.name
            continue
        return stream_name
