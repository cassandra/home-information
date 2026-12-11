from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import re
from typing import Any, ClassVar, Dict, List, Optional, Tuple

from hi.apps.entity.enums import VideoQuality

from .constants import FrigateApi, FrigateCameraDictKeys
from .enums import FrigateObjectMotion, FrigateSeverity
from .frigate_converter import FrigateConverter

logger = logging.getLogger(__name__)


def epoch_to_datetime( epoch_secs : float ) -> datetime:
    """Frigate's epoch-seconds timestamps as TZ-aware (UTC) datetimes."""
    return datetime.fromtimestamp( float( epoch_secs ), tz = timezone.utc )


@dataclass
class FrigateEvent:
    """HI-side wrapper for a single Frigate ``/api/events`` record, which
    describes one tracked object from first detection until it is gone."""

    SEVERITY_BY_WIRE_VALUE : ClassVar[ Dict[ str, FrigateSeverity ] ] = {
        FrigateApi.SEVERITY_ALERT: FrigateSeverity.ALERT,
        FrigateApi.SEVERITY_DETECTION: FrigateSeverity.DETECTION,
    }

    event_id        : str
    camera_name     : str
    object_class    : str
    start_datetime  : datetime
    end_datetime    : Optional[ datetime ] = None
    score           : Optional[ float ]    = None
    sub_label       : Optional[ str ]      = None
    zones           : Optional[ List[ str ] ] = None
    has_snapshot    : bool                 = True
    severity        : Optional[ FrigateSeverity ] = None

    @property
    def is_alert(self) -> bool:
        return bool( self.severity == FrigateSeverity.ALERT )

    @property
    def is_open(self) -> bool:
        return self.end_datetime is None

    @property
    def is_closed(self) -> bool:
        return self.end_datetime is not None

    @classmethod
    def from_api_dict( cls, api_dict : Dict[ str, Any ] ) -> 'FrigateEvent':
        """Parse one entry of the ``/api/events`` JSON array. Raises
        ``ValueError`` if a required field is missing or malformed; a
        malformed optional field is ignored."""
        try:
            event_id = str( api_dict[ 'id' ] )
            camera_name = str( api_dict[ 'camera' ] )
            object_class = str( api_dict[ 'label' ] )
            start_datetime = epoch_to_datetime( api_dict[ 'start_time' ] )
            end_epoch = api_dict.get( 'end_time' )
            end_datetime = epoch_to_datetime( end_epoch ) if end_epoch is not None else None
        except ( KeyError, TypeError, ValueError, AttributeError ) as e:
            raise ValueError( f'Frigate event payload is malformed: {e!r}' ) from e

        data = api_dict.get( FrigateApi.DATA_FIELD )
        if not isinstance( data, dict ):
            data = {}
        severity_value = data.get( FrigateApi.MAX_SEVERITY_FIELD )
        zones = api_dict.get( 'zones' )
        sub_label = api_dict.get( 'sub_label' )
        return cls(
            event_id = event_id,
            camera_name = camera_name,
            object_class = object_class,
            start_datetime = start_datetime,
            end_datetime = end_datetime,
            score = cls._to_float( data.get( FrigateApi.TOP_SCORE_FIELD )),
            sub_label = sub_label if isinstance( sub_label, str ) else None,
            zones = [ x for x in zones if isinstance( x, str ) ] if isinstance( zones, list ) else None,
            has_snapshot = bool( api_dict.get( 'has_snapshot', True )),
            severity = (
                cls.SEVERITY_BY_WIRE_VALUE.get( severity_value )
                if isinstance( severity_value, str ) else None
            ),
        )

    @staticmethod
    def _to_float( value : Any ) -> Optional[ float ]:
        try:
            return float( value )
        except ( TypeError, ValueError ):
            return None


@dataclass
class FrigateTimelineEntry:
    """One entry of a tracked object's timeline. ``motion`` is set only for
    entries that record the object coming to rest or moving again; entries
    for zones, attributes and so on say nothing about motion."""

    MOTION_BY_CLASS_TYPE : ClassVar[ Dict[ str, FrigateObjectMotion ] ] = {
        FrigateApi.CLASS_TYPE_ACTIVE: FrigateObjectMotion.MOVING,
        FrigateApi.CLASS_TYPE_STATIONARY: FrigateObjectMotion.STATIONARY,
    }

    timestamp  : datetime
    motion     : Optional[ FrigateObjectMotion ] = None

    @classmethod
    def from_api_dict( cls, api_dict : Dict[ str, Any ] ) -> 'FrigateTimelineEntry':
        try:
            timestamp = epoch_to_datetime( api_dict[ FrigateApi.TIMESTAMP_FIELD ] )
            class_type = api_dict[ FrigateApi.CLASS_TYPE_FIELD ]
            motion = cls.MOTION_BY_CLASS_TYPE.get( class_type )
        except ( KeyError, TypeError, ValueError ) as e:
            raise ValueError( f'Frigate timeline entry is malformed: {e!r}' ) from e
        return cls( timestamp = timestamp, motion = motion )


