from dataclasses import dataclass, field
from typing import List, Optional, Set, Tuple

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.console.sensor_response_video import (
    get_sensor_response_event_snapshot_url,
    get_sensor_response_video_stream,
)
from hi.apps.entity.models import Entity
from hi.apps.sense.enums import CorrelationRole
from hi.apps.sense.models import SensorHistory
from hi.apps.sense.sensor_response_manager import SensorResponseMixin
from hi.apps.sense.transient_models import SensorResponse

from .alarm import Alarm
from .alert import Alert
from .enums import AlertVisualType


@dataclass( frozen = True )
class AlertVisual:
    """What to show for one SensorResponse. ``sensor_response`` is where the
    media comes from, which for a clip may be the one ending the activity."""

    visual_type      : AlertVisualType
    sensor_response  : SensorResponse
    alarm            : Alarm

    @property
    def is_clip(self) -> bool:
        return bool( self.visual_type == AlertVisualType.CLIP )

    @property
    def is_live_view(self) -> bool:
        return bool( self.visual_type == AlertVisualType.LIVE_VIEW )

    @property
    def is_snapshot(self) -> bool:
        return bool( self.visual_type == AlertVisualType.SNAPSHOT )

    @property
    def entity(self) -> Entity:
        return self.sensor_response.entity


@dataclass
class AlarmSourceDisplay:

    sensor_response  : SensorResponse
    visual           : Optional[ AlertVisual ]


@dataclass
class AlarmDisplay:

    alarm    : Alarm
    sources  : List[ AlarmSourceDisplay ] = field( default_factory = list )


@dataclass
class AlertDisplay:
    """The visual content of an alert's details.

    A live view, or a sole clip, or failing those a snapshot, is shown for
    the alert as a whole. Other clips are shown with their alarms if there
    are few, else in a list."""

    MAX_INLINE_CLIPS = 3

    alarm_displays  : List[ AlarmDisplay ]  # Latest alarm first

    @property
    def visuals(self) -> List[ AlertVisual ]:
        return [
            source.visual
            for alarm_display in self.alarm_displays
            for source in alarm_display.sources
            if source.visual is not None
        ]

    @property
    def primary_visual(self) -> Optional[ AlertVisual ]:
        visuals = self.visuals
        for visual in visuals:
            if visual.is_live_view:
                return visual
            continue
        clips = [ x for x in visuals if x.is_clip ]
        if len( clips ) == 1:
            return clips[ 0 ]
        if clips:
            return None
        return visuals[ 0 ] if visuals else None

    @property
    def is_primary_from_latest_alarm(self) -> bool:
        primary_visual = self.primary_visual
        return bool( primary_visual
                     and ( primary_visual.alarm is self.alarm_displays[ 0 ].alarm ))

    @property
    def secondary_clips(self) -> List[ AlertVisual ]:
        primary_visual = self.primary_visual
        return [ x for x in self.visuals if x.is_clip and ( x is not primary_visual ) ]

    @property
    def shows_visuals_inline(self) -> bool:
        return bool( 0 < len( self.secondary_clips ) <= self.MAX_INLINE_CLIPS )

    @property
    def listed_clips(self) -> List[ AlertVisual ]:
        return [] if self.shows_visuals_inline else self.secondary_clips


class AlertDisplayBuilder( SensorResponseMixin ):
    """Decides what to show for an alert at the time it is viewed.

    Some integrations provide a clip only with the response that ends an
    activity, while an alarm holds the one that started it. The clip is then
    found through the correlation id the two share. Until it can be played,
    the live view stands in for it. Only one live view is shown, for the
    latest alarm: it says nothing about earlier ones."""

    # A clip not playable this long after the end of its activity is not
    # just being written, so what is live no longer has to do with it.
    MAX_LIVE_VIEW_SECS_AFTER_END = 60

    def __init__( self, alert : Alert ):
        self._alert = alert
        self._used_activity_keys : Set[ Tuple[ int, str ] ] = set()
        self._has_live_view = False
        return

    def build(self) -> AlertDisplay:
        alarm_displays = []
        for index, alarm in enumerate( self._alert.alarm_list ):
            alarm_display = AlarmDisplay( alarm = alarm )
            for sensor_response in alarm.sensor_response_list:
                visual = self._create_visual(
                    alarm = alarm,
                    sensor_response = sensor_response,
                    is_latest_alarm = bool( index == 0 ),
                )
                alarm_display.sources.append( AlarmSourceDisplay(
                    sensor_response = sensor_response,
                    visual = visual,
                ))
                continue
            alarm_displays.append( alarm_display )
            continue
        return AlertDisplay( alarm_displays = alarm_displays )

    def _create_visual( self,
                        alarm            : Alarm,
                        sensor_response  : SensorResponse,
                        is_latest_alarm  : bool ) -> Optional[ AlertVisual ]:
        if get_sensor_response_video_stream( sensor_response ):
            return AlertVisual(
                visual_type = AlertVisualType.CLIP,
                sensor_response = sensor_response,
                alarm = alarm,
            )

        may_have_end_clip = bool(
            sensor_response.sensor
            and sensor_response.correlation_id
            and ( not sensor_response.has_event_video_clip )
        )
        if may_have_end_clip:
            activity_key = ( sensor_response.sensor.id, sensor_response.correlation_id )
            if activity_key in self._used_activity_keys:
                return None
            end_response = self._get_end_response( sensor_response )
            if get_sensor_response_video_stream( end_response ):
                self._used_activity_keys.add( activity_key )
                return AlertVisual(
                    visual_type = AlertVisualType.CLIP,
                    sensor_response = end_response,
                    alarm = alarm,
                )
            can_show_live_view = bool(
                is_latest_alarm
                and ( not self._has_live_view )
                and sensor_response.entity.has_live_view
                and self._is_live_view_relevant( sensor_response, end_response )
            )
            if can_show_live_view:
                self._has_live_view = True
                self._used_activity_keys.add( activity_key )
                return AlertVisual(
                    visual_type = AlertVisualType.LIVE_VIEW,
                    sensor_response = sensor_response,
                    alarm = alarm,
                )

        if get_sensor_response_event_snapshot_url( sensor_response ):
            return AlertVisual(
                visual_type = AlertVisualType.SNAPSHOT,
                sensor_response = sensor_response,
                alarm = alarm,
            )
        return None

    def _get_end_response( self, sensor_response : SensorResponse ) -> Optional[ SensorResponse ]:
        end_history = SensorHistory.objects.filter(
            sensor = sensor_response.sensor,
            correlation_id = sensor_response.correlation_id,
            correlation_role_str = str( CorrelationRole.END ),
        ).select_related( 'sensor__entity_state__entity' ).first()
        if end_history is None:
            return None
        return SensorResponse.from_sensor_history( end_history )

    def _is_live_view_relevant( self,
                                sensor_response  : SensorResponse,
                                end_response     : Optional[ SensorResponse ] ) -> bool:
        if end_response is not None:
            time_since_end = datetimeproxy.now() - end_response.timestamp
            return bool( end_response.has_event_video_clip
                         and ( time_since_end.total_seconds()
                               <= self.MAX_LIVE_VIEW_SECS_AFTER_END ))

        # No end is not enough to be ongoing: the end is never recorded if
        # the integration lost track of the activity, e.g., in a restart.
        integration_key = sensor_response.integration_key
        latest_response = self.sensor_response_manager().get_latest_sensor_response_map(
            integration_keys = [ integration_key ],
        ).get( integration_key )
        return bool(
            ( latest_response is not None )
            and ( latest_response.correlation_id == sensor_response.correlation_id )
        )
