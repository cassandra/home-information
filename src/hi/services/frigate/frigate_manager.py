from datetime import datetime, timedelta
import logging
import time
from typing import Dict, List, Optional
from urllib.parse import urlencode, urlsplit, urlunsplit

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.common.utils import str_to_bool

from hi.apps.common.singleton_manager import SingletonManager
from hi.apps.entity.enums import VideoQuality
from hi.apps.system.aggregate_health_provider import AggregateHealthProvider
from hi.apps.system.api_health_status_provider import ApiHealthStatusProvider
from hi.apps.system.enums import HealthStatusType
from hi.apps.system.provider_info import ProviderInfo

from hi.integrations.models import IntegrationAttribute
from hi.integrations.transient_models import (
    ConnectionTestResult,
    IntegrationKey,
    IntegrationValidationResult,
)

from hi.integrations.models import Integration

from .constants import FrigateApi, FrigateTimeouts
from .enums import FrigateAttributeType
from .frigate_client import FrigateClient
from .frigate_client_factory import FrigateClientFactory
from .frigate_metadata import FrigateMetaData
from .frigate_models import FrigateCamera, FrigateVersion
from .frigate_stream_roles import FrigateStreamRoles

logger = logging.getLogger(__name__)


class FrigateManager( SingletonManager, AggregateHealthProvider, ApiHealthStatusProvider ):
    """Singleton coordinator for the Frigate integration.

    Owns the lazily-constructed ``FrigateClient`` (built from persisted
    IntegrationAttribute records), brokers configuration validation and
    connection probes, and dispatches settings-changed notifications to
    registered listeners. Mirrors ``ZoneMinderManager`` in role.
    """

    FRIGATE_ENTITY_NAME = 'Frigate'
    FRIGATE_SYSTEM_INTEGRATION_NAME = 'system'
    FRIGATE_CAMERA_INTEGRATION_NAME_PREFIX = 'camera'
    OBJECT_PRESENCE_SENSOR_PREFIX = 'camera.object'
    OBJECT_PRESENCE_EVENT_PREFIX = 'camera.object.event'
    FULL_SIZE_STREAM_ATTRIBUTE_PREFIX = 'camera.full_size_stream'
    PREVIEW_STREAM_ATTRIBUTE_PREFIX = 'camera.preview_stream'

    def __init_singleton__(self):
        super().__init_singleton__()
        self._change_listeners = set()
        self._frigate_client : Optional[ FrigateClient ] = None
        self._attribute_map : Dict[ FrigateAttributeType, IntegrationAttribute ] = {}
        self._camera_map : Dict[ str, FrigateCamera ] = {}
        self._camera_map_refreshed_at : Optional[ datetime ] = None  # Successful refreshes only.
        self._was_render_fetch_attempted = False
        self._polling_interval_secs = FrigateTimeouts.POLLING_INTERVAL_SECS
        self.add_api_health_status_provider( self )
        return

    @classmethod
    def get_provider_info(cls) -> ProviderInfo:
        return ProviderInfo(
            provider_id = 'hi.services.frigate.manager',
            provider_name = 'Frigate Integration',
            description = '',
        )

    @classmethod
    def get_api_provider_info(cls) -> ProviderInfo:
        return ProviderInfo(
            provider_id = 'hi.services.frigate.api',
            provider_name = 'Frigate API',
            description = 'Frigate NVR HTTP API',
        )

    def _reload_implementation(self):
        """Pull current attribute values and (re)build the API client.

        Called under ``SingletonManager``'s data lock. The client is
        nulled on every reload and only re-created when the integration
        DB row is present and enabled. Sync / monitor consumers should
        gate on ``frigate_client is not None`` before calling out."""
        self._frigate_client = None
        self._attribute_map = {}
        self._camera_map = {}
        self._camera_map_refreshed_at = None
        self._was_render_fetch_attempted = False
        try:
            integration = Integration.objects.get(
                integration_id = FrigateMetaData.integration_id,
            )
        except Integration.DoesNotExist:
            self.record_disabled( 'Frigate integration disabled' )
            return
        if not integration.is_enabled:
            self.record_disabled( 'Frigate integration disabled' )
            return
        integration_attributes = list( integration.attributes.all() )
        self._attribute_map = self._build_attribute_map(
            integration_attributes = integration_attributes,
        )
        self._polling_interval_secs = self._read_polling_interval_secs()
        try:
            self._frigate_client = FrigateClientFactory.create_client(
                integration_attributes = integration_attributes,
            )
        except Exception:
            logger.exception( 'Failed to build Frigate client.' )
            self.record_error( 'Failed to build Frigate client' )
            return
        self.record_healthy( 'Reloaded' )
        return

    def _read_polling_interval_secs(self) -> int:
        """Read the configured polling interval. Form-level validation
        (``AttributeForm._clean_integer_value`` + the schema's
        ``value_range`` declaration) enforces type and range at save
        time, so any persisted value should already be a positive int
        within bounds. The defensive fallbacks here only fire on the
        edge cases form validation can't cover: the attribute row is
        missing (integration enabled but never saved) or the DB was
        manually edited / migrated from legacy data."""
        attribute = self._attribute_map.get(
            FrigateAttributeType.POLLING_INTERVAL_SECS,
        )
        if attribute is None or not attribute.value:
            return FrigateTimeouts.POLLING_INTERVAL_SECS
        try:
            return int( attribute.value )
        except (ValueError, TypeError):
            logger.warning(
                f'Malformed Frigate polling interval value "{attribute.value}" '
                f'(form validation should have caught this); falling '
                f'back to default {FrigateTimeouts.POLLING_INTERVAL_SECS}s'
            )
            return FrigateTimeouts.POLLING_INTERVAL_SECS

    @property
    def polling_interval_secs(self) -> int:
        return self._polling_interval_secs

    @staticmethod
    def _build_attribute_map(
            integration_attributes : List[ IntegrationAttribute ],
    ) -> Dict[ FrigateAttributeType, IntegrationAttribute ]:
        attribute_map : Dict[ FrigateAttributeType, IntegrationAttribute ] = {}
        for attr_type in FrigateAttributeType:
            target_key = IntegrationKey(
                integration_id = FrigateMetaData.integration_id,
                integration_name = str( attr_type ),
            )
            for attr in integration_attributes:
                if attr.integration_key == target_key:
                    attribute_map[ attr_type ] = attr
                    break
                continue
            continue
        return attribute_map

    @property
    def should_add_alarm_events( self ) -> bool:
        self.ensure_initialized()
        attribute = self._attribute_map.get( FrigateAttributeType.ADD_ALARM_EVENTS )
        if attribute:
            return str_to_bool( attribute.value )
        return False

    @property
    def frigate_client(self) -> Optional[ FrigateClient ]:
        """Lazily-constructed ``FrigateClient`` built against current
        integration attributes. Returns ``None`` when the integration
        is disabled or the configuration is unusable."""
        self.ensure_initialized()
        return self._frigate_client

    # ---- Integration-key helpers ------------------------------------

    @classmethod
    def _to_integration_key( cls, prefix : str, camera_name : str ) -> IntegrationKey:
        """Build a per-camera ``IntegrationKey`` with a stable scheme:
        ``<prefix>.<camera_name>`` for the integration_name slot. The
        prefixes (``camera``, ``camera.object``, ...) live as constants
        on this manager."""
        return IntegrationKey(
            integration_id = FrigateMetaData.integration_id,
            integration_name = f'{prefix}.{camera_name}',
        )

    # ---- Client-facing helpers (used by FrigateMonitor) -------------

    def get_cameras( self ) -> List[ Dict ]:
        """Camera list from ``/api/config``. Raises when the client
        isn't built yet (integration disabled / unconfigured) — the
        monitor's outer try/except records this as a health warning."""
        client = self.frigate_client
        if client is None:
            raise RuntimeError( 'Frigate client not available.' )
        with self.api_call_context( 'frigate_cameras' ):
            return client.get_cameras()

    def refresh_camera_map( self ) -> Dict[ str, FrigateCamera ]:
        """Cameras by name, parsed from ``get_cameras()``, skipping
        malformed ones. Also kept for ``get_live_stream_name()``, so
        page renders read the latest sync or monitor poll instead of
        calling Frigate."""
        camera_map = {}
        for api_camera in self.get_cameras():
            try:
                camera = FrigateCamera.from_api_dict( api_camera )
            except ValueError as e:
                logger.warning( f'Skipping malformed Frigate camera: {e}' )
                continue
            camera_map[ camera.name ] = camera
            continue
        self._camera_map = camera_map
        self._camera_map_refreshed_at = datetimeproxy.now()
        return camera_map

    async def refresh_camera_map_async( self ) -> Dict[ str, FrigateCamera ]:
        return await self.run_network_io( self.refresh_camera_map )

    def get_camera_map( self ) -> Dict[ str, FrigateCamera ]:
        """The cameras, refreshed when the cached map is older than
        ``CAMERA_MAP_MAX_AGE_SECS``. Raises when that refresh fails."""
        refreshed_at = self._camera_map_refreshed_at
        max_age = timedelta( seconds = FrigateTimeouts.CAMERA_MAP_MAX_AGE_SECS )
        if ( refreshed_at is None ) or ( datetimeproxy.now() - refreshed_at >= max_age ):
            return self.refresh_camera_map()
        return self._camera_map

    async def get_camera_map_async( self ) -> Dict[ str, FrigateCamera ]:
        return await self.run_network_io( self.get_camera_map )

    def get_live_stream_name( self,
                              camera_name    : str,
                              video_quality  : VideoQuality,
                              stream_roles   : Optional[ FrigateStreamRoles ] = None ) -> str:
        """The go2rtc stream to play for a camera at this quality, as of
        the latest refresh (see ``FrigateCamera.live_stream_name``). The
        roles default to those recognized from the camera's config.
        Never refreshes a stale map, so a render does not wait on
        Frigate; with no refresh since the client was built (e.g., a
        render before the monitor's first poll), tries once. Frigate's
        default name when that fails, the camera is unknown, or none of
        its streams is restreamed."""
        if ( self._camera_map_refreshed_at is None ) and ( not self._was_render_fetch_attempted ):
            # One attempt, not one per render; the monitor's polls retry.
            self._was_render_fetch_attempted = True
            try:
                self.refresh_camera_map()
            except Exception as e:
                logger.warning( f'Could not fetch Frigate cameras: {e}' )
        camera = self._camera_map.get( camera_name )
        stream_name = None
        if camera:
            stream_name = camera.live_stream_name(
                video_quality = video_quality,
                stream_roles = stream_roles or camera.recognized_stream_roles,
            )
        if stream_name is None:
            return FrigateCamera.default_stream_name( camera_name = camera_name )
        return stream_name

    def get_events( self,
                    after        : Optional[ float ] = None,
                    in_progress  : Optional[ bool ]  = None ) -> List[ Dict ]:
        """Events from ``/api/events``. See ``FrigateClient.get_events``
        for the filters."""
        client = self.frigate_client
        if client is None:
            raise RuntimeError( 'Frigate client not available.' )
        with self.api_call_context( 'frigate_events' ):
            return client.get_events( after = after, in_progress = in_progress )

    async def get_events_async( self,
                                after        : Optional[ float ] = None,
                                in_progress  : Optional[ bool ]  = None ) -> List[ Dict ]:
        return await self.run_network_io( self.get_events, after = after, in_progress = in_progress )

    def get_event( self, event_id : str ) -> Dict:
        """Single event detail by id. Raises ``Http404`` when the
        event no longer exists in Frigate (cleared from history)."""
        client = self.frigate_client
        if client is None:
            raise RuntimeError( 'Frigate client not available.' )
        with self.api_call_context( 'frigate_event_detail' ):
            return client.get_event( event_id = event_id )

    async def get_event_async( self, event_id : str ) -> Dict:
        return await self.run_network_io( self.get_event, event_id = event_id )

    def get_timeline( self, event_id : str ) -> List[ Dict ]:
        """Timeline entries for one tracked object, oldest first."""
        client = self.frigate_client
        if client is None:
            raise RuntimeError( 'Frigate client not available.' )
        with self.api_call_context( 'frigate_timeline' ):
            return client.get_timeline( event_id = event_id )

    async def get_timeline_async( self, event_id : str ) -> List[ Dict ]:
        return await self.run_network_io( self.get_timeline, event_id = event_id )

    def get_version( self ) -> str:
        client = self.frigate_client
        if client is None:
            raise RuntimeError( 'Frigate client not available.' )
        with self.api_call_context( 'frigate_version' ):
            return client.get_version()

    async def get_version_async( self ) -> str:
        return await self.run_network_io( self.get_version )

    # ---- Media URL helpers ------------------------------------------

    def get_camera_snapshot_url( self,
                                 camera_name    : str,
                                 video_quality  : VideoQuality = VideoQuality.FULL ) -> Optional[ str ]:
        """Live-frame JPEG URL for a camera, scaled down for ``REDUCED``.
        Returns ``None`` when the client isn't available."""
        client = self.frigate_client
        if client is None:
            return None
        path = FrigateApi.CAMERA_SNAPSHOT_PATH_TEMPLATE.format(
            camera_name = camera_name,
        )
        params = {}
        if video_quality == VideoQuality.REDUCED:
            params[ FrigateApi.SNAPSHOT_HEIGHT_PARAM ] = FrigateApi.REDUCED_SNAPSHOT_HEIGHT
        return self._media_url( client = client, path = path, params = params )

    def get_live_stream_url( self, stream_name : str ) -> Optional[ str ]:
        """go2rtc WebSocket URL for a stream, on the same host and path
        prefix as the base URL. Returns ``None`` when the client isn't
        available or the base URL's scheme has no WebSocket equivalent."""
        client = self.frigate_client
        if client is None:
            return None
        base_parts = urlsplit( client.base_url )
        websocket_scheme = FrigateApi.WEBSOCKET_SCHEME_MAP.get( base_parts.scheme )
        if websocket_scheme is None:
            logger.warning( f'No WebSocket scheme for Frigate base URL "{client.base_url}"' )
            return None
        return urlunsplit((
            websocket_scheme,
            base_parts.netloc,
            base_parts.path.rstrip( '/' ) + FrigateApi.GO2RTC_WS_PATH,
            urlencode({ FrigateApi.GO2RTC_SOURCE_PARAM: stream_name }),
            '',
        ))

    def get_event_snapshot_url( self, event_id : str ) -> Optional[ str ]:
        """Event-frame JPEG URL. Returns ``None`` when the client
        isn't available."""
        client = self.frigate_client
        if client is None:
            return None
        path = FrigateApi.EVENT_SNAPSHOT_PATH_TEMPLATE.format(
            event_id = event_id,
        )
        return self._media_url( client = client, path = path )

    def get_recording_clip_url( self,
                                camera_name     : str,
                                start_datetime  : datetime,
                                end_datetime    : datetime ) -> Optional[ str ]:
        """MP4 URL of a camera's footage for a time range. Returns
        ``None`` when the client isn't available."""
        client = self.frigate_client
        if client is None:
            return None
        path = FrigateApi.RECORDING_CLIP_PATH_TEMPLATE.format(
            camera_name = camera_name,
            start_epoch = f'{start_datetime.timestamp():.1f}',
            end_epoch = f'{end_datetime.timestamp():.1f}',
        )
        return self._media_url( client = client, path = path )

    @classmethod
    def _media_url( cls,
                    client  : FrigateClient,
                    path    : str,
                    params  : Optional[ Dict[ str, object ] ] = None ) -> str:
        """URL of a Frigate image or clip, with a timestamp so the
        browser fetches it fresh."""
        query = { FrigateApi.CACHE_BUST_PARAM: int( time.time() ) }
        query.update( params or {} )
        return f'{client.base_url}{path}?{urlencode( query )}'

    @classmethod
    def _frigate_integration_key( cls ) -> IntegrationKey:
        """Integration key for the (future) singleton Frigate service
        entity. Held in reserve for v2 when ``/api/stats`` lands;
        unused in v1, which is cameras-only."""
        return IntegrationKey(
            integration_id = FrigateMetaData.integration_id,
            integration_name = cls.FRIGATE_SYSTEM_INTEGRATION_NAME,
        )

    # ---- Settings-change plumbing -----------------------------------

    def register_change_listener( self, callback ):
        if callback not in self._change_listeners:
            logger.debug( f'Adding Frigate setting change listener from {callback.__module__}' )
            self._change_listeners.add( callback )
        return

    def notify_settings_changed(self):
        self.reload()
        for callback in self._change_listeners:
            try:
                callback()
            except Exception:
                logger.exception( 'Problem calling Frigate change-listener callback.' )
            continue
        return

    # ---- Gateway-facing API -----------------------------------------

    def validate_configuration(
            self,
            integration_attributes : List[ IntegrationAttribute ],
    ) -> IntegrationValidationResult:
        """Schema-only validation. No network calls."""
        base_url = self._attr_value(
            integration_attributes = integration_attributes,
            attr_type = FrigateAttributeType.BASE_URL,
        )
        if not base_url:
            return IntegrationValidationResult.error(
                status = HealthStatusType.WARNING,
                error_message = 'Base URL is required.',
            )
        return IntegrationValidationResult.success()

    def validate_access(
            self,
            integration_attributes : List[ IntegrationAttribute ],
            timeout_secs           : Optional[ float ],
    ) -> ConnectionTestResult:
        """Live access validation against the configured base URL.

        Builds a temporary ``FrigateClient`` from the proposed
        attributes, probes it, and checks Frigate's version. Bounded by ``timeout_secs``
        so the Configure form can fail interactively rather than
        wait on a stalled host."""
        # Two requests are made, which together must stay within the bound.
        request_timeout_secs = timeout_secs / 2 if timeout_secs else timeout_secs
        try:
            client = FrigateClientFactory.create_client(
                integration_attributes = integration_attributes,
                timeout_secs = request_timeout_secs,
            )
        except ValueError as e:
            return ConnectionTestResult.failure( str( e ) )
        except Exception as e:
            logger.exception( f'Error building Frigate client for validate_access: {e}' )
            return ConnectionTestResult.failure( f'Configuration error: {e}' )

        try:
            client.ping()
            version_str = client.get_version()
        except ValueError as e:
            return ConnectionTestResult.failure( str( e ) )
        except Exception as e:
            return ConnectionTestResult.failure( f'Connection error: {e}' )

        unsupported_message = FrigateVersion.get_unsupported_message( version_str )
        if unsupported_message:
            return ConnectionTestResult.failure( unsupported_message )
        return ConnectionTestResult.success()

    @property
    def integration_id(self) -> str:
        return FrigateMetaData.integration_id

    @staticmethod
    def _attr_value(
            integration_attributes : List[ IntegrationAttribute ],
            attr_type              : FrigateAttributeType,
    ) -> Optional[ str ]:
        """Look up an attribute value by type. ``IntegrationAttribute``
        carries an ``integration_key`` whose ``integration_name`` is
        ``str(attr_type)`` (the lowercased slug LabeledEnum yields);
        matching directly on that field is the framework's convention."""
        target_key = IntegrationKey(
            integration_id = FrigateMetaData.integration_id,
            integration_name = str( attr_type ),
        )
        for attr in integration_attributes:
            if attr.integration_key == target_key:
                return attr.value
            continue
        return None
