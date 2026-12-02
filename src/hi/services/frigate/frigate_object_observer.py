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

    The timeline is fetched only for alerts, and the fetch can fail, so what
    is known about an object advances only when its timeline is read.
    ``seen_through`` is in Frigate's clock, so that new entries are found
    without comparing clocks."""

    event                 : FrigateEvent
    last_listed_datetime  : datetime
    # Previous poll when first listed; None if that poll had none to compare.
    first_seen_after      : Optional[ datetime ]
    motion                : Optional[ FrigateObjectMotion ]  = None
    moving_since          : Optional[ datetime ]             = None
    seen_through          : Optional[ datetime ]             = None
    # Past movement unknown: count only movement under way.
    needs_baseline        : bool                             = False
    was_counted           : bool                             = False

    def to_moving_object(self) -> FrigateMovingObject:
        return FrigateMovingObject(
            event = self.event,
            moving_since = self.moving_since or self.event.start_datetime,
        )


class FrigateObjectObserver:
    """Determines, poll by poll, which of Frigate's alert objects moved.

    A poll sees an object in one of three ways:

      - Open: moved if moving now, or if its timeline shows that it moved
        and stopped again since it was last looked at.
      - Opened and closed between two polls: moved.
      - Open in the previous poll and since closed: moved if its timeline
        shows that it began moving before closing, as a parked car that
        drives off does. One counted as moving by the previous poll is now
        simply gone.

    All open objects are remembered, not only alerts, since one can become
    an alert just before closing.
    """

    MIN_LOOKBACK_SECS = 120

    # Frigate writes an object's first timeline entries only once there is a
    # later one, and discards old ones. An object with none at all is taken
    # to be moving unless older than this: something moving that long would
    # almost always have entered a zone or paused.
    MAX_UNRECORDED_MOVEMENT_SECS = 3600

    def __init__( self, frigate_manager : FrigateManager ):
        self._frigate_manager = frigate_manager
        self._open_objects : Dict[ str, _OpenObject ] = {}
        self._handled_closed_ids : Set[ str ] = set()
        self._last_poll_datetime : Optional[ datetime ] = None
        self._failed_request_count = 0
        return

    @property
    def failed_request_count(self) -> int:
        """Requests for single objects that failed in the latest poll."""
        return self._failed_request_count

    async def observe( self,
                       poll_datetime  : datetime,
                       max_gap_secs   : float ) -> List[ FrigateMovingObject ]:
        """One poll, across all cameras. On the first poll, or the first in
        more than ``max_gap_secs``, only objects moving right now count, so
        that past movement is not reported late. The same goes for an object
        until its timeline has been read since.

        Raises if the event lists cannot be fetched, in which case nothing
        is remembered from this poll. If a request for one object fails, its
        movement is counted once a later request succeeds."""
        self._failed_request_count = 0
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

        # Without a recent previous poll there is nothing to compare to. A
        # clock that went back counts as such too.
        previous_poll_datetime = self._last_poll_datetime
        if previous_poll_datetime is not None:
            gap_secs = ( poll_datetime - previous_poll_datetime ).total_seconds()
            if ( gap_secs > max_gap_secs ) or ( gap_secs < 0 ):
                previous_poll_datetime = None
        is_baseline_poll = bool( previous_poll_datetime is None )

        previous_open_objects = self._open_objects
        next_open_objects = {}
        moving_objects = []

        for event in open_events.values():
            open_object = previous_open_objects.get( event.event_id )
            if open_object is None:
                open_object = _OpenObject(
                    event = event,
                    last_listed_datetime = poll_datetime,
                    first_seen_after = previous_poll_datetime,
                )
            open_object.event = event
            open_object.last_listed_datetime = poll_datetime
            if is_baseline_poll:
                open_object.needs_baseline = True
            next_open_objects[ event.event_id ] = open_object
            if await self._has_moved( open_object, poll_datetime ):
                moving_objects.append( open_object.to_moving_object() )
            continue

        handled_closed_ids = set()
        for event_id, open_object in previous_open_objects.items():
            if event_id in next_open_objects:
                continue
            unlisted_secs = ( poll_datetime - open_object.last_listed_datetime ).total_seconds()
            if is_baseline_poll or ( unlisted_secs > max_gap_secs ):
                handled_closed_ids.add( event_id )
                continue
            has_moved = None
            if await self._refresh_unlisted_object( open_object ):
                has_moved = await self._has_moved( open_object, poll_datetime )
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
            if event.is_alert and ( not is_baseline_poll ):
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
            open_object.event.end_datetime = open_object.last_listed_datetime
            open_object.event.severity = None
        except Exception as e:
            logger.warning( f'Frigate object {event_id} could not be fetched: {e}' )
            self._failed_request_count += 1
            return False
        return True

    async def _has_moved( self,
                          open_object    : _OpenObject,
                          poll_datetime  : datetime ) -> Optional[ bool ]:
        """Whether the object moved since it was last looked at. None if its
        timeline could not be fetched. Updates what is remembered about it."""
        was_counted = open_object.was_counted
        open_object.was_counted = False
        event = open_object.event
        if not event.is_alert:
            return False

        # Counted by the previous poll, and gone since: nothing new.
        if event.is_closed and was_counted and ( open_object.motion == FrigateObjectMotion.MOVING ):
            return False

        try:
            timeline = FrigateObjectTimeline.from_api_list(
                await self._frigate_manager.get_timeline_async( event_id = event.event_id ),
            )
        except Exception as e:
            logger.warning( f'Frigate timeline of {event.event_id} could not be fetched: {e}' )
            self._failed_request_count += 1
            return None

        motion = timeline.motion
        if motion is None:
            age_secs = ( poll_datetime - event.start_datetime ).total_seconds()
            if age_secs <= self.MAX_UNRECORDED_MOVEMENT_SECS:
                motion = FrigateObjectMotion.MOVING
            else:
                motion = FrigateObjectMotion.STATIONARY

        is_baseline = open_object.needs_baseline
        previous_seen_through = open_object.seen_through
        resumed_datetime = timeline.latest_resumed_datetime
        stopped_datetime = timeline.latest_stopped_datetime

        open_object.motion = motion
        open_object.moving_since = resumed_datetime or event.start_datetime
        open_object.seen_through = timeline.latest_entry_datetime or event.start_datetime
        open_object.needs_baseline = False

        if motion == FrigateObjectMotion.MOVING:
            has_moved = True
        elif is_baseline:
            has_moved = False
        elif previous_seen_through is None:
            # Came to rest before HI could see it moving.
            has_moved = bool( ( stopped_datetime is not None )
                              and ( open_object.first_seen_after is not None )
                              and ( stopped_datetime > open_object.first_seen_after ))
        else:
            has_moved = bool( ( resumed_datetime is not None )
                              and ( resumed_datetime > previous_seen_through ))
        open_object.was_counted = has_moved
        return has_moved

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
