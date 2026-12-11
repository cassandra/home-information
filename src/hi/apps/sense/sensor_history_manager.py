from asgiref.sync import sync_to_async
from dataclasses import dataclass
import logging
from typing import Dict, Iterable, List, Optional

from django.db.models import OuterRef, Subquery

from hi.apps.common.singleton import Singleton

from .models import Sensor, SensorHistory
from .transient_models import SensorResponse

logger = logging.getLogger(__name__)


@dataclass( frozen = True )
class _LatestSensorHistory:
    history_id      : int
    value           : str
    correlation_id  : Optional[ str ]


class SensorHistoryMixin:
  
    def sensor_history_manager(self):
        if not hasattr( self, '_sensor_history_manager' ):
            self._sensor_history_manager = SensorHistoryManager()
            self._sensor_history_manager.ensure_initialized()
        return self._sensor_history_manager
        
    async def sensor_history_manager_async(self):
        if not hasattr( self, '_sensor_history_manager' ):
            self._sensor_history_manager = SensorHistoryManager()
            await sync_to_async( self._sensor_history_manager.ensure_initialized )()
        return self._sensor_history_manager

    
class SensorHistoryManager( Singleton ):

    # Chunk IN(...) lookups so large sensor counts stay well under SQLite's
    # bind-parameter limit while still resolving startup checks in bulk.
    LATEST_HISTORY_QUERY_BATCH_SIZE = 500
    
    def __init_singleton__( self ):
        self._was_initialized = False
        return

    def ensure_initialized(self):
        if self._was_initialized:
            return
        # Any future heavyweight initializations go here (e.g., any DB operations).
        self._was_initialized = True
        return

    async def add_to_sensor_history( self, sensor_response_list : List[ SensorResponse ] ):
        """ Side effect: Fills in the sensor_history_id for the SensorResponse instances """
        if not sensor_response_list:
            return

        initial_sensor_ids = {
            sensor_response.sensor.id
            for sensor_response in sensor_response_list
            if ( sensor_response.sensor
                 and sensor_response.sensor.persist_history
                 and sensor_response.is_initial_observation )
        }
        latest_history_map : Dict[ int, _LatestSensorHistory ] = {}
        if initial_sensor_ids:
            latest_history_map = await self._get_latest_sensor_history_map_async(
                sensor_ids = initial_sensor_ids,
            )

        # Build parallel lists to maintain the mapping between SensorResponse and SensorHistory
        sensor_history_list = list()
        response_indices = list()  # Track which responses need history

        for i, sensor_response in enumerate(sensor_response_list):
            if not ( sensor_response.sensor and sensor_response.sensor.persist_history ):
                continue
            if sensor_response.is_initial_observation:
                latest_entry = latest_history_map.get( sensor_response.sensor.id )
                if self._matches_latest_history(
                        sensor_response = sensor_response,
                        latest_entry = latest_entry ):
                    sensor_response.sensor_history_id = latest_entry.history_id
                    continue
            sensor_history_list.append( sensor_response.to_sensor_history() )
            response_indices.append(i)
            continue

        if not sensor_history_list:
            return

        created_histories = await self._bulk_create_sensor_history_async( sensor_history_list )

        # Update the sensor_history_id field in the original SensorResponse objects
        # Safety check: Only update if we got the expected number of results
        if created_histories and ( len(created_histories) == len(sensor_history_list) ):
            for i, history in enumerate(created_histories):
                response_index = response_indices[i]
                sensor_response_list[response_index].sensor_history_id = history.id
                continue
        elif created_histories:
            # Log warning if size mismatch - this shouldn't happen in normal operation
            logger.warning(
                f'SensorHistory bulk_create returned {len(created_histories)} objects '
                f'but expected {len(sensor_history_list)}. sensor_history_id not populated.'
            )

        return

    @staticmethod
    def _matches_latest_history(
            sensor_response  : SensorResponse,
            latest_entry     : Optional[ _LatestSensorHistory ] ) -> bool:
        if latest_entry is None:
            return False
        truncated_value = sensor_response.value[0:255] if sensor_response.value is not None else None
        return bool(
            ( latest_entry.value == truncated_value )
            and ( latest_entry.correlation_id == sensor_response.correlation_id )
        )

    async def _get_latest_sensor_history_map_async(
            self,
            sensor_ids : Iterable[ int ] ) -> Dict[ int, _LatestSensorHistory ]:
        return await sync_to_async(
            self._get_latest_sensor_history_map,
            thread_sensitive = True,
        )( list( sensor_ids ))

    def _get_latest_sensor_history_map(
            self,
            sensor_ids : List[ int ] ) -> Dict[ int, _LatestSensorHistory ]:
        if not sensor_ids:
            return {}

        latest_qs = SensorHistory.objects.filter(
            sensor_id = OuterRef( 'pk' ),
        ).order_by( '-response_datetime', '-id' )

        result : Dict[ int, _LatestSensorHistory ] = {}
        for start_idx in range( 0, len( sensor_ids ), self.LATEST_HISTORY_QUERY_BATCH_SIZE ):
            batch_ids = sensor_ids[ start_idx : start_idx + self.LATEST_HISTORY_QUERY_BATCH_SIZE ]
            rows = Sensor.objects.filter(
                id__in = batch_ids,
            ).annotate(
                latest_history_id = Subquery( latest_qs.values( 'id' )[:1] ),
                latest_history_value = Subquery( latest_qs.values( 'value' )[:1] ),
                latest_correlation_id = Subquery( latest_qs.values( 'correlation_id' )[:1] ),
            ).values_list(
                'id',
                'latest_history_id',
                'latest_history_value',
                'latest_correlation_id',
            )
            for sensor_id, history_id, value, correlation_id in rows:
                if history_id is not None:
                    result[ sensor_id ] = _LatestSensorHistory(
                        history_id = history_id,
                        value = value,
                        correlation_id = correlation_id,
                    )
                continue
            continue
        return result

    async def _bulk_create_sensor_history_async( self, sensor_history_list : List[ SensorHistory ] ):
        if not sensor_history_list:
            return []

        # bulk_create returns the list of created objects (with IDs on PostgreSQL and SQLite 3.35+)
        created_objects = await sync_to_async( SensorHistory.objects.bulk_create,
                                               thread_sensitive = True)( sensor_history_list )
        return created_objects

