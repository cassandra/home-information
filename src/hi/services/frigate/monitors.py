from collections import defaultdict
from datetime import datetime
import logging
from typing import Dict, List, Optional

from django.conf import settings

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.enums import AlarmLevel
from hi.apps.monitor.periodic_monitor import PeriodicMonitor
from hi.apps.sense.enums import CorrelationRole
from hi.apps.sense.sensor_response_manager import SensorResponseMixin
from hi.apps.sense.transient_models import SensorResponse
from hi.apps.system.provider_info import ProviderInfo
from hi.integrations.transient_models import IntegrationKey
from hi.testing.dev_overrides import DevOverrideManager

from .constants import FrigateDetailKeys, FrigateTimeouts
from .enums import FrigateActivityChangeType
from .frigate_activity import (
    FrigateActivity,
    FrigateActivityChange,
    FrigateActivityTiming,
    FrigateCameraActivityTracker,
)
from .frigate_converter import FrigateConverter
from .frigate_manager import FrigateManager
from .frigate_mixins import FrigateMixin
from .frigate_models import FrigateCamera, FrigateMovingObject, FrigateVersion
from .frigate_object_observer import FrigateObjectObserver

logger = logging.getLogger(__name__)


class FrigateMonitor( PeriodicMonitor, FrigateMixin, SensorResponseMixin ):
    """Turns Frigate's alert objects into each camera's OBJECT_PRESENCE state.

    Every poll asks the observer which objects moved and gives each camera's
    activity tracker its share. Only a change in a camera's activity produces
    a state change. Idle cameras are reported as such every poll, so that
    their state neither goes stale nor survives a restart.

    Activity is remembered in-process only. After a restart, an activity
    still under way is picked up as a new one.
    """

    MONITOR_ID = 'hi.services.frigate.monitor'

    CORRELATION_ROLE_BY_CHANGE_TYPE = {
        FrigateActivityChangeType.STARTED: CorrelationRole.START,
        FrigateActivityChangeType.ESCALATED: None,
        FrigateActivityChangeType.ENDED: CorrelationRole.END,
    }

    def __init__(self):
        super().__init__( id = self.MONITOR_ID )
        self._object_observer : Optional[ FrigateObjectObserver ] = None
        self._activity_trackers : Dict[ str, FrigateCameraActivityTracker ] = {}
        self._was_version_verified = False
        self._was_initialized = False
        # Activity changes not yet accepted downstream, kept so that they
        # are not lost: the activity they belong to has moved on already.
        self._unsaved_responses : Dict[ IntegrationKey, List[ SensorResponse ] ] = {}
        return

    def get_polling_interval_secs(self) -> int:
        # The framework calls this at sort time (before _initialize
        # has run ``await self.frigate_manager_async()`` and cached
        # the manager reference on this instance), and on every tick
        # after that. Use the manager's reloaded value when the
        # mixin's cached ``_frigate_manager`` attribute exists; fall
        # back to the static constant before then -- avoids
        # triggering the manager mixin's sync ``ensure_initialized``
        # from the async event-loop thread.
        if hasattr( self, '_frigate_manager' ):
            return self._frigate_manager.polling_interval_secs
        return FrigateTimeouts.POLLING_INTERVAL_SECS

    def get_api_timeout(self) -> float:
        return FrigateTimeouts.API_TIMEOUT_SECS

    def alarm_ceiling(self):
        # Frigate is a security-camera dependency; treat outages as
        # serious by default (same posture as the ZM monitor).
        return AlarmLevel.CRITICAL

    @classmethod
    def get_provider_info(cls) -> ProviderInfo:
        return ProviderInfo(
            provider_id = cls.MONITOR_ID,
            provider_name = 'Frigate Monitor',
            description = 'Frigate camera object activity',
        )

    async def _initialize(self):
        frigate_manager = await self.frigate_manager_async()
        if not frigate_manager:
            return
        _ = await self.sensor_response_manager_async()
        self._object_observer = FrigateObjectObserver( frigate_manager = frigate_manager )
        self._activity_trackers = {}
        self._was_version_verified = False
        frigate_manager.register_change_listener( self.refresh )
        frigate_manager.add_subordinate_health_status_provider( self )
        self._was_initialized = True
        return

    def refresh(self):
        """Settings-changed callback: reset per-cycle state so the
        next ``do_work`` re-initializes against fresh manager state."""
        self._was_initialized = False
        return

    async def do_work(self):
        if not self._was_initialized:
            await self._initialize()
        if not self._was_initialized:
            logger.warning( 'Frigate monitor failed to initialize. Skipping work cycle.' )
            self.record_warning( 'Was not initialized.' )
            return
        if not await self._verify_version():
            return

        sensor_response_list_map = self._with_unsaved_responses( await self._poll() )
        await self.sensor_response_manager().update_with_latest_sensor_response_lists(
            sensor_response_list_map = sensor_response_list_map,
        )
        self._unsaved_responses = {}

        failed_request_count = self._object_observer.failed_request_count
        if failed_request_count:
            # Each failure only delays that object, but if they persist
            # everything looks quiet.
            self.record_warning( f'{failed_request_count} Frigate object requests failed.' )
            return
        response_count = sum( len( v ) for v in sensor_response_list_map.values() )
        self.record_healthy( f'Processed {response_count} Frigate states.' )
        return

    def _with_unsaved_responses(
            self,
            sensor_response_list_map : Dict[ IntegrationKey, List[ SensorResponse ] ],
    ) -> Dict[ IntegrationKey, List[ SensorResponse ] ]:
        """Puts this poll's responses after any that could not be saved, and
        keeps the activity changes among them until saved. Idle reports
        need no keeping: the next poll repeats them."""
        merged_map : Dict[ IntegrationKey, List[ SensorResponse ] ] = {}
        for integration_key in set( self._unsaved_responses ) | set( sensor_response_list_map ):
            merged_map[ integration_key ] = (
                self._unsaved_responses.get( integration_key, [] )
                + sensor_response_list_map.get( integration_key, [] )
            )
            continue
        self._unsaved_responses = {
            integration_key: [ x for x in responses if x.correlation_id ]
            for integration_key, responses in merged_map.items()
            if any( x.correlation_id for x in responses )
        }
        return merged_map

    async def _verify_version(self) -> bool:
        """Older versions do not report severity, so nothing would ever be an
        alert. That must not pass for a quiet house. Also checked when the
        integration is configured; checked again here after each restart or
        settings change, but not while running."""
        if self._was_version_verified:
            return True
        version_str = await self.frigate_manager().get_version_async()
        unsupported_message = FrigateVersion.get_unsupported_message( version_str )
        if unsupported_message:
            self.record_error( unsupported_message )
            return False
        self._was_version_verified = True
        return True

    async def _poll(self) -> Dict[ IntegrationKey, List[ SensorResponse ] ]:
        poll_datetime = datetimeproxy.now()
        timing = FrigateActivityTiming.for_polling_interval(
            polling_interval_secs = self.get_polling_interval_secs(),
        )
        camera_map = await self._get_camera_map()
        moving_objects = await self._object_observer.observe(
            poll_datetime = poll_datetime,
            max_gap_secs = timing.max_gap_secs,
        )
        moving_objects_map : Dict[ str, List[ FrigateMovingObject ] ] = defaultdict( list )
        for moving_object in moving_objects:
            moving_objects_map[ moving_object.event.camera_name ].append( moving_object )
            continue

        for camera_name in camera_map:
            if camera_name not in self._activity_trackers:
                self._activity_trackers[ camera_name ] = FrigateCameraActivityTracker(
                    camera_name = camera_name,
                )
            continue

        sensor_response_list_map : Dict[ IntegrationKey, List[ SensorResponse ] ] = {}
        for camera_name, tracker in list( self._activity_trackers.items() ):
            # A camera removed from Frigate still needs its activity ended.
            if ( camera_name not in camera_map ) and ( not tracker.is_active ):
                del self._activity_trackers[ camera_name ]
                continue
            changes = tracker.update(
                poll_datetime = poll_datetime,
                moving_objects = moving_objects_map[ camera_name ],
                timing = timing,
            )
            responses = [
                self._create_change_response(
                    change = change,
                    camera = camera_map.get( camera_name ),
                )
                for change in changes
            ]
            if ( not responses ) and ( not tracker.is_active ):
                responses = [ self._create_idle_response(
                    camera_name = camera_name,
                    poll_datetime = poll_datetime,
                ) ]
            if responses:
                sensor_response_list_map[ responses[ 0 ].integration_key ] = responses
            continue
        return sensor_response_list_map

    async def _get_camera_map(self) -> Dict[ str, FrigateCamera ]:
        camera_map = {}
        for api_camera in await self.frigate_manager().get_cameras_async():
            try:
                camera = FrigateCamera.from_api_dict( api_camera )
            except ValueError as e:
                logger.warning( f'Skipping malformed Frigate camera: {e}' )
                continue
            camera_map[ camera.name ] = camera
            continue
        return camera_map

    def _create_change_response( self,
                                 change  : FrigateActivityChange,
                                 camera  : Optional[ FrigateCamera ] ) -> SensorResponse:
        """Only the end of an activity carries a clip: until then there is no
        footage of it to show, and the live view shows it better."""
        is_ended = bool( change.change_type == FrigateActivityChangeType.ENDED )
        is_recording = bool(( camera is not None ) and camera.is_recording )
        activity = change.activity
        event = activity.representative.event
        return SensorResponse(
            integration_key = self._to_sensor_key( activity.camera_name ),
            value = change.value,
            timestamp = change.timestamp,
            correlation_role = self.CORRELATION_ROLE_BY_CHANGE_TYPE[ change.change_type ],
            correlation_id = activity.activity_id,
            has_event_video_clip = bool( is_ended and is_recording ),
            has_event_video_snapshot = event.has_snapshot,
            detail_attrs = self._create_detail_attrs(
                activity = activity,
                is_ended = is_ended,
            ),
        )

    def _create_idle_response( self,
                               camera_name    : str,
                               poll_datetime  : datetime ) -> SensorResponse:
        response = SensorResponse(
            integration_key = self._to_sensor_key( camera_name ),
            value = FrigateConverter.OBJECT_NONE_VALUE,
            timestamp = poll_datetime,
        )
        if settings.DEBUG and settings.DEBUG_TRACE_STATE:
            DevOverrideManager.trace_state(
                'hi.frigate_poll.no_events_object',
                integration_name = response.integration_key.integration_name,
                integration_value = response.value,
                camera_name = camera_name,
            )
        return response

    def _create_detail_attrs( self,
                              activity  : FrigateActivity,
                              is_ended  : bool ) -> Dict[ str, str ]:
        event = activity.representative.event
        attrs : Dict[ str, str ] = {
            FrigateDetailKeys.EVENT_ID: event.event_id,
            FrigateDetailKeys.START_TIME: activity.start_datetime.isoformat(),
            FrigateDetailKeys.OBJECT_CLASS: event.object_class,
        }
        if len( activity.object_classes ) > 1:
            attrs[ FrigateDetailKeys.OBJECTS_SEEN ] = ', '.join( activity.object_classes )
        if event.score is not None:
            attrs[ FrigateDetailKeys.SCORE ] = f'{event.score:.2f}'
        if event.sub_label:
            attrs[ FrigateDetailKeys.SUB_LABEL ] = event.sub_label
        if event.zones:
            attrs[ FrigateDetailKeys.ZONES ] = ', '.join( event.zones )
        if is_ended:
            attrs[ FrigateDetailKeys.DURATION_SECS ] = f'{activity.duration.total_seconds():.1f}'
        return attrs

    @staticmethod
    def _to_sensor_key( camera_name : str ) -> IntegrationKey:
        return FrigateManager._to_integration_key(
            prefix = FrigateManager.OBJECT_PRESENCE_SENSOR_PREFIX,
            camera_name = camera_name,
        )