@dataclass
class FrigateObjectTimeline:
    """A tracked object's timeline, oldest entry first."""

    entries  : List[ FrigateTimelineEntry ]

    @classmethod
    def from_api_list( cls, api_list : List[ Dict[ str, Any ] ] ) -> 'FrigateObjectTimeline':
        entries = []
        for api_dict in api_list:
            if not isinstance( api_dict, dict ):
                logger.warning( f'Skipping malformed Frigate timeline entry: {api_dict!r}' )
                continue
            try:
                entries.append( FrigateTimelineEntry.from_api_dict( api_dict ) )
            except ValueError as e:
                logger.warning( f'Skipping malformed Frigate timeline entry: {e}' )
            continue
        entries.sort( key = lambda entry : entry.timestamp )
        return cls( entries = entries )

    @property
    def motion(self) -> Optional[ FrigateObjectMotion ]:
        """The object's latest recorded motion; None if none is recorded.
        An object starts out moving and Frigate records only changes, but it
        writes entries late and eventually discards them, so no record does
        not by itself mean moving."""
        for entry in reversed( self.entries ):
            if entry.motion is not None:
                return entry.motion
            continue
        return None

    @property
    def latest_resumed_datetime(self) -> Optional[ datetime ]:
        """When the object last began moving again after being stationary."""
        return self._latest_datetime( FrigateObjectMotion.MOVING )

    @property
    def latest_stopped_datetime(self) -> Optional[ datetime ]:
        return self._latest_datetime( FrigateObjectMotion.STATIONARY )

    @property
    def latest_entry_datetime(self) -> Optional[ datetime ]:
        return self.entries[ -1 ].timestamp if self.entries else None

    def _latest_datetime( self, motion : FrigateObjectMotion ) -> Optional[ datetime ]:
        for entry in reversed( self.entries ):
            if entry.motion == motion:
                return entry.timestamp
            continue
        return None


@dataclass( frozen = True )
class FrigateMovingObject:
    """An alert object seen moving in the current poll."""

    event               : FrigateEvent
    moving_since        : datetime      # When this spell of movement began

    @property
    def event_id(self) -> str:
        return self.event.event_id

    @property
    def value(self) -> str:
        """Canonical ``OBJECT_PRESENCE`` value."""
        return FrigateConverter.to_canonical_object_class(
            raw_class = self.event.object_class,
        )


