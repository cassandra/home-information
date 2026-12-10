from collections import deque
from datetime import datetime, timedelta
from typing import List
import uuid

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.audio.audio_signal import AudioSignal
from hi.apps.notify.transient_models import NotificationItem

from .alarm import Alarm
from .enums import AlarmLevel, AlarmSource


class Alert:

    MAX_ALARM_LIST_SIZE = 50

    def __init__( self, first_alarm : Alarm ):
        
        self._id = uuid.uuid4().hex
        self._start_datetime = first_alarm.timestamp
        self._end_datetime = self._start_datetime + timedelta( seconds = first_alarm.alarm_lifetime_secs )
        self._queue_insertion_datetime = None

        # Prevent unbounded growth and kept in reverse order of arrival, so
        # most recent alarm is on the left side of list (popleft)
        #
        self._first_alarm = first_alarm
        self._latest_alarms = deque( maxlen = self.MAX_ALARM_LIST_SIZE )
        self._latest_alarms.appendleft( first_alarm )
        self._is_acknowledged = False
        return

    def __str__(self):
        return f'{self.alarm_source} : {self.alarm_level} : {self.alarm_type} [{self.start_datetime}, {self._end_datetime}]'
    
    @property
    def id(self) -> str:
        return self._id
    
    @property
    def start_datetime(self) -> datetime:
        return self._start_datetime

    @property
    def end_datetime(self) -> datetime:
        return self._end_datetime
    
    @property
    def queue_insertion_datetime(self) -> datetime:
        return self._queue_insertion_datetime
    
    @queue_insertion_datetime.setter
    def queue_insertion_datetime(self, value: datetime):
        self._queue_insertion_datetime = value
    
    @property
    def audio_signal(self) -> AudioSignal:
        return self._first_alarm.audio_signal
    
    @property
    def alarm_source(self) -> AlarmSource:
        return self._first_alarm.alarm_source

    @property
    def alarm_type(self) -> AlarmSource:
        return self._first_alarm.alarm_type

    @property
    def alarm_level(self) -> AlarmLevel:
        return self._first_alarm.alarm_level

    @property
    def alarm_count(self) -> int:
        return len( self._latest_alarms )

    @property
    def alarm_list(self) -> List[ Alarm ]:
        return list( self._latest_alarms )

    @property
    def title(self) -> str:
        title_text = f'{self.alarm_level.label}: {self.display_title}'
        if self.alarm_count > 1:
            title_text += f' ({self.alarm_count})'
        return title_text
    
    @property
    def display_title(self) -> str:
        # Bare alarm title, for displays that render the level and
        # alarm count separately.
        return self._first_alarm.title

    @property
    def first_alarm(self) -> Alarm:
        return self._first_alarm

    @property
    def is_acknowledged(self) -> bool:
        return self._is_acknowledged

    @is_acknowledged.setter
    def is_acknowledged( self, value : bool ):
        self._is_acknowledged = value
        return

    @property
    def alert_priority(self) -> int:
        # TODO: Currently just using AlarmLevel priority, but can refine
        # this to better order alerts with the same alarm priority
        return self._first_alarm.alarm_level.priority

    @property
    def signature(self):
        # N.B. All alarms in an Alert should have the same signature.
        return self.first_alarm.signature

    @property
    def has_single_alarm(self):
        return bool( len(self._latest_alarms) == 1 )
    
    def is_matching_alarm( self, alarm : Alarm ) -> bool:
        return bool( self._first_alarm.signature == alarm.signature )

    def upsert_alarm( self, alarm : Alarm ) -> bool:
        """Absorb ``alarm`` into this alert. Returns ``True`` if the
        alarm was appended to the occurrence deque (a distinct
        incident under the same signature), ``False`` if it was
        discarded as a ``source_alarm_id`` duplicate of an already-
        tracked incident."""
        assert alarm.signature == self.first_alarm.signature
        # Refresh expiry only while unacknowledged. Once acknowledged,
        # the alert stays in the queue as a dedup anchor until its
        # original ``end_datetime`` -- extending the window on every
        # poll would suppress a chronic upstream condition for as long
        # as the source keeps re-reporting it.
        if not self._is_acknowledged:
            self._end_datetime = datetimeproxy.now() + timedelta( seconds = alarm.alarm_lifetime_secs )
        # If the caller identified this as a specific incident and we
        # already have that incident in the deque, do not count it
        # again -- the alarm_count should reflect distinct occurrences,
        # not how often the source re-reported the same one.
        if alarm.source_alarm_id is not None:
            for existing in self._latest_alarms:
                if existing.source_alarm_id == alarm.source_alarm_id:
                    return False
        self._latest_alarms.appendleft( alarm )
        return True
        
    def get_latest_alarm(self) -> Alarm:
        if len(self._latest_alarms) > 0:
            return self._latest_alarms[0]
        return None
    
    def to_notification_item(self):
        # NotificationItem.signature is the notify-side dedup key
        # (string). AlarmSignature.__str__ produces a stable, unique
        # encoding -- coerce at the boundary so the notify layer
        # stays string-typed and does not depend on the alert domain
        # type.
        return NotificationItem(
            signature = str( self.signature ),
            title = self.title,
            source_obj = self,
        )
    
    def get_view_url(self) -> str:
        """
        Get a view URL associated with this alert if one can be determined.
        
        This method extracts a relevant view URL from the alert's alarms,
        typically for auto-view switching to show relevant camera feeds or
        other contextual views when alerts occur.
        
        Returns:
            A Django view URL string, or None if no view can be determined.
        """
        # For now, we'll use the first alarm's view URL
        # In the future, we might have more sophisticated logic for
        # choosing between multiple alarms' views
        if self._first_alarm:
            return self._first_alarm.get_view_url()
        return None
    
