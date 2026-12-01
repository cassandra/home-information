from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Dict, List, Optional, Set

from django.http import Http404

from .enums import FrigateObjectMotion
from .frigate_manager import FrigateManager
from .frigate_models import FrigateEvent, FrigateMovingObject, FrigateObjectTimeline

logger = logging.getLogger(__name__)


@dataclass
class _OpenObject:
    """What is remembered from one poll to the next about an open object.

    ``motion`` and ``seen_through`` come from its timeline, which is only
    fetched for alerts; both are None until then. ``seen_through`` is in
    Frigate's clock, so finding new entries does not depend on HI's."""

    event         : FrigateEvent
    motion        : Optional[ FrigateObjectMotion ]  = None
    moving_since  : Optional[ datetime ]             = None
    is_resumed    : bool                             = False
    seen_through  : Optional[ datetime ]             = None

    def to_moving_object(self) -> FrigateMovingObject:
        return FrigateMovingObject(
            event = self.event,
            moving_since = self.moving_since or self.event.start_datetime,
            is_resumed = self.is_resumed,
        )


class FrigateObjectObserver:
    """Determines, poll by poll, which of Frigate's alert objects moved.

    A poll sees an object in one of three ways:

      - Open: moved if moving now, or if its timeline shows that it moved
        and stopped again since the previous poll.
      - Opened and closed between two polls: moved.
      - Open in the previous poll and since closed: moved if its timeline
        shows that it began moving before closing, as a parked car that
        drives off does. One already moving was counted then, and is now
        gone.

    All open objects are remembered, not only alerts, since one can become
    an alert just before closing.
    """

    MIN_LOOKBACK_SECS = 120

    def __init__( self, frigate_manager : FrigateManager ):
        self._frigate_manager = frigate_manager
        self._open_objects : Dict[ str, _OpenObject ] = {}
        self._handled_closed_ids : Set[ str ] = set()
        self._last_poll_datetime : Optional[ datetime ] = None
        return

    async def observe( self,
                       poll_datetime  : datetime,
                       max_gap_secs   : float ) -> List[ FrigateMovingObject ]:
        """One poll, across all cameras. On the first poll, or the first in
        more than ``max_gap_secs``, only objects moving right now count, so
        that past movement is not reported late.

        Raises if the event lists cannot be fetched, in which case nothing
        is remembered from this poll. Failure to fetch a single object only
        leaves that object out, until the next poll."""
        lookback_secs = max( self.MIN_LOOKBACK_SECS, 2 * max_gap_secs )
        lookback_datetime = poll_datetime - timedelta( seconds = lookback_secs )
        open_events = self._parse_events(
            await self._frigate_manager.get_events_async( in_progress = True ),
        )
        recent_closed_events = self._parse_events(
            await self._frigate_manager.get_events_async(
                after = lookback_datetime.timestamp(),
                in_progress = False,
            ),
        )

        # Without a recent enough previous poll there is nothing to compare to.
        previous_poll_datetime = self._last_poll_datetime
        if previous_poll_datetime is not None:
            gap_secs = ( poll_datetime - previous_poll_datetime ).total_seconds()
            if gap_secs > max_gap_secs:
                previous_poll_datetime = None

        previous_open_objects = self._open_objects
        next_open_objects = {}
        moving_objects = []

        for event in open_events.values():
            open_object = previous_open_objects.get( event.event_id )
            if open_object is None:
                open_object = _OpenObject( event = event )
            open_object.event = event
            next_open_objects[ event.event_id ] = open_object
            if await self._has_moved( open_object, previous_poll_datetime ):
                moving_objects.append( open_object.to_moving_object() )
            continue

        handled_closed_ids = set()
        for event_id, open_object in previous_open_objects.items():
            if event_id in next_open_objects:
                continue
            if previous_poll_datetime is None:
                handled_closed_ids.add( event_id )
                continue
            has_moved = None
            if await self._refresh_unlisted_object( open_object ):
                has_moved = await self._has_moved( open_object, previous_poll_datetime )
            if ( has_moved is None ) or open_object.event.is_open:
                next_open_objects[ event_id ] = open_object
            else:
                handled_closed_ids.add( event_id )
            if has_moved:
                moving_objects.append( open_object.to_moving_object() )
            continue

        for event in recent_closed_events.values():
            is_new = bool(
                ( event.event_id not in self._handled_closed_ids )
                and ( event.event_id not in handled_closed_ids )
                and ( event.event_id not in next_open_objects )
            )
            if not is_new:
                continue
            handled_closed_ids.add( event.event_id )
            if event.is_alert and ( previous_poll_datetime is not None ):
                moving_objects.append( FrigateMovingObject(
                    event = event,
                    moving_since = event.start_datetime,
                ))
            continue

        # Ids need remembering only as long as they can still be listed.
        self._handled_closed_ids = {
            event_id for event_id in ( self._handled_closed_ids | handled_closed_ids )
            if event_id in recent_closed_events
        }
        self._open_objects = next_open_objects
        self._last_poll_datetime = poll_datetime
        return moving_objects

    async def _refresh_unlisted_object( self, open_object : _OpenObject ) -> bool:
        """Re-fetch an object missing from the open list. Returns False when
        Frigate could not say what became of it. An object Frigate no longer
        has is as good as closed."""
        event_id = open_object.event.event_id
        try:
            api_event = await self._frigate_manager.get_event_async( event_id = event_id )
            open_object.event = FrigateEvent.from_api_dict( api_event )
        except Http404:
            open_object.event.end_datetime = self._last_poll_datetime
            open_object.event.severity = None
        except Exception as e:
            logger.warning( f'Frigate object {event_id} could not be fetched: {e}' )
            return False
        return True

    async def _has_moved( self,
                          open_object             : _OpenObject,
                          previous_poll_datetime  : Optional[ datetime ] ) -> Optional[ bool ]:
        """Whether the object moved since the previous poll, or is moving now
        if there was none. None if its timeline could not be fetched. Updates
        what is remembered about it."""
        event = open_object.event
        if not event.is_alert:
            return False

        # Already counted by the previous poll. Counting it once more would
        # only delay the end of the activity.
        if event.is_closed and ( open_object.motion == FrigateObjectMotion.MOVING ):
            return False

        try:
            timeline = FrigateObjectTimeline.from_api_list(
                await self._frigate_manager.get_timeline_async( event_id = event.event_id ),
            )
        except Exception as e:
            logger.warning( f'Frigate timeline of {event.event_id} could not be fetched: {e}' )
            return None

        is_first_look = bool( open_object.seen_through is None )
        seen_through = open_object.seen_through or previous_poll_datetime
        resumed_datetime = timeline.latest_resumed_datetime
        stopped_datetime = timeline.latest_stopped_datetime

        # An object that had stopped, whose timeline no longer says so, has
        # outlived Frigate's retention of it.
        if (( open_object.motion == FrigateObjectMotion.STATIONARY )
                and ( resumed_datetime is None )
                and ( stopped_datetime is None )):
            return False

        open_object.motion = timeline.motion
        open_object.moving_since = resumed_datetime or event.start_datetime
        open_object.is_resumed = bool( resumed_datetime is not None )
        open_object.seen_through = timeline.latest_entry_datetime or event.start_datetime

        if timeline.motion == FrigateObjectMotion.MOVING:
            return True
        if previous_poll_datetime is None:
            return False
        if is_first_look:
            # Came to rest before HI could see it moving.
            return bool( stopped_datetime > seen_through )
        return bool( ( resumed_datetime is not None ) and ( resumed_datetime > seen_through ))

    def _parse_events( self, api_events : List[ Dict ] ) -> Dict[ str, FrigateEvent ]:
        events = {}
        for api_event in api_events:
            try:
                event = FrigateEvent.from_api_dict( api_event )
            except ValueError as e:
                logger.warning( f'Skipping malformed Frigate event: {e}' )
                continue
            events[ event.event_id ] = event
            continue
        return events
