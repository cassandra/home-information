import logging
import threading
from datetime import timedelta
from unittest.mock import patch, AsyncMock, MagicMock
from asgiref.sync import sync_to_async

from django.db import connections
from django.utils import timezone

from hi.apps.alert.alert_manager import AlertManager
from hi.apps.alert.enums import AlarmLevel
import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.control.models import Controller
from hi.apps.entity.models import Entity, EntityState
from hi.apps.notify.notification_manager import NotificationManager
from hi.apps.security.enums import SecurityLevel, SecurityState
from hi.apps.security.security_manager import SecurityManager
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.transient_models import IntegrationKey
from hi.testing.base_test_case import BaseTestCase
from hi.testing.async_task_utils import AsyncTaskTestCase

from hi.apps.event.enums import EventClauseOperator, EventType
from hi.apps.event.event_manager import EventManager
from hi.apps.event.models import EventDefinition, EventClause, AlarmAction, ControlAction, EventHistory
from hi.apps.event.transient_models import EntityStateTransition, Event

logging.disable(logging.CRITICAL)


def create_test_sensor_response(value, timestamp, detail_attrs=None):
    """Helper function to create SensorResponse for tests."""
    integration_key = IntegrationKey(integration_id='test_id', integration_name='test_integration')
    return SensorResponse(
        integration_key=integration_key,
        value=value,
        timestamp=timestamp,
        detail_attrs=detail_attrs or {},
    )


class AsyncEventManagerTestCase(AsyncTaskTestCase):
    """Base class for async EventManager tests with proper infrastructure."""
    
    def setUp(self):
        super().setUp()
        # Reset EventManager singleton for each test
        EventManager._instance = None
        self.manager = EventManager()
        self.manager._was_initialized = False
        self.manager._event_definition_reload_needed = True
        # Clear any existing transitions from previous tests
        self.manager._recent_transitions.clear()
    
    async def create_test_entities_async(self):
        """Create test entities using async-safe patterns."""
        entity = await sync_to_async(Entity.objects.create)(
            name='Test Entity', 
            entity_type_str='CAMERA'
        )
        entity_state = await sync_to_async(EntityState.objects.create)(
            entity=entity,
            entity_state_type_str='ON_OFF'
        )
        return entity, entity_state
    
    async def create_test_event_definition_async(self, **kwargs):
        """Create test event definition using async-safe patterns."""
        defaults = {
            'name': 'Test Event',
            'event_type_str': 'SECURITY',
            'event_window_secs': 60,
            'dedupe_window_secs': 300,
            'integration_id': 'test_id',
            'integration_name': 'test_integration'
        }
        defaults.update(kwargs)
        return await sync_to_async(EventDefinition.objects.create)(**defaults)


class TestEventManagerSingleton(BaseTestCase):
    """Test EventManager singleton behavior - critical for system integrity."""

    def test_event_manager_singleton_instance(self):
        """Test that EventManager maintains singleton pattern."""
        manager1 = EventManager()
        manager2 = EventManager()
        
        self.assertIs(manager1, manager2)
        self.assertEqual(id(manager1), id(manager2))
        return

    def test_event_manager_initialization_state(self):
        """Test EventManager initialization creates required data structures."""
        # Get singleton instance and reset its initialization state for testing
        manager = EventManager()
        manager._was_initialized = False  # Reset for testing
        manager._event_definition_reload_needed = True  # Reset for testing
        
        # Should initialize internal data structures
        self.assertIsNotNone(manager._recent_transitions)
        self.assertIsNotNone(manager._recent_events)
        self.assertIsNotNone(manager._event_definitions_lock)
        self.assertFalse(manager._was_initialized)
        self.assertTrue(manager._event_definition_reload_needed)
        return


class TestEventManagerEventDefinitionLoading(BaseTestCase):
    """Test event definition loading and caching behavior."""

    def test_reload_loads_enabled_event_definitions_only(self):
        """Test reload() loads only enabled event definitions with proper relationships."""
        # Create enabled and disabled event definitions
        enabled_event_def = EventDefinition.objects.create(
            name='Enabled Event',
            event_type_str='SECURITY',
            event_window_secs=60,
            dedupe_window_secs=300,
            enabled=True,
            integration_id='test_id',
            integration_name='test_integration'
        )
        
        disabled_event_def = EventDefinition.objects.create(
            name='Disabled Event',
            event_type_str='SECURITY',
            event_window_secs=60,
            dedupe_window_secs=300,
            enabled=False,
            integration_id='test_id2',
            integration_name='test_integration2'
        )
        
        manager = EventManager()
        manager.reload()
        
        # Should only load enabled definitions
        loaded_ids = [ed.id for ed in manager._event_definitions]
        self.assertIn(enabled_event_def.id, loaded_ids)
        self.assertNotIn(disabled_event_def.id, loaded_ids)
        self.assertFalse(manager._event_definition_reload_needed)
        return

    def test_ensure_initialized_calls_reload_once(self):
        """Test ensure_initialized() calls reload exactly once."""
        manager = EventManager()
        
        with patch.object(manager, 'reload') as mock_reload:
            # First call should trigger reload
            manager.ensure_initialized()
            mock_reload.assert_called_once()
            
            # Second call should not trigger reload
            mock_reload.reset_mock()
            manager.ensure_initialized()
            mock_reload.assert_not_called()
        return

    def test_set_event_definition_reload_needed_marks_for_reload(self):
        """Test reload flag management for dynamic configuration updates."""
        manager = EventManager()
        manager._event_definition_reload_needed = False
        
        manager.set_event_definition_reload_needed()
        
        self.assertTrue(manager._event_definition_reload_needed)
        return


