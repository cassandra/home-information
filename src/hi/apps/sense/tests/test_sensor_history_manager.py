import asyncio
import logging
from datetime import datetime
from unittest.mock import patch

from asgiref.sync import sync_to_async
from django.utils import timezone
from hi.testing.async_task_utils import AsyncTaskFastTestCase, AsyncTaskTestCase

from hi.apps.entity.models import Entity, EntityState
from hi.apps.sense.models import Sensor, SensorHistory
from hi.apps.sense.sensor_history_manager import SensorHistoryManager
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.transient_models import IntegrationKey

logging.disable(logging.CRITICAL)


class AsyncSensorHistoryManagerTestCase(AsyncTaskFastTestCase):
    """Test SensorHistoryManager with proper async infrastructure."""
    
    def setUp(self):
        super().setUp()
        # Reset singleton state for each test
        SensorHistoryManager._instance = None
        self.manager = SensorHistoryManager()
        
        # Create test entities and sensors
        self.entity = Entity.objects.create(
            name='Test Entity',
            entity_type_str='LIGHT'
        )
        self.entity_state = EntityState.objects.create(
            entity=self.entity,
            entity_state_type_str='ON_OFF'
        )
        self.sensor = Sensor.objects.create(
            name='Test Sensor',
            entity_state=self.entity_state,
            sensor_type_str='DEFAULT',
            integration_id='test_sensor_123',
            integration_name='test_integration',
            persist_history=True
        )
        self.integration_key = IntegrationKey(
            integration_id='test_sensor_123',
            integration_name='test_integration'
        )

    def test_manager_singleton_behavior(self):
        """Test singleton pattern behavior - critical for state consistency."""
        manager1 = SensorHistoryManager()
        manager2 = SensorHistoryManager()
        self.assertIs(manager1, manager2)
        
        # Ensure shared state
        manager1._was_initialized = True
        self.assertTrue(manager2._was_initialized)

    def test_initialization_sets_state_properly(self):
        """Test manager initialization sets internal state correctly."""
        # Reset to test initialization
        SensorHistoryManager._instance = None
        manager = SensorHistoryManager()
        
        # Reset initialization to test fresh state
        manager._was_initialized = False
        
        self.assertFalse(manager._was_initialized)
        manager.ensure_initialized()
        self.assertTrue(manager._was_initialized)
        
        # Second call should not change initialized state (it stays True)
        original_state = manager._was_initialized
        manager.ensure_initialized()
        self.assertEqual(manager._was_initialized, original_state)

    def test_add_sensor_history_only_persists_enabled_sensors(self):
        """Test history persistence respects sensor persist_history flag."""
        # Create sensor with history disabled
        sensor_no_persist = Sensor.objects.create(
            name='No Persist Sensor',
            entity_state=self.entity_state,
            sensor_type_str='DEFAULT',
            integration_id='no_persist_123',
            integration_name='test_integration',
            persist_history=False
        )
        
        responses = [
            SensorResponse(
                integration_key=self.integration_key,
                value='on',
                timestamp=timezone.now(),
                sensor=self.sensor  # persist_history=True
            ),
            SensorResponse(
                integration_key=IntegrationKey('no_persist_123', 'test_integration'),
                value='off',
                timestamp=timezone.now(),
                sensor=sensor_no_persist  # persist_history=False
            )
        ]
        
        async def async_test_logic():
            with patch.object(self.manager, '_bulk_create_sensor_history_async') as mock_bulk:
                await self.manager.add_to_sensor_history(responses)
                
                # Should only create history for sensor with persist_history=True
                mock_bulk.assert_called_once()
                # Get the first positional argument (sensor_history_list)
                history_list = mock_bulk.call_args[0][0]
                self.assertEqual(len(history_list), 1)
                self.assertEqual(history_list[0].sensor, self.sensor)
        
        self.run_async(async_test_logic())

    def test_add_sensor_history_handles_empty_list(self):
        """Test add_to_sensor_history handles empty input gracefully."""
        async def async_test_logic():
            with patch.object(self.manager, '_bulk_create_sensor_history_async') as mock_bulk:
                await self.manager.add_to_sensor_history([])
                mock_bulk.assert_not_called()
        
        self.run_async(async_test_logic())

    def test_bulk_create_uses_correct_async_pattern(self):
        """Test bulk create uses proper sync_to_async pattern for database operations."""
        history_items = [
            SensorHistory(
                sensor=self.sensor,
                value='test_value',
                response_datetime=timezone.now()
            )
        ]
        
        async def async_test_logic():
            with patch('hi.apps.sense.models.SensorHistory.objects.bulk_create') as mock_bulk:
                await self.manager._bulk_create_sensor_history_async(history_items)
                mock_bulk.assert_called_once_with(history_items)
        
        self.run_async(async_test_logic())

    def test_sensor_response_to_history_conversion(self):
        """Test sensor responses convert to history objects correctly."""
        response = SensorResponse(
            integration_key=self.integration_key,
            value='test_value_that_is_very_long' * 20,  # Test truncation
            timestamp=timezone.make_aware(datetime(2023, 1, 1, 12, 0, 0)),
            sensor=self.sensor,
            detail_attrs={'key': 'value'},
            has_event_video_snapshot=True
        )

        history = response.to_sensor_history()

        self.assertEqual(history.sensor, self.sensor)
        self.assertEqual(len(history.value), 255)  # Should be truncated
        self.assertEqual(history.response_datetime, response.timestamp)
        self.assertEqual(history.has_event_video_snapshot, response.has_event_video_snapshot)
        self.assertIn('key', history.detail_attrs)


