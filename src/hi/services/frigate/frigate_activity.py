from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import ClassVar, List, Optional
import uuid

from .constants import FrigateTimeouts
from .enums import FrigateActivityChangeType
from .frigate_converter import FrigateConverter
from .frigate_models import FrigateMovingObject


@dataclass
class FrigateActivity:
    """One continuous stretch of movement on a camera, whatever the number
    of objects. Not tied to the lifetime of any Frigate event."""

    camera_name              : str
    start_datetime           : datetime             # When its first object began moving
    last_moving_datetime     : datetime             # Latest poll that saw movement
    representative           : FrigateMovingObject  # Highest-priority object
    object_classes           : List[ str ]          = field( default_factory = list )
    activity_id              : str                  = field(
        default_factory = lambda : uuid.uuid4().hex,
    )

    @property
    def value(self) -> str:
        """The camera's ``OBJECT_PRESENCE`` value during the activity. Never
        falls to a lower priority while the activity lasts."""
        return self.representative.value

    @property
    def duration(self) -> timedelta:
        return max( self.last_moving_datetime - self.start_datetime, timedelta( 0 ))

    @classmethod
    def begin( cls,
               camera_name     : str,
               poll_datetime   : datetime,
               moving_objects  : List[ FrigateMovingObject ] ) -> 'FrigateActivity':
        earliest_datetime = poll_datetime - timedelta(
            seconds = FrigateTimeouts.MAX_ACTIVITY_LEAD_SECS,
        )
        activity = cls(
            camera_name = camera_name,
            start_datetime = max(
                min( x.moving_since for x in moving_objects ),
                earliest_datetime,
            ),
            last_moving_datetime = poll_datetime,
            representative = moving_objects[ 0 ],
        )
        activity.add_movement(
            poll_datetime = poll_datetime,
            moving_objects = moving_objects,
        )
        return activity

    def add_movement( self,
                      poll_datetime   : datetime,
                      moving_objects  : List[ FrigateMovingObject ] ) -> bool:
        """Returns whether the value rose."""
        previous_value = self.value
        self.last_moving_datetime = poll_datetime
        for moving_object in moving_objects:
            object_class = moving_object.event.object_class
            if object_class not in self.object_classes:
                self.object_classes.append( object_class )
            if self._should_represent( moving_object ):
                self.representative = moving_object
            continue
        return bool( self.value != previous_value )

    def _should_represent( self, moving_object : FrigateMovingObject ) -> bool:
        """A higher-priority object takes over. The current representative is
        replaced by newer readings of itself, whose score and zones are more
        complete."""
        if moving_object.event_id == self.representative.event_id:
            return bool( moving_object.value == self.value )
        return bool( FrigateConverter.object_priority( moving_object.value )
                     > FrigateConverter.object_priority( self.value ))


@dataclass( frozen = True )
class FrigateActivityChange:
    """A change in a camera's activity, i.e., a change of its state value."""

    change_type  : FrigateActivityChangeType
    activity     : FrigateActivity
    value        : str
    timestamp    : datetime


@dataclass( frozen = True )
class FrigateActivityTiming:
    """See ``FrigateTimeouts`` for what these mean."""

    # The gap between two regular polls must never look like an interruption.
    MIN_GAP_POLLING_INTERVALS : ClassVar[ int ] = 2

    hold_secs     : float
    max_gap_secs  : float

    @classmethod
    def for_polling_interval( cls, polling_interval_secs : float ) -> 'FrigateActivityTiming':
        return cls(
            hold_secs = FrigateTimeouts.ACTIVITY_HOLD_SECS,
            max_gap_secs = max(
                FrigateTimeouts.MAX_POLL_GAP_SECS,
                cls.MIN_GAP_POLLING_INTERVALS * polling_interval_secs,
            ),
        )


class FrigateCameraActivityTracker:
    """Turns one camera's movement, poll by poll, into activity changes.

    Activity begins with the first movement and ends once none has been seen
    for the hold period, which bridges short pauses. Does no I/O."""

    # Movement is often seen by a single poll, which is then both the first
    # and the last. Keeps the changes distinct and in order in the history.
    MIN_CHANGE_SPACING = timedelta( milliseconds = 1 )

    def __init__( self, camera_name : str ):
        self._camera_name = camera_name
        self._activity : Optional[ FrigateActivity ] = None
        self._last_poll_datetime : Optional[ datetime ] = None
        self._last_change_datetime : Optional[ datetime ] = None
        return

    @property
    def activity(self) -> Optional[ FrigateActivity ]:
        return self._activity

    @property
    def is_active(self) -> bool:
        return bool( self._activity is not None )

    def update( self,
                poll_datetime   : datetime,
                moving_objects  : List[ FrigateMovingObject ],
                timing          : FrigateActivityTiming ) -> List[ FrigateActivityChange ]:
        """Apply one successful poll. ``moving_objects`` are the camera's
        alert objects that moved since the previous poll."""
        hold = timedelta( seconds = timing.hold_secs )
        max_gap = timedelta( seconds = timing.max_gap_secs )
        changes = []
        # A clock that went back counts as an interruption too.
        was_polling_interrupted = bool(
            ( self._last_poll_datetime is not None )
            and (( poll_datetime - self._last_poll_datetime ) > max_gap
                 or poll_datetime < self._last_poll_datetime )
        )
        self._last_poll_datetime = poll_datetime
        if self.is_active and was_polling_interrupted:
            changes.append( self._end_activity() )

        if moving_objects:
            if self.is_active:
                changes.extend( self._continue_activity(
                    poll_datetime = poll_datetime,
                    moving_objects = moving_objects,
                ))
            else:
                changes.append( self._begin_activity(
                    poll_datetime = poll_datetime,
                    moving_objects = moving_objects,
                ))
        elif self.is_active:
            if ( poll_datetime - self._activity.last_moving_datetime ) >= hold:
                changes.append( self._end_activity() )
        return changes

    def _begin_activity( self,
                         poll_datetime   : datetime,
                         moving_objects  : List[ FrigateMovingObject ] ) -> FrigateActivityChange:
        self._activity = FrigateActivity.begin(
            camera_name = self._camera_name,
            poll_datetime = poll_datetime,
            moving_objects = moving_objects,
        )
        self._last_change_datetime = poll_datetime
        return FrigateActivityChange(
            change_type = FrigateActivityChangeType.STARTED,
            activity = self._activity,
            value = self._activity.value,
            timestamp = poll_datetime,
        )

    def _continue_activity(
            self,
            poll_datetime   : datetime,
            moving_objects  : List[ FrigateMovingObject ] ) -> List[ FrigateActivityChange ]:
        is_escalation = self._activity.add_movement(
            poll_datetime = poll_datetime,
            moving_objects = moving_objects,
        )
        if not is_escalation:
            return []
        self._last_change_datetime = poll_datetime
        return [
            FrigateActivityChange(
                change_type = FrigateActivityChangeType.ESCALATED,
                activity = self._activity,
                value = self._activity.value,
                timestamp = poll_datetime,
            ),
        ]

    def _end_activity(self) -> FrigateActivityChange:
        activity = self._activity
        self._activity = None
        return FrigateActivityChange(
            change_type = FrigateActivityChangeType.ENDED,
            activity = activity,
            value = FrigateConverter.OBJECT_NONE_VALUE,
            timestamp = max(
                activity.last_moving_datetime,
                self._last_change_datetime + self.MIN_CHANGE_SPACING,
            ),
        )