class TestEventManagerTransitionProcessing(AsyncEventManagerTestCase):
    """Test entity state transition processing and event detection."""

    def test_add_entity_state_transitions_processes_new_events(self):
        """Test processing entity state transitions generates appropriate events."""
        async def async_test_logic():
            # Create test data using sync_to_async
            entity = await sync_to_async(Entity.objects.create)(name='Test Entity', entity_type_str='CAMERA')
            entity_state = await sync_to_async(EntityState.objects.create)(
                entity=entity,
                entity_state_type_str='ON_OFF'
            )
            
            event_def = await sync_to_async(EventDefinition.objects.create)(
                name='Test Event',
                event_type_str='SECURITY',
                event_window_secs=60,
                dedupe_window_secs=300,
                integration_id='test_id',
                integration_name='test_integration'
            )
            
            await sync_to_async(EventClause.objects.create)(
                event_definition=event_def,
                entity_state=entity_state,
                value='on'
            )
            
            # Create sensor response and transition
            sensor_response = create_test_sensor_response(
                value='on',
                timestamp=timezone.now()
            )
            
            transition = EntityStateTransition(
                entity_state=entity_state,
                latest_sensor_response=sensor_response,
                previous_value='off'
            )
            
            manager = EventManager()
            
            with patch.object(manager, '_do_new_event_action') as mock_action, \
                 patch.object(manager, '_add_to_event_history') as mock_history:
                
                await manager.add_entity_state_transitions([transition])
                
                # Should process new events
                mock_action.assert_called_once()
                mock_history.assert_called_once()
                
                # Verify event was created and cached
                self.assertIn(event_def.id, manager._recent_events)
        
        self.run_async(async_test_logic())
        return

    def test_do_new_event_action_uses_async_security_accessor(self):
        """Regression for issue #404: _do_new_event_action runs on the event
        loop, so it must obtain SecurityManager via the async accessor (which
        wraps init in sync_to_async). The synchronous accessor runs a sync ORM
        query on the loop -- SecurityManager.ensure_initialized() swallows the
        resulting SynchronousOnlyOperation and forces security state DISABLED,
        so the defect is silent; we assert the accessor contract directly."""
        async def async_test_logic():
            manager = EventManager()
            security_manager = AsyncMock()
            security_manager.security_level = SecurityLevel.OFF

            # Sibling accessors truthy so we reach the security accessor; an
            # empty event list skips the (separately tested) alarm loop.
            with patch.object( manager, 'alert_manager_async',
                               new = AsyncMock( return_value = AsyncMock() )), \
                 patch.object( manager, 'controller_manager_async',
                               new = AsyncMock( return_value = AsyncMock() )), \
                 patch.object( manager, 'security_manager_async',
                               new = AsyncMock( return_value = security_manager )) as mock_async, \
                 patch.object( manager, 'security_manager' ) as mock_sync:

                await manager._do_new_event_action( event_list = [] )

            mock_async.assert_awaited_once()
            mock_sync.assert_not_called()

        self.run_async(async_test_logic())
        return

    def test_purge_old_transitions_removes_expired_entries(self):
        """Test transition queue cleanup removes old entries."""
        async def async_test_logic():
            entity = await sync_to_async(Entity.objects.create)(name='Test Entity', entity_type_str='CAMERA')
            entity_state = await sync_to_async(EntityState.objects.create)(
                entity=entity,
                entity_state_type_str='ON_OFF'
            )
            
            # Create old and new sensor responses  
            # NOTE: The purge logic has a bug - it uses .seconds instead of .total_seconds()
            # So we need to use a timedelta that triggers the bug correctly
            old_timestamp = timezone.now() - timedelta(minutes=10)  # Trigger purge via minutes component
            new_timestamp = timezone.now()
            
            old_sensor_response = create_test_sensor_response(
                value='on',
                timestamp=old_timestamp
            )
            
            new_sensor_response = create_test_sensor_response(
                value='off',
                timestamp=new_timestamp
            )
            
            old_transition = EntityStateTransition(
                entity_state=entity_state,
                latest_sensor_response=old_sensor_response,
                previous_value='off'
            )
            
            new_transition = EntityStateTransition(
                entity_state=entity_state,
                latest_sensor_response=new_sensor_response,
                previous_value='on'
            )
            
            manager = EventManager()
            manager._recent_transitions.extend([old_transition, new_transition])
            
            # Should purge old transitions but keep new ones
            manager._purge_old_transitions()
            
            self.assertEqual(len(manager._recent_transitions), 1)
            self.assertEqual(manager._recent_transitions[0], new_transition)
        
        self.run_async(async_test_logic())
        return


