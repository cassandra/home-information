from dataclasses import dataclass, field
from typing import ClassVar, Dict, FrozenSet, List, Optional, Tuple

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

    Frigate's API reports no stream resolution, and the order of
    ``live.streams`` only says which stream Frigate's own UI plays by
    default, so ``from_configured_streams`` looks for a recognized label
    or stream name first and falls back to config order. Roles it had to
    take by position among several streams are ``guessed_roles``."""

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

    ROLE_BY_VIDEO_QUALITY : ClassVar[ Dict[ VideoQuality, FrigateStreamRole ] ] = {
        VideoQuality.FULL: FrigateStreamRole.FULL_SIZE,
        VideoQuality.REDUCED: FrigateStreamRole.PREVIEW,
    }

    full_size_stream_name  : str
    preview_stream_name    : str
    guessed_roles          : FrozenSet[ FrigateStreamRole ] = field( default = frozenset(), compare = False )

    @property
    def stream_name_by_role(self) -> Dict[ FrigateStreamRole, str ]:
        return {
            FrigateStreamRole.FULL_SIZE: self.full_size_stream_name,
            FrigateStreamRole.PREVIEW: self.preview_stream_name,
        }

    def stream_name_for_role( self, stream_role : FrigateStreamRole ) -> str:
        return self.stream_name_by_role[ stream_role ]

    def preferred_stream_names( self, video_quality : VideoQuality ) -> Tuple[ str, ... ]:
        """This quality's stream, then the other role's: the order to try
        them in when one is not restreamed."""
        stream_role = self.ROLE_BY_VIDEO_QUALITY[ video_quality ]
        return (
            self.stream_name_for_role( stream_role ),
            *[ stream_name for other_role, stream_name in self.stream_name_by_role.items()
               if other_role != stream_role ],
        )

    @classmethod
    def from_stream_name_by_role( cls,
                                  stream_name_by_role  : Dict[ FrigateStreamRole, str ],
                                  guessed_roles        : FrozenSet[ FrigateStreamRole ] = frozenset()
                                  ) -> 'FrigateStreamRoles':
        return cls(
            full_size_stream_name = stream_name_by_role[ FrigateStreamRole.FULL_SIZE ],
            preview_stream_name = stream_name_by_role[ FrigateStreamRole.PREVIEW ],
            guessed_roles = guessed_roles,
        )

    @classmethod
    def from_configured_streams( cls,
                                 configured_streams        : Tuple[ FrigateConfiguredStream, ... ],
                                 kept_stream_name_by_role  : Optional[ Dict[ FrigateStreamRole, str ]] = None
                                 ) -> 'FrigateStreamRoles':
        """Roles for a camera's streams. ``kept_stream_name_by_role`` fixes
        roles already decided (e.g., a user's choice); the others take an
        untaken stream with a recognized label or name, then untaken
        streams in config order (a guess when there were several to take
        from), then, with none left, the stream already playing."""
        stream_name_by_role = dict( kept_stream_name_by_role or {} )
        taken_names = set( stream_name_by_role.values() )

        for stream_role in FrigateStreamRole:
            if stream_role in stream_name_by_role:
                continue
            for configured_stream in configured_streams:
                if ( configured_stream.name not in taken_names
                     and cls.recognized_role( configured_stream ) == stream_role ):
                    stream_name_by_role[ stream_role ] = configured_stream.name
                    taken_names.add( configured_stream.name )
                    break
                continue
            continue

        open_roles = [ stream_role for stream_role in FrigateStreamRole
                       if stream_role not in stream_name_by_role ]
        untaken_names = [ configured_stream.name for configured_stream in configured_streams
                          if configured_stream.name not in taken_names ]
        guessed_roles = frozenset( open_roles ) if len( untaken_names ) > 1 else frozenset()
        for stream_role in open_roles:
            if untaken_names:
                stream_name_by_role[ stream_role ] = untaken_names.pop( 0 )
            else:
                stream_name_by_role[ stream_role ] = cls._any_stream_name(
                    configured_streams = configured_streams,
                    stream_name_by_role = stream_name_by_role,
                )
            continue
        return cls.from_stream_name_by_role(
            stream_name_by_role = stream_name_by_role,
            guessed_roles = guessed_roles,
        )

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

    @staticmethod
    def _any_stream_name( configured_streams   : Tuple[ FrigateConfiguredStream, ... ],
                          stream_name_by_role  : Dict[ FrigateStreamRole, str ] ) -> str:
        """No stream is left for this role, e.g., on a one-stream camera,
        so it shares one: another role's, else the first configured."""
        assigned_names : List[ str ] = list( stream_name_by_role.values() )
        if assigned_names:
            return assigned_names[ 0 ]
        return configured_streams[ 0 ].name
