"""Per-camera event history for the Frigate simulator.

Per-camera ring buffer of events. Events are synthesized from the
operator's sim-state changes - no DB row, no CRUD UI.
"""
import re
from collections import deque
from datetime import datetime
from typing import Callable, Dict, List, Optional

import hi.apps.common.datetimeproxy as datetimeproxy

from .sim_models import FrigateSimCamera, FrigateSimEvent


# Simulator event ids encode the camera name so the event-media endpoints
# (clip.mp4 / snapshot.jpg) — which receive only an event id — can resolve the
# camera, and thus its selected clip, even for historical events the ephemeral
# in-memory manager no longer holds (e.g. after a restart). Real Frigate ids
# are opaque, so any unique, URL-safe format is fine. Format is
# ``<camera_name>-<sequence>``; decoding peels the trailing ``-<digits>``, so a
# camera name containing ``-`` (or even a trailing ``-<digits>``) round-trips.
_EVENT_ID_RE = re.compile( r'^(?P<camera_name>.+)-(?P<sequence>\d+)$' )


def make_event_id( camera_name : str, sequence : str ) -> str:
    return f'{camera_name}-{sequence}'


def camera_name_from_event_id( event_id : str ) -> Optional[ str ]:
    match = _EVENT_ID_RE.match( event_id or '' )
    return match.group( 'camera_name' ) if match else None


class FrigateSimEventHistory:
    """Per-camera ring buffer of events.

    Each object slot drives its own event through ``set_current_object``:
    transitioning to a different non-none label closes the slot's current
    event and opens a new one; transitioning to ``none`` closes it;
    transitioning to the same label is a no-op.
    """

    DEFAULT_MAX_EVENTS = 500

    def __init__( self,
                  frigate_sim_camera  : FrigateSimCamera,
                  event_id_allocator  : Callable[ [], str ],
                  none_label          : str = 'none',
                  max_events          : int = DEFAULT_MAX_EVENTS ):
        self._frigate_sim_camera = frigate_sim_camera
        self._event_id_allocator = event_id_allocator
        self._none_label = none_label
        self._events : deque = deque( maxlen = max_events )
        self._open_event_by_slot : Dict[ int, FrigateSimEvent ] = {}
        return

    def __len__(self) -> int:
        return len( self._events )

    def set_current_object( self,
                            slot          : int,
                            object_label  : str,
                            motion        : str,
                            severity      : str ) -> None:
        """Drive a slot's event lifecycle. ``motion`` and ``severity``
        apply to an event opened here; they do not alter one already open."""
        open_event = self._open_event_by_slot.get( slot )
        if ( open_event is not None ) and ( open_event.label == object_label ):
            return
        if open_event is not None:
            open_event.close()
            del self._open_event_by_slot[ slot ]
        if object_label == self._none_label:
            return

        event = FrigateSimEvent(
            event_id = make_event_id(
                self._frigate_sim_camera.camera_name,
                self._event_id_allocator(),
            ),
            camera_name = self._frigate_sim_camera.camera_name,
            label = object_label,
            start_datetime = datetimeproxy.now(),
            severity = severity,
        )
        event.set_motion( motion )
        self._events.append( event )
        self._open_event_by_slot[ slot ] = event
        return

    def set_motion( self, slot : int, motion : str ) -> None:
        open_event = self._open_event_by_slot.get( slot )
        if open_event is not None:
            open_event.set_motion( motion )
        return

    def raise_severity( self, severity : str ) -> None:
        for open_event in self._open_event_by_slot.values():
            open_event.raise_severity( severity )
            continue
        return

    def get_events_after( self, start_datetime : datetime ) -> List[ FrigateSimEvent ]:
        """All events whose start time is STRICTLY after ``start_datetime``.

        Mirrors Frigate's own ``/api/events?after=T`` semantics."""
        return [ e for e in self._events if e.start_datetime > start_datetime ]

    def all_events( self ) -> List[ FrigateSimEvent ]:
        return list( self._events )

    def find_event_by_id( self, event_id : str ) -> Optional[ FrigateSimEvent ]:
        for event in self._events:
            if event.event_id == event_id:
                return event
            continue
        return None