class TestEventManagerEventDetection(AsyncEventManagerTestCase):
    """Test multi-clause event detection and timing window logic."""

    def test_create_event_if_detected_single_clause_match(self):
        """Test single clause event detection within timing window."""
        async def async_test_logic():
            entity = await sync_to_async(Entity.objects.create)(name='Test Entity', entity_type_str='CAMERA')
            entity_state = await sync_to_async(EntityState.objects.create)(
                entity=entity,
                entity_state_type_str='ON_OFF'
            )
            
            event_def = await sync_to_async(EventDefinition.objects.create)(
                name='Test Event',
                event_type_str='SECURITY',
                event_window_secs=60,
                dedupe_window_secs=300,
                integration_id='test_id',
                integration_name='test_integration'
            )
            
            await sync_to_async(EventClause.objects.create)(
                event_definition=event_def,
                entity_state=entity_state,
                value='on'
            )
            
            # Create recent transition
            sensor_response = create_test_sensor_response(
                value='on',
                timestamp=timezone.now()
            )
            
            transition = EntityStateTransition(
                entity_state=entity_state,
                latest_sensor_response=sensor_response,
                previous_value='off'
            )
            
            self.manager._recent_transitions.append(transition)
            
            # Should detect event
            event = await sync_to_async(self.manager._create_event_if_detected)(event_def)
            
            self.assertIsInstance(event, Event)
            self.assertEqual(event.event_definition, event_def)
            self.assertEqual(len(event.sensor_response_list), 1)
            self.assertEqual(event.sensor_response_list[0], sensor_response)
        
        self.run_async(async_test_logic())
        return

    def test_create_event_if_detected_multi_clause_all_satisfied(self):
        """Test multi-clause event detection when all clauses satisfied within window."""
        async def async_test_logic():
            # Create two entities for multi-clause event
            entity1 = await sync_to_async(Entity.objects.create)(name='Entity 1', entity_type_str='CAMERA')
            entity_state1 = await sync_to_async(EntityState.objects.create)(
                entity=entity1,
                entity_state_type_str='ON_OFF'
            )
            
            entity2 = await sync_to_async(Entity.objects.create)(name='Entity 2', entity_type_str='SENSOR')
            entity_state2 = await sync_to_async(EntityState.objects.create)(
                entity=entity2,
                entity_state_type_str='DETECTED'
            )
            
            event_def = await self.create_test_event_definition_async(
                name='Multi-Clause Event'
            )
            
            # Create two clauses
            await sync_to_async(EventClause.objects.create)(
                event_definition=event_def,
                entity_state=entity_state1,
                value='on'
            )
            await sync_to_async(EventClause.objects.create)(
                event_definition=event_def,
                entity_state=entity_state2,
                value='detected'
            )
            
            # Create transitions for both clauses within window
            current_time = timezone.now()
            
            sensor_response1 = create_test_sensor_response(
                value='on',
                timestamp=current_time - timedelta(seconds=30)
            )
            
            sensor_response2 = create_test_sensor_response(
                value='detected',
                timestamp=current_time
            )
            
            transition1 = EntityStateTransition(
                entity_state=entity_state1,
                latest_sensor_response=sensor_response1,
                previous_value='off'
            )
            
            transition2 = EntityStateTransition(
                entity_state=entity_state2,
                latest_sensor_response=sensor_response2,
                previous_value='clear'
            )
            
            self.manager._recent_transitions.extend([transition1, transition2])
            
            # Should detect event with both sensor responses
            event = await sync_to_async(self.manager._create_event_if_detected)(event_def)
            
            self.assertIsInstance(event, Event)
            self.assertEqual(len(event.sensor_response_list), 2)
        
        self.run_async(async_test_logic())
        return

    def test_create_event_if_detected_timing_window_constraint(self):
        """Test event detection respects timing window constraints."""
        async def async_test_logic():
            entity = await sync_to_async(Entity.objects.create)(name='Test Entity', entity_type_str='CAMERA')
            entity_state = await sync_to_async(EntityState.objects.create)(
                entity=entity,
                entity_state_type_str='ON_OFF'
            )
            
            event_def = await sync_to_async(EventDefinition.objects.create)(
                name='Test Event',
                event_type_str='SECURITY',
                event_window_secs=30,  # Short window
                dedupe_window_secs=300,
                integration_id='test_id',
                integration_name='test_integration'
            )
            
            await sync_to_async(EventClause.objects.create)(
                event_definition=event_def,
                entity_state=entity_state,
                value='on'
            )
            
            # Create transition outside timing window
            old_timestamp = timezone.now() - timedelta(seconds=60)  # Outside 30-second window
            
            sensor_response = create_test_sensor_response(
                value='on',
                timestamp=old_timestamp
            )
            
            transition = EntityStateTransition(
                entity_state=entity_state,
                latest_sensor_response=sensor_response,
                previous_value='off'
            )
            
            manager = EventManager()
            manager._recent_transitions.append(transition)
            
            # Should NOT detect event due to timing constraint
            event = await sync_to_async(manager._create_event_if_detected)(event_def)
            
            self.assertFalse(event)
        
        self.run_async(async_test_logic())
        return


class TestEventManagerDeduplication(AsyncEventManagerTestCase):
    """Test event deduplication logic prevents duplicate events."""

    def test_has_recent_event_prevents_duplicate_within_window(self):
        """Test deduplication prevents events within dedupe window."""
        async def async_test_logic():
            event_def = await self.create_test_event_definition_async()
            
            # Create recent event
            sensor_response = create_test_sensor_response('test', timezone.now())
            recent_event = Event(
                event_definition=event_def,
                sensor_response_list=[sensor_response]
            )
            
            self.manager._recent_events[event_def.id] = recent_event
            
            # Should detect recent event within dedupe window
            has_recent = self.manager._has_recent_event(event_def)
            
            self.assertTrue(has_recent)
        
        self.run_async(async_test_logic())
        return

    def test_has_recent_event_allows_after_dedupe_window(self):
        """Test deduplication allows events after dedupe window expires."""
        async def async_test_logic():
            event_def = await self.create_test_event_definition_async(
                dedupe_window_secs=60  # Short dedupe window
            )
            
            # Create old event (simulate by manipulating timestamp)
            old_timestamp = timezone.now() - timedelta(seconds=120)
            
            # Manually create event with old timestamp
            old_sensor_response = create_test_sensor_response('test', old_timestamp)
            old_event = Event(
                event_definition=event_def,
                sensor_response_list=[old_sensor_response]
            )
            self.manager._recent_events[event_def.id] = old_event
            
            # Should NOT have recent event (outside dedupe window)
            has_recent = self.manager._has_recent_event(event_def)
            
            self.assertFalse(has_recent)
        
        self.run_async(async_test_logic())
        return