@dataclass( frozen = True )
class FrigateCamera:
    """A Frigate camera and the go2rtc streams HI can play for it.
    ``configured_stream_names`` are the camera's live stream names in
    config order; ``restreamed_stream_names`` are those go2rtc
    restreams, which are the only ones that can play."""

    name                     : str
    configured_stream_names  : Tuple[ str, ... ] = ()
    restreamed_stream_names  : Tuple[ str, ... ] = ()
    friendly_name            : Optional[ str ] = None
    is_recording             : bool = True

    @property
    def display_name(self) -> str:
        """The operator's label for the camera, else its technical
        (snake_case) name."""
        return self.friendly_name or self.name

    @property
    def qualified_name(self) -> str:
        """The operator's label with the technical name that keys the
        camera in Frigate's config, e.g., "Front (front)"."""
        if self.friendly_name and ( self.friendly_name != self.name ):
            return f'{self.friendly_name} ({self.name})'
        return self.name

    @property
    def has_live_stream(self) -> bool:
        return bool( self.restreamed_stream_names )

    def live_stream_warning(self) -> Optional[ str ]:
        """Why the camera has no live video, or why full-size views will
        not play the stream listed first, for the sync result. None when
        the first-listed stream is restreamed. Streams are named by their
        position in ``live.streams``, never as main or sub: config order
        is all HI knows (see ``live_stream_name``)."""
        if not self.restreamed_stream_names:
            stream_names = ', '.join( f"'{stream_name}'" for stream_name in self.configured_stream_names )
            return (
                f'{self.qualified_name}: none of its live streams ({stream_names})'
                ' is restreamed by go2rtc. Live view will use snapshots.'
            )
        first_stream_name = self.configured_stream_names[ 0 ]
        if first_stream_name not in self.restreamed_stream_names:
            return (
                f"{self.qualified_name}: '{first_stream_name}', listed first in live.streams,"
                ' is not restreamed by go2rtc. Full-size views will play'
                f" '{self.restreamed_stream_names[ 0 ]}' instead."
            )
        return None

    def live_stream_name( self, video_quality : VideoQuality ) -> Optional[ str ]:
        """The go2rtc stream to play: the first restreamed one for
        ``FULL``, the second (else the first) for ``REDUCED``. None when
        nothing is restreamed.

        Config order is the only signal of which stream is which. Frigate
        lists the main stream first by convention ("Main"/"Sub" labels
        are free text), its UI relies on the same order, and its API
        reports no stream resolution. Inferring roles from
        ``ffmpeg.inputs`` RTSP paths would be fragile, so HI does not."""
        if not self.restreamed_stream_names:
            return None
        if ( video_quality == VideoQuality.REDUCED ) and ( len( self.restreamed_stream_names ) > 1 ):
            return self.restreamed_stream_names[ 1 ]
        return self.restreamed_stream_names[ 0 ]

    @classmethod
    def default_stream_name( cls, camera_name : str ) -> str:
        """Without a ``live.streams`` mapping, Frigate plays the go2rtc
        stream named after the camera."""
        return camera_name

    @classmethod
    def from_api_dict( cls, api_dict : Dict[ str, Any ] ) -> 'FrigateCamera':
        """Parse one entry of ``FrigateClient.get_cameras()``. Raises
        ``ValueError`` without a name; other malformed fields are ignored."""
        name = api_dict.get( FrigateCameraDictKeys.NAME ) if isinstance( api_dict, dict ) else None
        if not isinstance( name, str ) or not name:
            raise ValueError( f'Frigate camera has no name: {api_dict!r}' )
        config = api_dict.get( FrigateCameraDictKeys.CONFIG )
        if not isinstance( config, dict ):
            config = {}
        friendly_name = config.get( FrigateApi.FRIENDLY_NAME_FIELD )
        record = config.get( FrigateApi.RECORD_FIELD )
        is_recording = record.get( FrigateApi.ENABLED_FIELD, True ) if isinstance( record, dict ) else True
        go2rtc_stream_names = api_dict.get( FrigateCameraDictKeys.GO2RTC_STREAM_NAMES )
        if not isinstance( go2rtc_stream_names, list ):
            go2rtc_stream_names = []
        configured_stream_names = cls._parse_configured_stream_names( camera_name = name, config = config )
        restreamed_stream_names = tuple(
            stream_name for stream_name in configured_stream_names
            if stream_name in go2rtc_stream_names
        )
        return cls(
            name = name,
            configured_stream_names = configured_stream_names,
            restreamed_stream_names = restreamed_stream_names,
            friendly_name = friendly_name if isinstance( friendly_name, str ) and friendly_name else None,
            is_recording = bool( is_recording ),
        )

    @classmethod
    def _parse_configured_stream_names( cls,
                                        camera_name  : str,
                                        config       : Dict[ str, Any ] ) -> Tuple[ str, ... ]:
        """go2rtc stream names, in config order: from ``live.streams``
        (label -> stream name) on Frigate 0.16+, or the single
        ``live.stream_name`` on 0.15."""
        live = config.get( FrigateApi.LIVE_FIELD )
        if not isinstance( live, dict ):
            return ( cls.default_stream_name( camera_name = camera_name ), )
        streams = live.get( FrigateApi.STREAMS_FIELD )
        if isinstance( streams, dict ):
            stream_names = tuple(
                stream_name for stream_name in streams.values()
                if isinstance( stream_name, str ) and stream_name
            )
        else:
            stream_name = live.get( FrigateApi.LIVE_STREAM_NAME_FIELD )
            stream_names = ( stream_name, ) if isinstance( stream_name, str ) and stream_name else ()
        return stream_names or ( cls.default_stream_name( camera_name = camera_name ), )


@dataclass( frozen = True, order = True )
class FrigateVersion:
    """Major and minor version; enough to gate on API features."""

    VERSION_PATTERN : ClassVar[ re.Pattern ] = re.compile( r'^v?(\d+)\.(\d+)' )

    major  : int
    minor  : int

    def __str__(self) -> str:
        return f'{self.major}.{self.minor}'

    @classmethod
    def from_string( cls, version_str : str ) -> 'FrigateVersion':
        match = cls.VERSION_PATTERN.match( version_str.strip() )
        if match is None:
            raise ValueError( f'Unrecognized Frigate version: "{version_str}"' )
        return cls( major = int( match.group( 1 )), minor = int( match.group( 2 )))

    @property
    def is_supported(self) -> bool:
        return bool( self >= MINIMUM_FRIGATE_VERSION )

    @classmethod
    def get_unsupported_message( cls, version_str : str ) -> Optional[ str ]:
        """Why HI cannot use this version of Frigate, or None if it can. A
        version that is not a release, e.g., a development build, is
        assumed to be recent."""
        try:
            version = cls.from_string( version_str )
        except ValueError as e:
            logger.warning( str( e ) )
            return None
        if version.is_supported:
            return None
        return (
            f'Frigate {version_str} is not supported.'
            f' Version {MINIMUM_FRIGATE_VERSION} or later is required.'
        )


# First version to report ``data.max_severity`` on ``/api/events``.
MINIMUM_FRIGATE_VERSION = FrigateVersion( major = 0, minor = 15 )
