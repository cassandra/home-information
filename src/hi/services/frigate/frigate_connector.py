from datetime import datetime, timedelta
import logging
from typing import Dict, List, Optional

from asgiref.sync import sync_to_async
from django.db import transaction

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.entity.constants import VideoStreamMetadataKeys
from hi.apps.entity.enums import EntityType, VideoQuality, VideoStreamMode, VideoStreamType
from hi.apps.entity.models import Entity
from hi.apps.entity.transient_models import VideoSnapshot, VideoStream
from hi.apps.model_helper import HiModelHelper
from hi.apps.sense.transient_models import SensorResponse
from hi.apps.system.health_status_provider import HealthStatusProvider

from hi.integrations.connector.integration_connector import IntegrationConnector
from hi.integrations.connector.sync_check import IntegrationSyncCheck, SyncDelta
from hi.integrations.connector.sync_result import IntegrationSyncResult
from hi.integrations.transient_models import IntegrationKey

from .constants import FrigateDetailKeys, FrigateTimeouts
from .enums import FrigateLiveStreamStatus
from .frigate_controller import FrigateController
from .frigate_manager import FrigateManager
from .frigate_metadata import FrigateMetaData
from .frigate_models import FrigateCamera
from .frigate_stream_role_attributes import FrigateStreamRoleAttributes
from .frigate_stream_roles import FrigateStreamRoles
from .frigate_mixins import FrigateMixin
from .monitors import FrigateMonitor

logger = logging.getLogger(__name__)