class TestEventManagerEventActions(AsyncEventManagerTestCase):
    """Test event action execution (alarms and control actions)."""

    def test_do_new_event_action_creates_alarms_for_matching_security_level(self):
        """Test alarm creation for events matching current security level."""
        async def async_test_logic():
            # Setup known database state
            entity, entity_state = await self.create_test_entities_async()
            event_def = await self.create_test_event_definition_async()
            
            # Create alarm action for HIGH security level
            _ = await sync_to_async(AlarmAction.objects.create)(
                event_definition=event_def,
                security_level_str='HIGH',
                alarm_level_str='CRITICAL',
                alarm_lifetime_secs=3600
            )
            
            sensor_response = create_test_sensor_response(
                value='on',
                timestamp=timezone.now(),
                detail_attrs={'test': 'data'}
            )
            
            event = Event(
                event_definition=event_def,
                sensor_response_list=[sensor_response]
            )
            
            # Mock external managers but let database operations proceed normally
            mock_alert_manager = AsyncMock()
            mock_controller_manager = AsyncMock()
            
            # Security level HIGH (via the async accessor) matches the alarm action
            mock_security_manager = MagicMock()
            mock_security_manager.security_level = SecurityLevel.HIGH

            with patch.object(self.manager, 'alert_manager_async', return_value=mock_alert_manager), \
                 patch.object(self.manager, 'controller_manager_async', return_value=mock_controller_manager), \
                 patch.object(self.manager, 'security_manager_async', return_value=mock_security_manager):

                # Call method under test - let it use real database operations
                await self.manager._do_new_event_action([event])
                
                # Examine the results - should have called alert manager with correct alarm
                mock_alert_manager.upsert_alarm_async.assert_called_once()
                alarm_call_args = mock_alert_manager.upsert_alarm_async.call_args[0][0]
                self.assertEqual(alarm_call_args.title, 'Test Event')
                self.assertEqual(alarm_call_args.alarm_level, AlarmLevel.CRITICAL)

        self.run_async(async_test_logic())
        return

    def test_do_new_event_action_eager_loads_controller_for_control_actions(self):
        """Regression for issue #404 (same class of bug): _do_new_event_action
        runs on the event loop, so the ControlAction.controller FK must be
        eager-loaded. Without select_related('controller'), reading
        control_action.controller triggers a synchronous ORM query on the loop
        -- a SynchronousOnlyOperation that (unlike the security path) is not
        swallowed and would propagate out of the event action."""
        async def async_test_logic():
            entity, entity_state = await self.create_test_entities_async()
            event_def = await self.create_test_event_definition_async()

            controller = await sync_to_async(Controller.objects.create)(
                name='Test Controller',
                entity_state=entity_state,
                controller_type_str='DEFAULT',
                integration_id='ctrl_id',
                integration_name='ctrl_integration',
            )
            await sync_to_async(ControlAction.objects.create)(
                event_definition=event_def,
                controller=controller,
                value='on',
            )

            sensor_response = create_test_sensor_response(value='on', timestamp=timezone.now())
            event = Event(event_definition=event_def, sensor_response_list=[sensor_response])

            mock_controller_manager = AsyncMock()
            mock_security_manager = MagicMock()
            mock_security_manager.security_level = SecurityLevel.HIGH

            with patch.object(self.manager, 'alert_manager_async', return_value=AsyncMock()), \
                 patch.object(self.manager, 'controller_manager_async', return_value=mock_controller_manager), \
                 patch.object(self.manager, 'security_manager_async', return_value=mock_security_manager):

                # Reading control_action.controller below must not issue a sync
                # ORM query on the loop -- select_related makes it loop-safe.
                await self.manager._do_new_event_action([event])

            mock_controller_manager.do_control_async.assert_awaited_once()
            _, kwargs = mock_controller_manager.do_control_async.call_args
            self.assertEqual(kwargs['controller'], controller)

        self.run_async(async_test_logic())
        return

    def test_do_new_event_action_skips_alarms_for_mismatched_security_level(self):
        """Test alarm creation skipped when security level doesn't match."""
        async def async_test_logic():
            # Setup known database state
            event_def = await self.create_test_event_definition_async()
            
            # Create alarm action for HIGH security level
            _ = await sync_to_async(AlarmAction.objects.create)(
                event_definition=event_def,
                security_level_str='HIGH',
                alarm_level_str='CRITICAL',
                alarm_lifetime_secs=3600
            )
            
            sensor_response = create_test_sensor_response('test', timezone.now())
            
            event = Event(
                event_definition=event_def,
                sensor_response_list=[sensor_response]
            )
            
            # Mock external managers but let database operations proceed normally
            mock_alert_manager = AsyncMock()

            # Security level LOW (via the async accessor) doesn't match the alarm action
            mock_security_manager = MagicMock()
            mock_security_manager.security_level = SecurityLevel.LOW

            with patch.object(self.manager, 'alert_manager_async', return_value=mock_alert_manager), \
                 patch.object(self.manager, 'controller_manager_async'), \
                 patch.object(self.manager, 'security_manager_async', return_value=mock_security_manager):

                # Call method under test - let it use real database operations
                await self.manager._do_new_event_action([event])
                
                # Examine the results - should NOT have called alert manager
                mock_alert_manager.upsert_alarm_async.assert_not_called()
        
        self.run_async(async_test_logic())
        return


class TestEventManagerEventHistory(AsyncEventManagerTestCase):
    """Test event history creation and persistence."""

    def test_add_to_event_history_creates_database_records(self):
        """Test event history creation stores events in database."""
        async def async_test_logic():
            event_def = await self.create_test_event_definition_async()
            
            event_timestamp = timezone.now()
            
            # Mock sensor response with specific timestamp
            sensor_response = create_test_sensor_response(
                value='test',
                timestamp=event_timestamp
            )
            
            event = Event(
                event_definition=event_def,
                sensor_response_list=[sensor_response]
            )
            
            # Should create event history record
            await self.manager._add_to_event_history([event])
            
            # Verify database record was created using async-safe query
            history_queryset = EventHistory.objects.filter(event_definition=event_def)
            history_records = await sync_to_async(list)(history_queryset)
            self.assertEqual(len(history_records), 1)
            
            history_record = history_records[0]
            # Use async-safe attribute access
            history_event_def_id = await sync_to_async(lambda: history_record.event_definition_id)()
            self.assertEqual(history_event_def_id, event_def.id)
            self.assertEqual(history_record.event_datetime, event_timestamp)
        
        self.run_async(async_test_logic())
        return


