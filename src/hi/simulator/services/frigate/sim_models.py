"""Frigate simulator sim-model definitions.

The simulator emits raw Frigate-style object class labels
(``person``, ``car``, ``dog``, ...) — exactly what a real Frigate
instance would publish. The HI-side ``FrigateConverter`` buckets
these onto the canonical ``OBJECT_PRESENCE`` value range. Including
a deliberately uncategorized label (``unicorn``) in the operator's
choice list keeps the ``other`` bucket on the demo path.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar, List, Optional, Tuple

import hi.apps.common.datetimeproxy as datetimeproxy

from hi.simulator.services.base_models import (
    SimEntityDefinition,
    SimEntityFields,
    SimState,
)
from hi.simulator.services.enums import SimEntityType, SimStateType
from hi.simulator.services.sim_entity import SimEntity
from hi.simulator.services.frigate.stream_setups import (
    DEFAULT_STREAM_SETUP_ID,
    STREAM_SETUP_CHOICES,
    FrigateStreamSetup,
    get_stream_setup,
)
from hi.simulator.video_playback.sim_states import (
    CameraEventClipState,
    CameraLiveClipState,
)
from hi.simulator.video_playback.video_clip_manager import SYNTHETIC_CLIP_VALUE


@dataclass( frozen = True )
class FrigateCameraSimEntityFields( SimEntityFields ):
    """Operator-configurable fields for a simulated Frigate camera.

    ``camera_name`` is the per-camera identifier used in Frigate's
    URL paths (``/api/<camera_name>/latest.jpg``) and as the
    ``camera`` field on events. Mirrors Frigate's own config-file
    naming (``cameras:`` map keyed by name).

    ``stream_setup`` picks the camera's ``live.streams`` and which of
    them go2rtc restreams, as reported in ``/api/config`` (see
    ``stream_setups.py``). HI picks it up at its next sync."""

    name               : str   = 'Frigate Camera'
    camera_name        : str   = 'sim_camera_1'
    stream_setup       : str   = field(
        default = DEFAULT_STREAM_SETUP_ID,
        metadata = {
            'choices': STREAM_SETUP_CHOICES,
            'help_text': 'Live streams Frigate reports to HI (after its next sync).'
                         ' The simulator cannot serve them, so a restreamed'
                         ' stream shows Reconnecting, then Snapshot.',
        },
    )


# Raw Frigate-style object labels presented to the operator on the
# ObjectPresence discrete control. Includes one deliberately
# uncategorized label so the ``other`` bucket on the HI side
# remains exercisable.
FRIGATE_OBJECT_LABEL_CHOICES: List[ Tuple[ str, str ] ] = [
    ( 'none', 'No Object' ),
    ( 'person', 'Person' ),
    ( 'car', 'Car' ),
    ( 'truck', 'Truck' ),
    ( 'dog', 'Dog' ),
    ( 'cat', 'Cat' ),
    ( 'package', 'Package' ),
    ( 'unicorn', 'Unicorn (unmapped)' ),
]
FRIGATE_OBJECT_LABEL_NONE = 'none'

# Object motion, in Frigate's timeline ``class_type`` vocabulary.
FRIGATE_MOTION_ACTIVE = 'active'
FRIGATE_MOTION_STATIONARY = 'stationary'
FRIGATE_MOTION_CHOICES: List[ Tuple[ str, str ] ] = [
    ( FRIGATE_MOTION_ACTIVE, 'Moving' ),
    ( FRIGATE_MOTION_STATIONARY, 'Stationary' ),
]

FRIGATE_TIMELINE_VISIBLE = 'visible'
FRIGATE_TIMELINE_GONE = 'gone'

# Object severity, in Frigate's ``data.max_severity`` vocabulary, except that
# Frigate reports no severity as null. Ordered from least to most severe.
FRIGATE_SEVERITY_NONE = 'none'
FRIGATE_SEVERITY_DETECTION = 'detection'
FRIGATE_SEVERITY_ALERT = 'alert'
FRIGATE_SEVERITY_ORDER: List[ str ] = [
    FRIGATE_SEVERITY_NONE,
    FRIGATE_SEVERITY_DETECTION,
    FRIGATE_SEVERITY_ALERT,
]
FRIGATE_SEVERITY_CHOICES: List[ Tuple[ str, str ] ] = [
    ( FRIGATE_SEVERITY_ALERT, 'Alert' ),
    ( FRIGATE_SEVERITY_DETECTION, 'Detection' ),
    ( FRIGATE_SEVERITY_NONE, 'None (outside zones)' ),
]


@dataclass
class FrigateCameraObjectPresenceState( SimState ):
    """Detected object class for the camera's first object slot. Pick the
    raw class to declare "this is what's currently being detected"; pick
    ``none`` to declare "nothing is detected".

    The HI-side ``FrigateConverter`` buckets the raw label onto the
    canonical ``OBJECT_PRESENCE`` set
    (``person`` / ``car`` / ``animal`` / ``package`` / ``other`` /
    ``none``). The simulator's ``set_sim_state`` override translates
    value changes into the underlying event lifecycle (open / close /
    swap).
    """

    OBJECT_PRESENCE_SIM_STATE_ID : ClassVar[ str ] = 'object_presence'
    SLOT : ClassVar[ int ] = 1

    sim_entity_fields  : FrigateCameraSimEntityFields
    sim_state_type     : SimStateType                  = SimStateType.DISCRETE
    sim_state_id       : str                           = OBJECT_PRESENCE_SIM_STATE_ID
    value              : str                           = FRIGATE_OBJECT_LABEL_NONE

    @property
    def name(self):
        return 'Detected Object'

    @property
    def choices(self) -> List[ Tuple[ str, str ] ]:
        return FRIGATE_OBJECT_LABEL_CHOICES


@dataclass
class FrigateCameraSecondObjectPresenceState( FrigateCameraObjectPresenceState ):
    """Second object slot, for scenes such as a parked car plus a person."""

    SECOND_OBJECT_PRESENCE_SIM_STATE_ID : ClassVar[ str ] = 'object_presence_2'
    SLOT : ClassVar[ int ] = 2

    sim_state_id       : str                           = SECOND_OBJECT_PRESENCE_SIM_STATE_ID

    @property
    def name(self):
        return 'Second Object'


@dataclass
class FrigateCameraObjectMotionState( SimState ):
    """Whether the first slot's object is moving. May be set before the
    object appears, e.g. for a car already parked when Frigate starts."""

    OBJECT_MOTION_SIM_STATE_ID : ClassVar[ str ] = 'object_motion'
    SLOT : ClassVar[ int ] = 1

    sim_entity_fields  : FrigateCameraSimEntityFields
    sim_state_type     : SimStateType                  = SimStateType.DISCRETE
    sim_state_id       : str                           = OBJECT_MOTION_SIM_STATE_ID
    value              : str                           = FRIGATE_MOTION_ACTIVE

    @property
    def name(self):
        return 'Object Motion'

    @property
    def choices(self) -> List[ Tuple[ str, str ] ]:
        return FRIGATE_MOTION_CHOICES


@dataclass
class FrigateCameraSecondObjectMotionState( FrigateCameraObjectMotionState ):

    SECOND_OBJECT_MOTION_SIM_STATE_ID : ClassVar[ str ] = 'object_motion_2'
    SLOT : ClassVar[ int ] = 2

    sim_state_id       : str                           = SECOND_OBJECT_MOTION_SIM_STATE_ID

    @property
    def name(self):
        return 'Second Object Motion'


@dataclass
class FrigateCameraSeverityState( SimState ):
    """Severity given to the camera's objects. Like Frigate's own
    ``max_severity``, raising it applies to objects already present and
    lowering it applies only to later ones."""

    SEVERITY_SIM_STATE_ID : ClassVar[ str ] = 'severity'

    sim_entity_fields  : FrigateCameraSimEntityFields
    sim_state_type     : SimStateType                  = SimStateType.DISCRETE
    sim_state_id       : str                           = SEVERITY_SIM_STATE_ID
    value              : str                           = FRIGATE_SEVERITY_ALERT

    @property
    def name(self):
        return 'Severity'

    @property
    def choices(self) -> List[ Tuple[ str, str ] ]:
        return FRIGATE_SEVERITY_CHOICES


@dataclass( frozen = True )
class FrigateSimCamera:
    """Per-entity accessor wrapper for a simulated Frigate camera.

    Mirrors ``ZmSimMonitor`` in role: convenient typed property
    access onto a single camera ``SimEntity`` so views / event
    managers don't reach into ``sim_entity_fields`` / ``sim_state_list``
    directly. Pure projection — no behavior beyond reads."""

    sim_entity  : SimEntity

    @property
    def camera_name(self) -> str:
        return self.sim_entity.sim_entity_fields.camera_name

    @property
    def display_name(self) -> str:
        return self.sim_entity.sim_entity_fields.name

    @property
    def stream_setup(self) -> FrigateStreamSetup:
        return get_stream_setup( self.sim_entity.sim_entity_fields.stream_setup )

    @property
    def severity(self) -> str:
        for sim_state in self.sim_entity.sim_state_list:
            if isinstance( sim_state, FrigateCameraSeverityState ):
                return sim_state.value
            continue
        return FRIGATE_SEVERITY_ALERT

    def object_motion( self, slot : int ) -> str:
        for sim_state in self.sim_entity.sim_state_list:
            if isinstance( sim_state, FrigateCameraObjectMotionState ) and ( sim_state.SLOT == slot ):
                return sim_state.value
            continue
        return FRIGATE_MOTION_ACTIVE

    @property
    def live_clip(self) -> str:
        return self._clip_value( CameraLiveClipState )

    @property
    def event_clip(self) -> str:
        return self._clip_value( CameraEventClipState )

    def _clip_value(self, sim_state_class) -> str:
        for sim_state in self.sim_entity.sim_state_list:
            if isinstance( sim_state, sim_state_class ):
                return sim_state.value
            continue
        return SYNTHETIC_CLIP_VALUE


@dataclass
class FrigateSimTimelineEntry:
    """One ``/api/timeline`` entry."""

    class_type          : str
    timestamp_datetime  : datetime


@dataclass
class FrigateSimEvent:
    """One synthesized Frigate event, tracked in memory by
    ``FrigateSimEventHistory``.

    ``label`` is the raw Frigate-side object class (e.g. ``person``,
    ``dog``) — the same value space the camera's ObjectPresence
    sim-state carries. ``start_datetime`` / ``end_datetime`` follow
    Frigate's event lifecycle: ``end_datetime is None`` means the
    event is still open. ``score`` is a generated placeholder for v1;
    real Frigate emits a 0..1 best-score-so-far per event."""

    event_id        : str
    camera_name     : str
    label           : str
    start_datetime  : datetime
    end_datetime    : Optional[ datetime ] = None
    score           : float                = 0.85
    severity        : str                  = FRIGATE_SEVERITY_ALERT
    timeline        : List[ FrigateSimTimelineEntry ] = field( default_factory = list )

    def __post_init__(self):
        self._add_timeline_entry(
            class_type = FRIGATE_TIMELINE_VISIBLE,
            timestamp_datetime = self.start_datetime,
        )
        return

    @property
    def is_active(self) -> bool:
        return self.end_datetime is None

    @property
    def is_open(self) -> bool:
        return self.end_datetime is None

    @property
    def is_closed(self) -> bool:
        return self.end_datetime is not None

    def close( self ) -> None:
        if self.end_datetime is None:
            self.end_datetime = datetimeproxy.now()
            self._add_timeline_entry(
                class_type = FRIGATE_TIMELINE_GONE,
                timestamp_datetime = self.end_datetime,
            )
        return

    @property
    def motion(self) -> str:
        for entry in reversed( self.timeline ):
            if entry.class_type in ( FRIGATE_MOTION_ACTIVE, FRIGATE_MOTION_STATIONARY ):
                return entry.class_type
            continue
        return FRIGATE_MOTION_ACTIVE

    def set_motion( self, motion : str ) -> None:
        """Frigate records motion only when it changes; an object starts
        out moving."""
        if motion != self.motion:
            self._add_timeline_entry(
                class_type = motion,
                timestamp_datetime = datetimeproxy.now(),
            )
        return

    def raise_severity( self, severity : str ) -> None:
        self.severity = max(
            self.severity,
            severity,
            key = FRIGATE_SEVERITY_ORDER.index,
        )
        return

    def _add_timeline_entry( self, class_type : str, timestamp_datetime : datetime ) -> None:
        self.timeline.append( FrigateSimTimelineEntry(
            class_type = class_type,
            timestamp_datetime = timestamp_datetime,
        ))
        return

    def to_timeline_api_list(self) -> List[ dict ]:
        return [
            {
                'timestamp': entry.timestamp_datetime.timestamp(),
                'camera': self.camera_name,
                'source': 'tracked_object',
                'source_id': self.event_id,
                'class_type': entry.class_type,
                'data': { 'label': self.label, 'sub_label': None },
            }
            for entry in self.timeline
        ]

    def to_api_dict(self) -> dict:
        """Frigate-shape ``/api/events`` JSON for one event. Field set
        is the subset HI's integration cares about plus a few real
        Frigate fields kept so the response is recognizable. Times
        are epoch seconds (Frigate's wire convention)."""
        end_epoch = self.end_datetime.timestamp() if self.end_datetime else None
        max_severity = None if self.severity == FRIGATE_SEVERITY_NONE else self.severity
        return {
            'id': self.event_id,
            'camera': self.camera_name,
            'label': self.label,
            'sub_label': None,
            'start_time': self.start_datetime.timestamp(),
            'end_time': end_epoch,
            'top_score': None,
            'false_positive': None,
            'zones': [],
            'thumbnail': None,
            'has_clip': True,
            'has_snapshot': True,
            'data': {
                'type': 'object',
                'score': self.score,
                'top_score': self.score,
                'max_severity': max_severity,
            },
        }


FRIGATE_SIM_ENTITY_DEFINITION_LIST: List[ SimEntityDefinition ] = [
    SimEntityDefinition(
        class_label = 'Camera',
        sim_entity_type = SimEntityType.CAMERA,
        sim_entity_fields_class = FrigateCameraSimEntityFields,
        sim_state_class_list = [
            FrigateCameraObjectPresenceState,
            FrigateCameraObjectMotionState,
            FrigateCameraSecondObjectPresenceState,
            FrigateCameraSecondObjectMotionState,
            FrigateCameraSeverityState,
            CameraLiveClipState,
            CameraEventClipState,
        ],
    ),
]
