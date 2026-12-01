from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional
import uuid

from .enums import FrigateActivityChangeType
from .frigate_converter import FrigateConverter
from .frigate_models import FrigateMovingObject


@dataclass
class FrigateActivity:
    """One continuous stretch of movement on a camera, whatever the number
    of objects. Not tied to the lifetime of any Frigate event."""

    camera_name              : str
    start_datetime           : datetime             # Poll that first saw it
    movement_start_datetime  : datetime             # When its first object began moving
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
        return self.last_moving_datetime - self.start_datetime

    @classmethod
    def begin( cls,
               camera_name     : str,
               poll_datetime   : datetime,
               moving_objects  : List[ FrigateMovingObject ] ) -> 'FrigateActivity':
        activity = cls(
            camera_name = camera_name,
            start_datetime = poll_datetime,
            movement_start_datetime = min( x.moving_since for x in moving_objects ),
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


class FrigateCameraActivityTracker:
    """Turns one camera's movement, poll by poll, into activity changes.

    Activity begins with the first movement and ends once none has been seen
    for the hold period, which bridges short pauses. Does no I/O."""

    # An activity must outlast the gap between two polls, or every poll
    # would look like a separate activity.
    MIN_HOLD_POLLING_INTERVALS = 2

    def __init__( self, camera_name : str ):
        self._camera_name = camera_name
        self._activity : Optional[ FrigateActivity ] = None
        self._last_poll_datetime : Optional[ datetime ] = None
        return

    @property
    def activity(self) -> Optional[ FrigateActivity ]:
        return self._activity

    @property
    def is_active(self) -> bool:
        return bool( self._activity is not None )

    @classmethod
    def effective_hold_secs( cls,
                             alert_cutoff_secs      : float,
                             polling_interval_secs  : float ) -> float:
        return max(
            alert_cutoff_secs,
            cls.MIN_HOLD_POLLING_INTERVALS * polling_interval_secs,
        )

    def update( self,
                poll_datetime   : datetime,
                moving_objects  : List[ FrigateMovingObject ],
                hold_secs       : float ) -> List[ FrigateActivityChange ]:
        """Apply one successful poll. ``moving_objects`` are the camera's
        alert objects that moved since the previous poll."""
        hold = timedelta( seconds = hold_secs )
        changes = []

        # With no poll for longer than the hold, what happened in between is
        # unknown, so movement now is not a continuation.
        was_polling_interrupted = bool(
            ( self._last_poll_datetime is not None )
            and (( poll_datetime - self._last_poll_datetime ) > hold )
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
            timestamp = activity.last_moving_datetime,
        )