class TestEventManagerHelperMethods(BaseTestCase):
    """Test EventManager helper methods and utilities."""

    def test_create_simple_alarm_event_definition_creates_complete_setup(self):
        """Test helper method creates event definition with clause and alarm actions."""
        entity = Entity.objects.create(name='Test Entity', entity_type_str='CAMERA')
        entity_state = EntityState.objects.create(
            entity=entity,
            entity_state_type_str='ON_OFF'
        )
        
        security_to_alarm_mapping = {
            SecurityLevel.HIGH: AlarmLevel.CRITICAL,
            SecurityLevel.LOW: AlarmLevel.WARNING
        }
        
        manager = EventManager()
        
        event_def = manager.create_simple_alarm_event_definition(
            name='Simple Alarm Event',
            event_type=EventType.SECURITY,
            entity_state=entity_state,
            value='on',
            security_to_alarm_level=security_to_alarm_mapping,
            event_window_secs=60,
            dedupe_window_secs=300,
            alarm_lifetime_secs=3600
        )
        
        # Should create event definition
        self.assertEqual(event_def.name, 'Simple Alarm Event')
        self.assertEqual(event_def.event_type, EventType.SECURITY)
        self.assertTrue(event_def.enabled)
        
        # Should create event clause
        clauses = event_def.event_clauses.all()
        self.assertEqual(clauses.count(), 1)
        self.assertEqual(clauses.first().entity_state, entity_state)
        self.assertEqual(clauses.first().value, 'on')
        
        # Should create alarm actions for each security level
        alarm_actions = event_def.alarm_actions.all()
        self.assertEqual(alarm_actions.count(), 2)
        
        action_levels = {action.security_level: action.alarm_level for action in alarm_actions}
        self.assertEqual(action_levels[SecurityLevel.HIGH], AlarmLevel.CRITICAL)
        self.assertEqual(action_levels[SecurityLevel.LOW], AlarmLevel.WARNING)
        
        # Should mark for reload
        self.assertTrue(manager._event_definition_reload_needed)
        return


class TestClauseMatchesOperatorDispatch(BaseTestCase):
    """Direct unit tests for the operator-dispatch in
    ``EventManager._clause_matches``. The EQ branch is covered
    end-to-end by ``test_create_event_if_detected_single_clause_match``
    — the value of this class is exercising the boundary semantics
    of the numeric operators (LT vs LTE off-by-one risk) and the
    defensive non-numeric path that prevents transient malformed
    readings from raising into the matcher."""

    def _clause( self, target_value : str, operator : EventClauseOperator ):
        clause = EventClause( value = target_value )
        clause.value_operator = operator
        return clause

    def test_lt_excludes_boundary( self ):
        clause = self._clause( '20', EventClauseOperator.LT )
        self.assertTrue( EventManager._clause_matches( '19', clause ) )
        self.assertFalse( EventManager._clause_matches( '20', clause ) )
        self.assertFalse( EventManager._clause_matches( '20.0', clause ) )
        return

    def test_lte_includes_boundary( self ):
        clause = self._clause( '20', EventClauseOperator.LTE )
        self.assertTrue( EventManager._clause_matches( '20', clause ) )
        self.assertTrue( EventManager._clause_matches( '19', clause ) )
        self.assertFalse( EventManager._clause_matches( '21', clause ) )
        return

    def test_gt_excludes_boundary( self ):
        clause = self._clause( '20', EventClauseOperator.GT )
        self.assertTrue( EventManager._clause_matches( '21', clause ) )
        self.assertFalse( EventManager._clause_matches( '20', clause ) )
        return

    def test_gte_includes_boundary( self ):
        clause = self._clause( '20', EventClauseOperator.GTE )
        self.assertTrue( EventManager._clause_matches( '20', clause ) )
        self.assertTrue( EventManager._clause_matches( '21', clause ) )
        self.assertFalse( EventManager._clause_matches( '19', clause ) )
        return

    def test_non_numeric_value_with_numeric_operator_does_not_raise( self ):
        # A transient malformed entity_state value must not crash the
        # event-detection loop. Silent False is correct.
        clause = self._clause( '20', EventClauseOperator.LT )
        self.assertFalse( EventManager._clause_matches( 'unknown', clause ) )
        self.assertFalse( EventManager._clause_matches( '', clause ) )
        return

    def test_neq_matches_non_target_string( self ):
        clause = self._clause( 'object_none', EventClauseOperator.NEQ )
        self.assertTrue( EventManager._clause_matches( 'object_person', clause ) )
        self.assertTrue( EventManager._clause_matches( 'object_car', clause ) )
        self.assertFalse( EventManager._clause_matches( 'object_none', clause ) )
        return

    def test_neq_does_not_parse_value_as_float( self ):
        # NEQ short-circuits before the float-parse path, so a
        # non-numeric stored value (the common case for object/state
        # comparisons) must match exactly without raising.
        clause = self._clause( 'object_none', EventClauseOperator.NEQ )
        self.assertTrue( EventManager._clause_matches( 'object_person', clause ) )
        return

    def test_in_matches_any_listed_value( self ):
        clause = self._clause( 'a,b,c', EventClauseOperator.IN )
        self.assertTrue( EventManager._clause_matches( 'a', clause ) )
        self.assertTrue( EventManager._clause_matches( 'b', clause ) )
        self.assertTrue( EventManager._clause_matches( 'c', clause ) )
        self.assertFalse( EventManager._clause_matches( 'd', clause ) )
        return

    def test_in_tolerates_whitespace_around_delimiters( self ):
        # The form may submit values with whitespace (`'a, b , c'`)
        # depending on how the operator hand-typed the list; the
        # matcher must trim consistently so the rule still fires.
        clause = self._clause( 'a, b , c', EventClauseOperator.IN )
        self.assertTrue( EventManager._clause_matches( 'a', clause ) )
        self.assertTrue( EventManager._clause_matches( 'b', clause ) )
        self.assertTrue( EventManager._clause_matches( 'c', clause ) )
        return

    def test_in_empty_list_matches_nothing_without_raising( self ):
        for raw in ( '', ',,', '   ,   ,' ):
            with self.subTest( raw = raw ):
                clause = self._clause( raw, EventClauseOperator.IN )
                self.assertFalse(
                    EventManager._clause_matches( 'anything', clause ),
                )
            continue
        return