class FrigateConnector( IntegrationConnector, FrigateMixin ):
    """Drives the Frigate Import / Refresh workflow.

    Mirrors ``ZmConnector`` in role: pulls the upstream
    camera list from Frigate (via ``/api/config`` since Frigate has
    no dedicated cameras endpoint), reconciles it against existing
    HI entities by integration_key, creates / updates / removes as
    needed. Camera entities get ``has_video_stream`` when go2rtc
    restreams any of their streams (live video from Frigate's bundled
    go2rtc), and always ``has_video_snapshot`` with a non-zero
    ``video_snapshot_stream_fps``: the snapshot is the live player's
    poster, its fallback where the stream can't play, and the whole
    view for cameras without a live stream."""

    CAMERA_SNAPSHOT_STREAM_FPS = 1.0

    def get_metadata(self):
        return FrigateMetaData

    def get_monitor(self) -> FrigateMonitor:
        return FrigateMonitor()

    def get_controller(self) -> FrigateController:
        return FrigateController()

    def get_health_status_provider(self) -> HealthStatusProvider:
        return FrigateManager()

    def get_entity_video_stream( self,
                                 entity         : Entity,
                                 video_quality  : VideoQuality = VideoQuality.FULL ) -> Optional[ VideoStream ]:
        """Live go2rtc stream for the Frigate camera backing this entity:
        its full-size stream for ``FULL``, its preview stream for
        ``REDUCED``, as the camera's attributes hold them
        (``FrigateStreamRoleAttributes``; see also
        ``FrigateCamera.live_stream_name``).
        Returns ``None`` when the entity isn't a Frigate camera with a
        video stream, or when the integration client isn't ready."""
        if not entity.has_video_stream:
            return None
        if entity.integration_id != FrigateMetaData.integration_id:
            return None

        camera_name = self._get_camera_name(
            integration_key = entity.integration_key,
            prefix = FrigateManager.FRIGATE_CAMERA_INTEGRATION_NAME_PREFIX,
        )
        if not camera_name:
            return None

        frigate_manager = FrigateManager()
        stream_name = frigate_manager.get_live_stream_name(
            camera_name = camera_name,
            video_quality = video_quality,
            stream_roles = FrigateStreamRoleAttributes.read_stream_roles(
                entity = entity,
                camera_name = camera_name,
            ),
        )
        source_url = frigate_manager.get_live_stream_url( stream_name = stream_name )
        if source_url is None:
            return None
        return VideoStream(
            stream_type = VideoStreamType.GO2RTC,
            source_url = source_url,
            metadata = {
                VideoStreamMetadataKeys.STREAM_MODE: str( VideoStreamMode.LIVE ),
            },
        )

    def get_entity_video_snapshot( self,
                                   entity         : Entity,
                                   video_quality  : VideoQuality = VideoQuality.FULL ) -> Optional[ VideoSnapshot ]:
        """Live still-frame for the Frigate camera backing this entity
        (``/api/<camera>/latest.jpg``), scaled down for ``REDUCED``.
        Returns ``None`` when the entity isn't a Frigate camera, when
        ``has_video_snapshot`` is off (operator opt-out), or when the
        integration client isn't ready."""
        if not entity.has_video_snapshot:
            return None
        if entity.integration_id != FrigateMetaData.integration_id:
            return None

        camera_name = self._get_camera_name(
            integration_key = entity.integration_key,
            prefix = FrigateManager.FRIGATE_CAMERA_INTEGRATION_NAME_PREFIX,
        )
        if not camera_name:
            return None

        source_url = FrigateManager().get_camera_snapshot_url(
            camera_name = camera_name,
            video_quality = video_quality,
        )
        if source_url is None:
            return None
        return VideoSnapshot(
            source_url = source_url,
            metadata = { 'camera_name': camera_name },
        )

    def get_sensor_response_event_snapshot_url(
            self,
            sensor_response : SensorResponse,
    ) -> Optional[ str ]:
        """Per-event snapshot URL for a Frigate SensorResponse, built
        fresh each call so operator-side base_url changes auto-heal
        every historical row."""
        if not sensor_response.has_event_video_snapshot:
            return None
        event_id = self._get_frigate_event_id( sensor_response )
        if not event_id:
            return None
        return FrigateManager().get_event_snapshot_url( event_id = event_id )

    def get_sensor_response_video_stream(
            self,
            sensor_response : SensorResponse,
    ) -> Optional[ VideoStream ]:
        """Recorded footage of the activity that a SensorResponse ends.
        ``None`` when the response carries no clip, when its details do
        not give the activity's time range, when Frigate has not had time
        to write the footage, or when the integration client isn't ready."""
        if not sensor_response.has_event_video_clip:
            return None
        camera_name = self._get_camera_name(
            integration_key = sensor_response.integration_key,
            prefix = FrigateManager.OBJECT_PRESENCE_SENSOR_PREFIX,
        )
        detail_attrs = sensor_response.detail_attrs or {}
        try:
            start_datetime = datetime.fromisoformat(
                detail_attrs[ FrigateDetailKeys.START_TIME ],
            )
            duration_secs = float( detail_attrs[ FrigateDetailKeys.DURATION_SECS ] )
        except ( KeyError, ValueError ):
            return None
        if not camera_name:
            return None

        padding = timedelta( seconds = FrigateTimeouts.CLIP_PADDING_SECS )
        clip_start_datetime = start_datetime - padding
        clip_end_datetime = start_datetime + timedelta( seconds = duration_secs ) + padding
        ready_datetime = clip_end_datetime + timedelta(
            seconds = FrigateTimeouts.CLIP_READY_DELAY_SECS,
        )
        if datetimeproxy.now() < ready_datetime:
            return None

        source_url = FrigateManager().get_recording_clip_url(
            camera_name = camera_name,
            start_datetime = clip_start_datetime,
            end_datetime = clip_end_datetime,
        )
        if source_url is None:
            return None
        clip_timedelta = clip_end_datetime - clip_start_datetime
        return VideoStream(
            stream_type = VideoStreamType.MP4,
            source_url = source_url,
            metadata = {
                VideoStreamMetadataKeys.STREAM_MODE: str( VideoStreamMode.RECORDED ),
                VideoStreamMetadataKeys.DURATION_SECS: round( clip_timedelta.total_seconds() ),
            },
        )

    @staticmethod
    def _get_camera_name( integration_key  : IntegrationKey,
                          prefix           : str ) -> Optional[ str ]:
        integration_name = integration_key.integration_name or ''
        full_prefix = f'{prefix}.'
        if not integration_name.startswith( full_prefix ):
            return None
        return integration_name[ len( full_prefix ): ] or None

    @staticmethod
    def _get_frigate_event_id( sensor_response : SensorResponse ) -> Optional[ str ]:
        """The Frigate event that represents the response's activity. (The
        correlation id identifies the activity, not a Frigate event.)"""
        detail_attrs = sensor_response.detail_attrs or {}
        return detail_attrs.get( FrigateDetailKeys.EVENT_ID )

    def get_sync_description(self, is_initial_connect : bool) -> Optional[ str ]:
        if is_initial_connect:
            return (
                'Each Frigate camera becomes a HI camera item with'
                ' an object-presence sensor.'
            )
        return None

    async def check_needs_sync(self) -> Optional[ SyncDelta ]:
        """Sync-check probe (Issue #283 protocol). Pulls the camera
        list from Frigate and compares its integration-key set against
        the keys of the existing camera-shaped HI entities. A camera on
        both sides counts as changed when a sync would update it."""
        frigate_manager = await self.frigate_manager_async()
        if frigate_manager is None or frigate_manager.frigate_client is None:
            return None
        prefix = FrigateManager.FRIGATE_CAMERA_INTEGRATION_NAME_PREFIX

        try:
            camera_map = await frigate_manager.refresh_camera_map_async()
        except Exception:
            logger.exception( 'Frigate check_needs_sync: failed to fetch cameras' )
            return None
        integration_key_to_camera = {
            FrigateManager._to_integration_key(
                prefix = prefix,
                camera_name = camera_name,
            ): camera
            for camera_name, camera in camera_map.items()
        }
        return await sync_to_async( self._compute_camera_delta )(
            prefix = prefix,
            integration_key_to_camera = integration_key_to_camera,
        )

    def _compute_camera_delta( self,
                               prefix                     : str,
                               integration_key_to_camera  : Dict[ IntegrationKey, FrigateCamera ],
                               ) -> SyncDelta:
        entity_queryset = Entity.objects.filter(
            integration_id = FrigateMetaData.integration_id,
            integration_name__startswith = f'{prefix}.',
        ).prefetch_related( FrigateStreamRoleAttributes.prefetch(
            camera_names = [ camera.name for camera in integration_key_to_camera.values() ],
        ))
        current_keys = set()
        changed_keys = set()
        for entity in entity_queryset:
            integration_key = entity.integration_key
            current_keys.add( integration_key )
            camera = integration_key_to_camera.get( integration_key )
            if camera is None:
                continue
            if ( self._is_live_video_changed( entity = entity, camera = camera )
                 or FrigateStreamRoleAttributes.plan( entity = entity, camera = camera ).needs_update ):
                changed_keys.add( integration_key )
            continue
        return IntegrationSyncCheck.compute_delta(
            upstream_keys = set( integration_key_to_camera ),
            current_keys = current_keys,
            changed_keys = changed_keys,
        )

    def _sync_impl( self, is_initial_connect : bool ) -> IntegrationSyncResult:
        result = IntegrationSyncResult(
            title = self.get_result_title( is_initial_connect = is_initial_connect ),
        )
        frigate_manager = self.frigate_manager()
        if frigate_manager.frigate_client is None:
            result.error_list.append( 'Frigate client not available. Integration disabled?' )
            return result

        created_camera_entities = self._sync_cameras( result = result )
        result.created_entities = created_camera_entities
        return result

    def _sync_cameras( self, result : IntegrationSyncResult ) -> List[ Entity ]:
        integration_key_to_camera = self._fetch_frigate_cameras( result = result )
        result.info_list.append(
            f'Found {len(integration_key_to_camera)} current Frigate cameras.'
        )

        integration_key_to_entity = self._get_existing_camera_entities( result = result )
        result.info_list.append(
            f'Found {len(integration_key_to_entity)} existing Frigate items.'
        )

        primary_matched_keys = set( integration_key_to_entity )

        # Issue #281 reconnect pre-pass — any disconnected entity whose
        # previous identity matches an unmatched upstream camera is
        # reconnected in place and the main loop below treats it as
        # primary-matched.
        self.reconnect_disconnected_items(
            integration_key_to_upstream = integration_key_to_camera,
            integration_key_to_entity = integration_key_to_entity,
            result = result,
        )

        created_entities = []
        for integration_key, camera in integration_key_to_camera.items():
            entity = integration_key_to_entity.get( integration_key )
            is_entity_updated = False
            if entity:
                is_entity_updated = self._update_entity( entity = entity,
                                                         camera = camera,
                                                         result = result )
            else:
                entity = self._create_camera_entity( camera = camera,
                                                     result = result )
                created_entities.append( entity )
            attribute_plan = FrigateStreamRoleAttributes.sync(
                entity = entity,
                camera = camera,
                result = result,
            )
            # Listed once, whichever part changed. A reconnected camera
            # is listed as reconnected instead: its attributes are
            # rebuilt along with it.
            if ( integration_key in primary_matched_keys
                 and ( is_entity_updated or attribute_plan.needs_update )):
                result.updated_list.append( entity.name )
            # Every sync, not only on change: the condition persists
            # until fixed in Frigate, and the sync result is where the
            # operator looks.
            live_stream_warning = self._live_stream_warning(
                camera = camera,
                stream_roles = attribute_plan.stream_roles,
            )
            if live_stream_warning:
                result.warning_list.append( live_stream_warning )
            continue

        for integration_key, entity in integration_key_to_entity.items():
            if integration_key not in integration_key_to_camera:
                self._remove_entity( entity = entity, result = result )
            continue

        return created_entities

    def _rebuild_integration_components( self,
                                         entity   : Entity,
                                         upstream : FrigateCamera,
                                         result   : IntegrationSyncResult ):
        """Issue #281: dispatch to the camera-entity converter with
        the existing-entity parameter set, so the converter repopulates
        integration-owned components on the previously-disconnected
        entity rather than creating a fresh one."""
        self._create_camera_entity(
            camera = upstream,
            result = result,
            entity = entity,
        )
        return

    def _fetch_frigate_cameras( self, result : IntegrationSyncResult ) -> Dict[ IntegrationKey, FrigateCamera ]:
        frigate_manager = self.frigate_manager()
        prefix = FrigateManager.FRIGATE_CAMERA_INTEGRATION_NAME_PREFIX
        logger.debug( 'Getting current Frigate cameras.' )
        integration_key_to_camera = dict()
        for camera in frigate_manager.refresh_camera_map().values():
            integration_key = FrigateManager._to_integration_key(
                prefix = prefix,
                camera_name = camera.name,
            )
            integration_key_to_camera[ integration_key ] = camera
            continue
        return integration_key_to_camera

    def _get_existing_camera_entities( self,
                                       result : IntegrationSyncResult,
                                       ) -> Dict[ IntegrationKey, Entity ]:
        logger.debug( 'Getting existing Frigate entities.' )
        prefix = FrigateManager.FRIGATE_CAMERA_INTEGRATION_NAME_PREFIX
        integration_key_to_entity = dict()
        entity_queryset = Entity.objects.filter(
            integration_id = FrigateMetaData.integration_id,
        )
        for entity in entity_queryset:
            integration_key = entity.integration_key
            if not integration_key:
                result.error_list.append(
                    f'Frigate item found without integration name: {entity}'
                )
                mock_id = 1000000 + entity.id  # disambiguating placeholder
                integration_key = IntegrationKey(
                    integration_id = FrigateMetaData.integration_id,
                    integration_name = f'{prefix}.placeholder_{mock_id}',
                )
            if integration_key.integration_name.startswith( prefix + '.' ):
                integration_key_to_entity[ integration_key ] = entity
            continue
        return integration_key_to_entity

    def _create_camera_entity( self,
                               camera   : FrigateCamera,
                               result   : IntegrationSyncResult,
                               entity   : Optional[ Entity ] = None ) -> Entity:
        """Create or repopulate the integration-owned components for
        a Frigate camera. ``entity is None`` is the fresh-import path;
        passing an existing ``entity`` is the auto-reconnect path
        (Issue #281), where integration-owned fields get refilled but
        the user-editable ``name`` is preserved across the
        intervening disconnect."""
        is_fresh_create = entity is None
        with transaction.atomic():
            entity_integration_key = FrigateManager._to_integration_key(
                prefix = FrigateManager.FRIGATE_CAMERA_INTEGRATION_NAME_PREFIX,
                camera_name = camera.name,
            )
            if entity is None:
                entity = Entity(
                    name = camera.display_name,
                    entity_type_str = str( EntityType.CAMERA ),
                )

            # Integration-owned fields: re-applied on fresh-create and
            # on reconnect so the entity reflects current upstream state.
            entity.integration_key = entity_integration_key
            entity.can_user_delete = FrigateMetaData.allow_entity_deletion
            entity.has_video_stream = camera.has_live_stream
            entity.has_video_snapshot = True
            entity.video_snapshot_stream_fps = self.CAMERA_SNAPSHOT_STREAM_FPS
            entity.save()

            # Single sensor per camera — OBJECT_PRESENCE subsumes the
            # "is motion happening" signal (any non-OBJECT_NONE value
            # implies motion + the class causing it). Frigate's data
            # model doesn't expose motion independent of object
            # detection, so a separate MOVEMENT sensor would always
            # mirror this one's state.
            object_presence_sensor = HiModelHelper.create_object_presence_sensor(
                entity = entity,
                integration_key = FrigateManager._to_integration_key(
                    prefix = FrigateManager.OBJECT_PRESENCE_SENSOR_PREFIX,
                    camera_name = camera.name,
                ),
                provides_event_video_clip = True,
                provides_event_video_snapshot = True,
            )

            if self.frigate_manager().should_add_alarm_events:
                HiModelHelper.create_object_presence_event_definition(
                    name = f'{object_presence_sensor.name} Alarm',
                    entity_state = object_presence_sensor.entity_state,
                    integration_key = FrigateManager._to_integration_key(
                        prefix = FrigateManager.OBJECT_PRESENCE_EVENT_PREFIX,
                        camera_name = camera.name,
                    ),
                )

        # Only fresh creates contribute to created_list. The
        # reconnect path (entity supplied by caller) is surfaced via
        # reconnected_list in reconnect_disconnected_items — appending
        # here would double-count.
        if is_fresh_create:
            result.created_list.append( entity.name )
        return entity

    @staticmethod
    def _live_stream_warning( camera        : FrigateCamera,
                              stream_roles  : FrigateStreamRoles ) -> Optional[ str ]:
        """Sync-result text for a camera whose live video does not play
        from its full-size stream; None when it does."""
        live_stream_status = camera.live_stream_status( stream_roles = stream_roles )
        if live_stream_status == FrigateLiveStreamStatus.NONE_RESTREAMED:
            stream_names = ', '.join( f"'{stream_name}'" for stream_name in camera.configured_stream_names )
            return (
                f'{camera.qualified_name}: none of its live streams ({stream_names})'
                ' is restreamed by go2rtc. Live view will use snapshots.'
            )
        if live_stream_status == FrigateLiveStreamStatus.FULL_SIZE_NOT_RESTREAMED:
            fallback_stream_name = camera.live_stream_name(
                video_quality = VideoQuality.FULL,
                stream_roles = stream_roles,
            )
            return (
                f"{camera.qualified_name}: '{stream_roles.full_size_stream_name}',"
                ' chosen for full-size views, is not restreamed by go2rtc.'
                f" Full-size views will play '{fallback_stream_name}' instead."
            )
        return None

    def _update_entity( self,
                        entity  : Entity,
                        camera  : FrigateCamera,
                        result  : IntegrationSyncResult ) -> bool:
        """Refresh integration-owned capability flags on an existing
        camera entity, returning whether any changed. Like the ZM
        integration, ``entity.name`` is treated as user-owned after
        creation: this method does not touch it on update."""
        update_fields = []
        if self._is_live_video_changed( entity = entity, camera = camera ):
            entity.has_video_stream = camera.has_live_stream
            update_fields.append( 'has_video_stream' )
            result.info_list.append(
                f'{entity.name}: live video turned {"on" if camera.has_live_stream else "off"}.'
            )
        if not entity.has_video_snapshot:
            entity.has_video_snapshot = True
            update_fields.append( 'has_video_snapshot' )
        if entity.video_snapshot_stream_fps != self.CAMERA_SNAPSHOT_STREAM_FPS:
            entity.video_snapshot_stream_fps = self.CAMERA_SNAPSHOT_STREAM_FPS
            update_fields.append( 'video_snapshot_stream_fps' )
        if update_fields:
            entity.save( update_fields = update_fields )
        return bool( update_fields )

    @staticmethod
    def _is_live_video_changed( entity : Entity, camera : FrigateCamera ) -> bool:
        """Shared by the sync and the sync check. The snapshot fields
        ``_update_entity`` also sets are constants, so only this one
        can drift upstream."""
        return bool( entity.has_video_stream != camera.has_live_stream )

    def _remove_entity( self,
                        entity  : Entity,
                        result  : IntegrationSyncResult ):
        """Remove an entity that no longer exists in Frigate. Uses
        ``_remove_entity_intelligently`` to preserve user-attached
        data when present."""
        self._remove_entity_intelligently( entity, result )
        return
