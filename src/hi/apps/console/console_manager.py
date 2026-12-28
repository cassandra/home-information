import logging
import threading
from typing import Container, Dict, List, Optional
from cachetools import TTLCache

from django.http import HttpRequest
from django.template.loader import get_template

from hi.constants import DIVID

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.common.redis_client import get_safe_cache_client
from hi.apps.common.singleton import Singleton
from hi.apps.config.settings_mixins import SettingsMixin
from hi.apps.entity.entity_manager import EntityManager
from hi.apps.entity.models import Entity, EntityState
from hi.apps.entity.enums import EntityStateType
from hi.apps.sense.sensor_response_manager import SensorResponseMixin
from hi.apps.weather.weather_mixins import WeatherMixin

from .console_helper import ConsoleSettingsHelper
from .constants import ConsoleConstants
from .transient_models import CameraControlDisplayData

logger = logging.getLogger(__name__)


class ConsoleManager( Singleton, SettingsMixin, SensorResponseMixin, WeatherMixin ):

    LAYOUT_CHANGE_TIMESTAMP_CACHE_KEY = 'hi.console.layout_change_timestamp'

    # TTL cache settings
    CAMERA_CONTROL_CACHE_SIZE = 5
    CAMERA_CONTROL_CACHE_TTL_SECS = 300  # 5 minutes

    # Priority order for status entity state selection
    STATUS_ENTITY_STATE_PRIORITY = [
        EntityStateType.OBJECT_PRESENCE,
        EntityStateType.MOVEMENT,
        EntityStateType.PRESENCE,
        EntityStateType.OPEN_CLOSE,
        EntityStateType.ON_OFF,
        EntityStateType.HIGH_LOW,
        EntityStateType.CONNECTIVITY,
    ]

    def __init_singleton__(self):
        self._was_initialized = False
        self._camera_control_cache = TTLCache(
            maxsize=self.CAMERA_CONTROL_CACHE_SIZE,
            ttl=self.CAMERA_CONTROL_CACHE_TTL_SECS
        )
        self._camera_control_cache_lock = threading.Lock()  # TTLCache is not thread-safe.
        self._camera_control_cache_generation = 0
        return

    def ensure_initialized(self):
        if self._was_initialized:
            return
        
        EntityManager().register_change_listener( self._invalidate_camera_control_cache )

        self._was_initialized = True
        return

    def get_status_id_replace_map( self, request : HttpRequest ) -> Dict[ str, str ]:

        weather_alert_list = []
        try:
            weather_alert_list = self.weather_manager().get_active_weather_alerts()
        except Exception as e:
            logger.error( f'Weather data unavailable for sidebar notice: {e}' )

        context = {
            'weather_alert_list': weather_alert_list,
        }
        template = get_template( 'console/panes/sidebar_notice.html' )
        sidebar_notice_html_str = template.render( context, request = request )
        return {
            DIVID['SIDEBAR_NOTICE']: sidebar_notice_html_str,
        }
        
    def get_layout_change_timestamp( self ) -> Optional[str]:
        """
        Opaque marker that changes whenever a layout edit session ends, so
        console clients can detect they are showing a stale layout.
        """
        return get_safe_cache_client().get( self.LAYOUT_CHANGE_TIMESTAMP_CACHE_KEY )

    def mark_layout_changed( self ):
        get_safe_cache_client().set( self.LAYOUT_CHANGE_TIMESTAMP_CACHE_KEY,
                                     datetimeproxy.now().isoformat() )
        return
        
    def get_camera_control_display_list(self) -> List[CameraControlDisplayData]:
        """Get camera control display data with TTL caching."""
        self.ensure_initialized()
        
        cache_key = 'camera_control_display_list'
        with self._camera_control_cache_lock:
            cached_result = self._camera_control_cache.get(cache_key)
            generation = self._camera_control_cache_generation

        if cached_result is not None:
            return cached_result
        
        # Build fresh data
        display_data_list = self._build_camera_control_display_list()
        with self._camera_control_cache_lock:
            # Else invalidated during the build, which may have read old data.
            if generation == self._camera_control_cache_generation:
                self._camera_control_cache[cache_key] = display_data_list
        
        return display_data_list

    def get_camera_entities( self, entity_ids : Container[ int ] ) -> List[ Entity ]:
        """The current cameras among the given ids, in display order."""
        return [ display_data.entity
                 for display_data in self.get_camera_control_display_list()
                 if display_data.entity.id in entity_ids ]

    def get_multi_stream_entities( self, entity_ids : Container[ int ] ) -> List[ Entity ]:
        """What the multi-stream view shows for the given ids."""
        return self.get_camera_entities( entity_ids )[ : ConsoleConstants.MULTI_STREAM_MAX_ENTITIES ]

    def get_camera_short_names( self, entity_ids : Container[ int ] ) -> List[ str ]:
        """The camera button labels for the given ids, in display order."""
        return [ display_data.short_name
                 for display_data in self.get_camera_control_display_list()
                 if display_data.entity.id in entity_ids ]

    def get_grid_entities( self, saved_entity_ids : Container[ int ] ) -> List[ Entity ]:
        """The saved set, or the first cameras when too few of it remain."""
        saved_entities = self.get_multi_stream_entities( saved_entity_ids )
        if len( saved_entities ) >= ConsoleConstants.MULTI_STREAM_MIN_ENTITIES:
            return saved_entities
        return self.get_multi_stream_entities(
            [ display_data.entity.id for display_data in self.get_camera_control_display_list() ]
        )

    def _invalidate_camera_control_cache(self):
        """Invalidate cache when entity data changes."""
        with self._camera_control_cache_lock:
            self._camera_control_cache.clear()
            self._camera_control_cache_generation += 1
        return

    def _build_camera_control_display_list(self) -> List[CameraControlDisplayData]:
        """Build camera control display data with status entity states."""
        entity_list = self._get_ordered_camera_entities()

        short_name_map = ConsoleSettingsHelper.compute_camera_short_names( entity_list )

        display_data_list = []
        for entity in entity_list:
            status_entity_state = self._find_priority_entity_state(entity)
            display_data = CameraControlDisplayData(
                entity=entity,
                status_entity_state=status_entity_state,
                short_name=short_name_map.get( entity.id, entity.name ),
            )
            display_data_list.append(display_data)

        return display_data_list

    def _get_ordered_camera_entities(self) -> List[Entity]:
        """The cameras to show, in the order every camera listing uses.

        The displayable-live-view set is owned by the entity-domain
        manager; this method adds display-specific prefetching and
        ordering."""
        return list(
            EntityManager().get_displayable_live_view_entities()
            .prefetch_related('states')
            .order_by('name')
        )

    def _find_priority_entity_state(self, entity: Entity) -> Optional[EntityState]:
        """Find the highest priority entity state for the given entity."""
        # Get all states once - benefits from prefetch_related caching
        entity_states = entity.states.all()
        
        # Process in memory - no additional DB queries
        for state_type in self.STATUS_ENTITY_STATE_PRIORITY:
            for entity_state in entity_states:
                if entity_state.entity_state_type_str == str(state_type):
                    return entity_state
        
        return None
    