class TestEventManagerSecurityBoundaryDeduplication(AsyncEventManagerTestCase):
    """Test deduplication behavior across security state/level boundaries."""

    def setUp(self):
        super().setUp()
        EventManager._instance = None
        AlertManager._instance = None
        SecurityManager._instance = None
        NotificationManager._instance = None
        self.manager = EventManager()
        self.alert_manager = AlertManager()
        self.security_manager = SecurityManager()
        # Mark initialized so SecurityManager uses the state set directly
        # in each test without reading Redis or time-of-day settings.
        self.security_manager._was_initialized = True
        self.alert_manager.ensure_initialized()
        NotificationManager().ensure_initialized()
        return

    def tearDown(self):
        datetimeproxy.reset()
        EventManager._instance = None
        AlertManager._instance = None
        SecurityManager._instance = None
        NotificationManager._instance = None
        super().tearDown()
        return

    async def _setup_security_rule_async(
            self,
            security_levels : list = None ) -> tuple:
        if security_levels is None:
            security_levels = [
                ( SecurityLevel.LOW, AlarmLevel.INFO ),
                ( SecurityLevel.HIGH, AlarmLevel.CRITICAL ),
            ]
        entity, entity_state = await self.create_test_entities_async()
        event_def = await self.create_test_event_definition_async(
            name = 'Door Opened',
            event_window_secs = 180,
            dedupe_window_secs = 300,
        )
        await sync_to_async(EventClause.objects.create)(
            event_definition = event_def,
            entity_state = entity_state,
            value = 'on',
        )
        for sec_level, alarm_level in security_levels:
            await sync_to_async(AlarmAction.objects.create)(
                event_definition = event_def,
                security_level_str = str(sec_level),
                alarm_level_str = str(alarm_level),
                alarm_lifetime_secs = 600,
            )
            continue
        return entity, entity_state, event_def

    def _make_transition(
            self,
            entity_state : EntityState,
            value        : str,
            timestamp ) -> EntityStateTransition:
        sensor_response = create_test_sensor_response(
            value = value,
            timestamp = timestamp,
        )
        return EntityStateTransition(
            entity_state = entity_state,
            latest_sensor_response = sensor_response,
            previous_value = 'off',
        )

    def _assert_disabled_match_does_not_suppress_alert_after_enabling(
            self,
            enabled_security_state : SecurityState,
            expected_alarm_level   : AlarmLevel ):
        async def async_test_logic():
            _, entity_state, _ = await self._setup_security_rule_async()
            base_time = timezone.now()
            datetimeproxy.set( base_time )

            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.DISABLED,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = base_time,
                ),
            ])
            self.assertEqual( len( self.alert_manager.unacknowledged_alert_list ), 0 )

            later_time = base_time + timedelta( seconds = 30 )
            datetimeproxy.set( later_time )
            self.security_manager.update_security_state_immediate(
                new_security_state = enabled_security_state,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = later_time,
                ),
            ])
            alerts = self.alert_manager.unacknowledged_alert_list
            self.assertEqual( len( alerts ), 1 )
            self.assertEqual( alerts[0].alarm_level, expected_alarm_level )

        self.run_async( async_test_logic() )
        return

    def test_disabled_match_does_not_suppress_alert_after_enabling_day(self):
        self._assert_disabled_match_does_not_suppress_alert_after_enabling(
            enabled_security_state = SecurityState.DAY,
            expected_alarm_level = AlarmLevel.INFO,
        )
        return

    def test_disabled_match_does_not_suppress_alert_after_enabling_night(self):
        self._assert_disabled_match_does_not_suppress_alert_after_enabling(
            enabled_security_state = SecurityState.NIGHT,
            expected_alarm_level = AlarmLevel.CRITICAL,
        )
        return

    def test_evening_fires_only_medium_alarm_action(self):
        async def async_test_logic():
            _, entity_state, _ = await self._setup_security_rule_async(
                security_levels = [
                    ( SecurityLevel.LOW, AlarmLevel.INFO ),
                    ( SecurityLevel.MEDIUM, AlarmLevel.WARNING ),
                    ( SecurityLevel.HIGH, AlarmLevel.CRITICAL ),
                ],
            )
            base_time = timezone.now()
            datetimeproxy.set( base_time )
            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.EVENING,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = base_time,
                ),
            ])
            alerts = self.alert_manager.unacknowledged_alert_list
            self.assertEqual( len( alerts ), 1 )
            self.assertEqual( alerts[0].alarm_level, AlarmLevel.WARNING )

        self.run_async( async_test_logic() )
        return

    def test_unrelated_transition_after_enabling_does_not_retrigger_disabled_match(self):
        async def async_test_logic():
            _, door_state, _ = await self._setup_security_rule_async()
            _, unrelated_state = await self.create_test_entities_async()
            base_time = timezone.now()
            datetimeproxy.set( base_time )

            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.DISABLED,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = door_state,
                    value = 'on',
                    timestamp = base_time,
                ),
            ])
            self.assertEqual( len( self.alert_manager.unacknowledged_alert_list ), 0 )

            # Switch to NIGHT within event_window_secs (180s) and deliver an
            # unrelated sensor transition; stale DISABLED transition must not fire.
            later_time = base_time + timedelta( seconds = 30 )
            datetimeproxy.set( later_time )
            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.NIGHT,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = unrelated_state,
                    value = 'on',
                    timestamp = later_time,
                ),
            ])
            self.assertEqual( len( self.alert_manager.unacknowledged_alert_list ), 0 )

        self.run_async( async_test_logic() )
        return

    def test_dedupe_remains_active_within_same_security_level(self):
        async def async_test_logic():
            _, entity_state, event_def = await self._setup_security_rule_async()
            base_time = timezone.now()
            datetimeproxy.set( base_time )

            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.DISABLED,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = base_time,
                ),
            ])
            t1 = base_time + timedelta( seconds = 10 )
            datetimeproxy.set( t1 )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = t1,
                ),
            ])
            disabled_history_count = await sync_to_async(
                EventHistory.objects.filter( event_definition = event_def ).count
            )()
            self.assertEqual( disabled_history_count, 1 )

            t2 = base_time + timedelta( seconds = 20 )
            datetimeproxy.set( t2 )
            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.DAY,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = t2,
                ),
            ])
            t3 = base_time + timedelta( seconds = 30 )
            datetimeproxy.set( t3 )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = t3,
                ),
            ])
            alerts = self.alert_manager.unacknowledged_alert_list
            self.assertEqual( len( alerts ), 1 )
            self.assertEqual( alerts[0].alarm_count, 1 )

            total_history_count = await sync_to_async(
                EventHistory.objects.filter( event_definition = event_def ).count
            )()
            self.assertEqual( total_history_count, 2 )

        self.run_async( async_test_logic() )
        return

    def test_change_to_disabled_keeps_dedupe(self):
        async def async_test_logic():
            _, entity_state, event_def = await self._setup_security_rule_async()
            base_time = timezone.now()
            datetimeproxy.set( base_time )

            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.DAY,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = base_time,
                ),
            ])

            later_time = base_time + timedelta( seconds = 30 )
            datetimeproxy.set( later_time )
            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.DISABLED,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = later_time,
                ),
            ])
            history_count = await sync_to_async(
                EventHistory.objects.filter( event_definition = event_def ).count
            )()
            self.assertEqual( history_count, 1 )

        self.run_async( async_test_logic() )
        return

    def test_day_to_night_allows_high_only_alarm_rule(self):
        async def async_test_logic():
            _, entity_state, _ = await self._setup_security_rule_async(
                security_levels = [ ( SecurityLevel.HIGH, AlarmLevel.CRITICAL ) ],
            )
            base_time = timezone.now()
            datetimeproxy.set( base_time )

            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.DAY,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = base_time,
                ),
            ])
            self.assertEqual( len( self.alert_manager.unacknowledged_alert_list ), 0 )

            later_time = base_time + timedelta( seconds = 30 )
            datetimeproxy.set( later_time )
            self.security_manager.update_security_state_immediate(
                new_security_state = SecurityState.NIGHT,
            )
            await self.manager.add_entity_state_transitions([
                self._make_transition(
                    entity_state = entity_state,
                    value = 'on',
                    timestamp = later_time,
                ),
            ])
            alerts = self.alert_manager.unacknowledged_alert_list
            self.assertEqual( len( alerts ), 1 )
            self.assertEqual( alerts[0].alarm_level, AlarmLevel.CRITICAL )

        self.run_async( async_test_logic() )
        return


