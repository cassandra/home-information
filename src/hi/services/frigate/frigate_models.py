from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import re
from typing import Any, ClassVar, Dict, List, Optional

from .constants import FrigateApi, FrigateDefaults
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
    snapshot_url    : Optional[ str ]      = None
    clip_url        : Optional[ str ]      = None
    # Frigate emits ``has_clip``/``has_snapshot`` booleans per event
    # so the UI can avoid offering playback for events whose clip
    # never made it to disk. Default ``True`` matches Frigate's own
    # default behavior (events come with clips unless explicitly
    # disabled).
    has_clip        : bool                 = True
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
        """Parse one entry of the ``/api/events`` JSON array.

        Missing required fields raise ``ValueError``; missing optional
        fields default to ``None``."""
        try:
            event_id = str( api_dict[ 'id' ] )
            camera_name = api_dict[ 'camera' ]
            object_class = api_dict[ 'label' ]
            start_epoch = api_dict[ 'start_time' ]
        except KeyError as e:
            raise ValueError(
                f'Frigate event payload missing required field: {e}'
            ) from e

        start_datetime = epoch_to_datetime( start_epoch )
        end_epoch = api_dict.get( 'end_time' )
        end_datetime = (
            epoch_to_datetime( end_epoch ) if end_epoch is not None else None
        )
        data = api_dict.get( FrigateApi.DATA_FIELD ) or {}
        return cls(
            event_id = event_id,
            camera_name = camera_name,
            object_class = object_class,
            start_datetime = start_datetime,
            end_datetime = end_datetime,
            score = data.get( FrigateApi.TOP_SCORE_FIELD ),
            sub_label = api_dict.get( 'sub_label' ),
            zones = api_dict.get( 'zones' ),
            has_clip = bool( api_dict.get( 'has_clip', True )),
            has_snapshot = bool( api_dict.get( 'has_snapshot', True )),
            severity = cls.SEVERITY_BY_WIRE_VALUE.get(
                data.get( FrigateApi.MAX_SEVERITY_FIELD ),
            ),
        )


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
            epoch_secs = api_dict[ FrigateApi.TIMESTAMP_FIELD ]
            class_type = api_dict[ FrigateApi.CLASS_TYPE_FIELD ]
        except KeyError as e:
            raise ValueError(
                f'Frigate timeline entry missing required field: {e}'
            ) from e
        return cls(
            timestamp = epoch_to_datetime( epoch_secs ),
            motion = cls.MOTION_BY_CLASS_TYPE.get( class_type ),
        )


@dataclass
class FrigateObjectTimeline:
    """A tracked object's timeline, oldest entry first."""

    entries  : List[ FrigateTimelineEntry ]

    @classmethod
    def from_api_list( cls, api_list : List[ Dict[ str, Any ] ] ) -> 'FrigateObjectTimeline':
        entries = []
        for api_dict in api_list:
            try:
                entries.append( FrigateTimelineEntry.from_api_dict( api_dict ) )
            except ValueError as e:
                logger.warning( f'Skipping malformed Frigate timeline entry: {e}' )
            continue
        entries.sort( key = lambda entry : entry.timestamp )
        return cls( entries = entries )

    @property
    def motion(self) -> FrigateObjectMotion:
        """The object's latest motion. An object starts out moving, and
        Frigate records an entry only when that changes."""
        for entry in reversed( self.entries ):
            if entry.motion is not None:
                return entry.motion
            continue
        return FrigateObjectMotion.MOVING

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
    is_resumed          : bool = False  # It had been stationary before

    @property
    def event_id(self) -> str:
        return self.event.event_id

    @property
    def value(self) -> str:
        """Canonical ``OBJECT_PRESENCE`` value."""
        return FrigateConverter.to_canonical_object_class(
            raw_class = self.event.object_class,
        )


@dataclass
class FrigateCamera:
    """The parts of a camera's ``/api/config`` entry that shape activity."""

    name               : str
    alert_cutoff_secs  : float = FrigateDefaults.ALERT_CUTOFF_SECS

    @classmethod
    def from_api_dict( cls, api_dict : Dict[ str, Any ] ) -> 'FrigateCamera':
        """Parse one entry of ``FrigateClient.get_cameras()``."""
        config = api_dict.get( 'config' ) or {}
        review = config.get( FrigateApi.REVIEW_FIELD ) or {}
        alerts = review.get( FrigateApi.ALERTS_FIELD ) or {}
        cutoff_secs = alerts.get( FrigateApi.CUTOFF_TIME_FIELD )
        if cutoff_secs is None:
            cutoff_secs = FrigateDefaults.ALERT_CUTOFF_SECS
        return cls(
            name = api_dict[ 'name' ],
            alert_cutoff_secs = float( cutoff_secs ),
        )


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


# First version to report ``data.max_severity`` on ``/api/events``.
MINIMUM_FRIGATE_VERSION = FrigateVersion( major = 0, minor = 15 )


@dataclass
class TrackedFrigateEvent:
    """A Frigate event the monitor is actively tracking — i.e. seen
    open and not yet observed closed.

    ``first_observed_at`` is captured in HI's clock (not Frigate's
    ``start_time``) so the force-close timeout sidesteps any clock
    skew between the two systems. ``event`` snapshots the payload as
    last seen — it's refreshed on each per-id poll until the event
    closes (``end_time`` set) or is force-closed."""

    event              : FrigateEvent
    first_observed_at  : datetime