class AsyncSensorHistoryManagerCrossConnectionTestCase(AsyncTaskTestCase):
    """Tests that exercise add_to_sensor_history end-to-end (real DB
    writes via sync_to_async). Needs TransactionTestCase semantics
    so worker threads see the setUp Sensor row."""

    def setUp(self):
        super().setUp()
        SensorHistoryManager._instance = None
        self.manager = SensorHistoryManager()

        self.entity = Entity.objects.create(
            name='Test Entity',
            entity_type_str='LIGHT',
        )
        self.entity_state = EntityState.objects.create(
            entity=self.entity,
            entity_state_type_str='ON_OFF',
        )
        self.sensor = Sensor.objects.create(
            name='Test Sensor',
            entity_state=self.entity_state,
            sensor_type_str='DEFAULT',
            integration_id='test_sensor_123',
            integration_name='test_integration',
            persist_history=True,
        )
        self.integration_key = IntegrationKey(
            integration_id='test_sensor_123',
            integration_name='test_integration',
        )

    def test_add_sensor_history_populates_sensor_history_id(self):
        """Test that add_to_sensor_history populates sensor_history_id in SensorResponse objects."""
        # Create sensor with history disabled
        sensor_no_persist = Sensor.objects.create(
            name='No Persist Sensor',
            entity_state=self.entity_state,
            sensor_type_str='DEFAULT',
            integration_id='no_persist_test',
            integration_name='test_integration',
            persist_history=False
        )

        async def async_test_logic():
            # Create multiple sensor responses
            responses = [
                SensorResponse(
                    integration_key=self.integration_key,
                    value='value1',
                    timestamp=timezone.make_aware(datetime(2023, 1, 1, 12, 0, 0)),
                    sensor=self.sensor
                ),
                SensorResponse(
                    integration_key=self.integration_key,
                    value='value2',
                    timestamp=timezone.make_aware(datetime(2023, 1, 1, 12, 1, 0)),
                    sensor=self.sensor
                ),
                SensorResponse(
                    integration_key=IntegrationKey('no_persist_test', 'test_integration'),
                    value='value3',
                    timestamp=timezone.make_aware(datetime(2023, 1, 1, 12, 2, 0)),
                    sensor=sensor_no_persist  # This sensor has persist_history=False
                )
            ]

            # Verify sensor_history_id starts as None
            for response in responses:
                self.assertIsNone(response.sensor_history_id)

            # Add to history
            await self.manager.add_to_sensor_history(responses)

            # Verify sensor_history_id is populated for sensors with persist_history=True
            self.assertIsNotNone(responses[0].sensor_history_id)
            self.assertIsNotNone(responses[1].sensor_history_id)
            # Should remain None for sensor with persist_history=False
            self.assertIsNone(responses[2].sensor_history_id)

            # Verify the history records were actually created in the database
            history_count = await sync_to_async(SensorHistory.objects.filter(sensor=self.sensor).count)()
            self.assertEqual(history_count, 2)

            # Verify the IDs match actual database records
            history1 = await sync_to_async(SensorHistory.objects.get)(id=responses[0].sensor_history_id)
            self.assertEqual(history1.value, 'value1')

            history2 = await sync_to_async(SensorHistory.objects.get)(id=responses[1].sensor_history_id)
            self.assertEqual(history2.value, 'value2')

        self.run_async(async_test_logic())

    def test_concurrent_history_addition_thread_safety(self):
        """Test manager handles concurrent access safely."""
        import threading

        from django.utils import timezone
        responses = [
            SensorResponse(
                integration_key=self.integration_key,
                value=f'concurrent_value_{i}',
                timestamp=timezone.now(),
                sensor=self.sensor
            ) for i in range(5)
        ]

        results = []

        def worker(response_list):
            async def async_worker():
                await self.manager.add_to_sensor_history(response_list)
                # Check that records were created
                count = await sync_to_async(SensorHistory.objects.filter(
                    sensor=self.sensor
                ).count)()
                results.append(count)

            # Run in separate event loop for each thread
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(async_worker())
            finally:
                loop.close()

        threads = [threading.Thread(target=worker, args=([resp],)) for resp in responses]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        # All operations should succeed
        self.assertEqual(len(results), 5)
        # Total records should equal number of operations
        final_count = SensorHistory.objects.filter(sensor=self.sensor).count()
        self.assertEqual(final_count, 5)
        return