class TestEventManagerRuleReloadOnModelChange(AsyncEventManagerTestCase):
    """Regression tests for issue #487: deleted or edited rules kept
    firing because EventManager only reloaded when the rule edit
    views called reload() explicitly. Rules changed through any
    other path (queryset delete, instance delete, ORM edit, admin)
    must take effect on the next transition batch. AsyncTaskTestCase
    is TransactionTestCase-based, so save/delete ``on_commit``
    callbacks execute for real in these tests."""

    async def _setup_rule_async(self, value='on', dedupe_window_secs=300):
        _, entity_state = await self.create_test_entities_async()
        event_def = await self.create_test_event_definition_async(
            name='Door Opened',
            event_window_secs=180,
            dedupe_window_secs=dedupe_window_secs,
        )
        clause = await sync_to_async(EventClause.objects.create)(
            event_definition=event_def,
            entity_state=entity_state,
            value=value,
        )
        return entity_state, event_def, clause

    def _make_transition(self, entity_state, value):
        return EntityStateTransition(
            entity_state=entity_state,
            latest_sensor_response=create_test_sensor_response(
                value=value,
                timestamp=timezone.now(),
            ),
            previous_value='off',
        )

    async def _add_and_collect_events(self, transitions):
        """Run add_entity_state_transitions with event actions mocked
        out; return the events that were detected."""
        manager = EventManager()
        with patch.object(manager, '_do_new_event_action') as mock_action, \
             patch.object(manager, '_add_to_event_history'):
            await manager.add_entity_state_transitions(transitions)
        mock_action.assert_called_once()
        return mock_action.call_args.kwargs['event_list']

    def test_queryset_delete_rule_no_longer_fires(self):
        """Issue #487 repro via the integration-cleanup path:
        EventDefinitionOperations deletes with a queryset delete and
        never notifies the manager."""
        async def async_test_logic():
            entity_state, event_def, _ = await self._setup_rule_async()
            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 1)

            await sync_to_async(
                lambda: EventDefinition.objects.filter(id=event_def.id).delete())()

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 0)
            return

        self.run_async(async_test_logic())
        return

    def test_instance_delete_rule_no_longer_fires(self):
        async def async_test_logic():
            entity_state, event_def, _ = await self._setup_rule_async()
            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 1)

            await sync_to_async(event_def.delete)()

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 0)
            return

        self.run_async(async_test_logic())
        return

    def test_clause_edit_takes_effect(self):
        async def async_test_logic():
            entity_state, _, clause = await self._setup_rule_async(value='on')
            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 1)

            clause.value = 'off'
            await sync_to_async(clause.save)()

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 0)

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'off')])
            self.assertEqual(len(events), 1)
            return

        self.run_async(async_test_logic())
        return

    def test_disabling_rule_takes_effect(self):
        async def async_test_logic():
            entity_state, event_def, _ = await self._setup_rule_async()
            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 1)

            event_def.enabled = False
            await sync_to_async(event_def.save)()

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 0)
            return

        self.run_async(async_test_logic())
        return

    def test_pre_edit_transition_does_not_fire_edited_rule(self):
        """A transition queued before an edit must not satisfy the
        edited rule when the next unrelated transition arrives."""
        async def async_test_logic():
            entity_state, _, clause = await self._setup_rule_async(value='on')
            _, other_state = await self.create_test_entities_async()

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'off')])
            self.assertEqual(len(events), 0)

            clause.value = 'off'
            await sync_to_async(clause.save)()

            events = await self._add_and_collect_events(
                [self._make_transition(other_state, 'on')])
            self.assertEqual(len(events), 0)

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'off')])
            self.assertEqual(len(events), 1)
            return

        self.run_async(async_test_logic())
        return

    def test_edited_rule_not_suppressed_by_pre_edit_dedupe(self):
        """The pre-edit firing's dedupe entry must not suppress the
        edited rule when the new triggering action is performed."""
        async def async_test_logic():
            entity_state, _, clause = await self._setup_rule_async(
                value='on', dedupe_window_secs=300)
            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 1)

            clause.value = 'off'
            await sync_to_async(clause.save)()

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'off')])
            self.assertEqual(len(events), 1)
            return

        self.run_async(async_test_logic())
        return

    def test_clauseless_definition_does_not_vacuously_match(self):
        """A definition whose clauses were deleted after it was loaded
        (prefetched) must not match: previously the fetched empty
        clause list fell through the match loop and matched any
        transition."""
        async def async_test_logic():
            entity_state, event_def, clause = await self._setup_rule_async()
            manager = EventManager()
            await sync_to_async(manager.reload)()
            loaded_def = manager._event_definitions[0]
            self.assertEqual(loaded_def.id, event_def.id)

            await sync_to_async(
                lambda: EventClause.objects.filter(id=clause.id).delete())()

            manager._recent_transitions.append(
                self._make_transition(entity_state, 'on'))
            event = await sync_to_async(manager._create_event_if_detected)(loaded_def)
            self.assertFalse(event)
            return

        self.run_async(async_test_logic())
        return

    def test_rule_model_changes_mark_reload_needed(self):
        """Saves/deletes of every rule model (definition, clause,
        alarm action) must flag the manager for reload."""
        async def async_test_logic():
            manager = EventManager()
            await sync_to_async(manager.reload)()
            self.assertFalse(manager._event_definition_reload_needed)

            entity_state, event_def, clause = await self._setup_rule_async()
            self.assertTrue(manager._event_definition_reload_needed)

            await sync_to_async(manager.reload)()
            self.assertFalse(manager._event_definition_reload_needed)

            await sync_to_async(AlarmAction.objects.create)(
                event_definition=event_def,
                security_level_str=str(SecurityLevel.HIGH),
                alarm_level_str=str(AlarmLevel.CRITICAL),
                alarm_lifetime_secs=600,
            )
            self.assertTrue(manager._event_definition_reload_needed)

            await sync_to_async(manager.reload)()
            self.assertFalse(manager._event_definition_reload_needed)

            await sync_to_async(lambda: clause.delete())()
            self.assertTrue(manager._event_definition_reload_needed)
            return

        self.run_async(async_test_logic())
        return

    def test_worker_thread_model_change_reloads_other_thread_manager(self):
        """Signals commit on the mutating thread, while EventManager is a
        process-wide Singleton shared across threads: a delete committed
        in another thread must still invalidate this manager's cache."""
        async def async_test_logic():
            entity_state, event_def, _ = await self._setup_rule_async()
            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 1)

            errors = []

            def delete_in_worker_thread():
                try:
                    EventDefinition.objects.filter(id=event_def.id).delete()
                except BaseException as exc:
                    errors.append(exc)
                finally:
                    connections.close_all()

            def run_thread():
                worker = threading.Thread(target=delete_in_worker_thread)
                worker.start()
                worker.join(timeout=5)
                self.assertFalse(worker.is_alive())

            await sync_to_async(run_thread, thread_sensitive=True)()
            self.assertEqual(errors, [])
            self.assertTrue(self.manager._event_definition_reload_needed)

            events = await self._add_and_collect_events(
                [self._make_transition(entity_state, 'on')])
            self.assertEqual(len(events), 0)
            return

        self.run_async(async_test_logic())
        return

    def test_concurrent_reload_preserves_reload_needed_flag(self):
        """A commit signal from another thread while reload() is in
        flight must not be cleared by reload() finishing and writing
        _event_definition_reload_needed = False."""
        manager = EventManager()
        manager.reload()
        self.assertFalse(manager._event_definition_reload_needed)

        reload_in_progress = threading.Event()
        setter_finished = threading.Event()
        errors = []
        original_prefetch = EventDefinition.objects.prefetch_related

        def slow_prefetch(*args, **kwargs):
            reload_in_progress.set()
            setter_finished.wait(timeout=0.05)
            return original_prefetch(*args, **kwargs)

        def commit_from_other_thread():
            try:
                reload_in_progress.wait(timeout=5)
                manager.set_event_definition_reload_needed()
            except BaseException as exc:
                errors.append(exc)
            finally:
                setter_finished.set()

        worker = threading.Thread(target=commit_from_other_thread)
        worker.start()
        try:
            with patch.object(EventDefinition.objects, 'prefetch_related', side_effect=slow_prefetch):
                manager.reload()
            worker.join(timeout=5)
        finally:
            setter_finished.set()
            worker.join(timeout=1)

        self.assertEqual(errors, [])
        self.assertTrue(manager._event_definition_reload_needed)
        return