class TestColdStartHistoryDeduplication( AsyncTaskTestCase ):
    """Verify cold-start deduplication and bulk latest-history querying."""

    def setUp( self ):
        super().setUp()
        SensorHistoryManager._instance = None
        self.manager = SensorHistoryManager()
        self.entity = Entity.objects.create(
            name = 'Test Entity',
            entity_type_str = 'LIGHT',
        )
        self.entity_state = EntityState.objects.create(
            entity = self.entity,
            entity_state_type_str = 'ON_OFF',
        )
        return

    def _create_sensor( self, sensor_id_suffix : str ) -> Sensor:
        return Sensor.objects.create(
            name = f'Sensor {sensor_id_suffix}',
            entity_state = self.entity_state,
            sensor_type_str = 'DEFAULT',
            integration_id = f'sensor_{sensor_id_suffix}',
            integration_name = 'test_integration',
            persist_history = True,
        )

    def test_cold_start_skips_unchanged_and_records_changed_or_new( self ):
        sensor_same = self._create_sensor( 'same' )
        sensor_changed = self._create_sensor( 'changed' )
        sensor_new = self._create_sensor( 'new' )

        t_old = timezone.make_aware( datetime( 2026, 1, 1, 10, 0, 0 ))
        t_latest = timezone.make_aware( datetime( 2026, 1, 1, 11, 0, 0 ))

        SensorHistory.objects.create(
            sensor = sensor_same,
            value = 'off',
            response_datetime = t_old,
        )
        existing_latest = SensorHistory.objects.create(
            sensor = sensor_same,
            value = 'on',
            response_datetime = t_latest,
        )
        SensorHistory.objects.create(
            sensor = sensor_changed,
            value = 'open',
            response_datetime = t_latest,
        )

        async def async_test_logic():
            t_restart = timezone.make_aware( datetime( 2026, 1, 1, 12, 0, 0 ))
            resp_same = SensorResponse(
                integration_key = sensor_same.integration_key,
                value = 'on',
                timestamp = t_restart,
                sensor = sensor_same,
                is_initial_observation = True,
            )
            resp_changed = SensorResponse(
                integration_key = sensor_changed.integration_key,
                value = 'closed',
                timestamp = t_restart,
                sensor = sensor_changed,
                is_initial_observation = True,
            )
            resp_new = SensorResponse(
                integration_key = sensor_new.integration_key,
                value = 'idle',
                timestamp = t_restart,
                sensor = sensor_new,
                is_initial_observation = True,
            )
            await self.manager.add_to_sensor_history([
                resp_same,
                resp_changed,
                resp_new,
            ])

            same_count = await sync_to_async(
                SensorHistory.objects.filter( sensor = sensor_same ).count
            )()
            changed_count = await sync_to_async(
                SensorHistory.objects.filter( sensor = sensor_changed ).count
            )()
            new_count = await sync_to_async(
                SensorHistory.objects.filter( sensor = sensor_new ).count
            )()
            self.assertEqual( same_count, 2 )
            self.assertEqual( resp_same.sensor_history_id, existing_latest.id )
            self.assertEqual( changed_count, 2 )
            self.assertIsNotNone( resp_changed.sensor_history_id )
            self.assertEqual( new_count, 1 )
            self.assertIsNotNone( resp_new.sensor_history_id )
            return

        self.run_async( async_test_logic() )
        return

    def test_bulk_latest_history_lookup_uses_single_query( self ):
        sensors = [ self._create_sensor( str( i )) for i in range( 20 ) ]
        ts = timezone.make_aware( datetime( 2026, 1, 1, 12, 0, 0 ))
        SensorHistory.objects.bulk_create([
            SensorHistory(
                sensor = sensor,
                value = f'val_{idx}',
                response_datetime = ts,
            )
            for idx, sensor in enumerate( sensors )
        ])
        sensor_ids = [ s.id for s in sensors ]

        with self.assertNumQueries( 1 ):
            latest_map = self.manager._get_latest_sensor_history_map(
                sensor_ids = sensor_ids,
            )

        self.assertEqual( len( latest_map ), 20 )
        for idx, sensor in enumerate( sensors ):
            self.assertEqual( latest_map[ sensor.id ].value, f'val_{idx}' )
            continue
        return

    def test_cold_start_preserves_distinct_correlation_id_and_follow_up_changes( self ):
        sensor = self._create_sensor( 'corr' )
        t0 = timezone.make_aware( datetime( 2026, 1, 1, 11, 0, 0 ))
        SensorHistory.objects.create(
            sensor = sensor,
            value = 'active',
            correlation_id = 'evt_1',
            response_datetime = t0,
        )

        async def async_test_logic():
            t1 = timezone.make_aware( datetime( 2026, 1, 1, 12, 0, 0 ))
            resp_new_corr = SensorResponse(
                integration_key = sensor.integration_key,
                value = 'active',
                correlation_id = 'evt_2',
                timestamp = t1,
                sensor = sensor,
                is_initial_observation = True,
            )
            await self.manager.add_to_sensor_history([ resp_new_corr ])
            count = await sync_to_async(
                SensorHistory.objects.filter( sensor = sensor ).count
            )()
            self.assertEqual( count, 2 )

            # Initial unchanged observation followed by a real transition in same batch.
            resp_same = SensorResponse(
                integration_key = sensor.integration_key,
                value = 'active',
                correlation_id = 'evt_2',
                timestamp = t1,
                sensor = sensor,
                is_initial_observation = True,
            )
            resp_next = SensorResponse(
                integration_key = sensor.integration_key,
                value = 'idle',
                correlation_id = None,
                timestamp = timezone.make_aware( datetime( 2026, 1, 1, 12, 0, 5 )),
                sensor = sensor,
                is_initial_observation = False,
            )
            await self.manager.add_to_sensor_history([ resp_same, resp_next ])
            count_after = await sync_to_async(
                SensorHistory.objects.filter( sensor = sensor ).count
            )()
            self.assertEqual( count_after, 3 )
            return

        self.run_async( async_test_logic() )
        return

