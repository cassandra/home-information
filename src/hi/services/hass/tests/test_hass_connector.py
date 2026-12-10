import json
import logging
import os
from unittest.mock import Mock, patch
from django.test import TestCase

from hi.apps.control.models import Controller
from hi.apps.entity.enums import EntityType
from hi.apps.attribute.enums import AttributeType, AttributeValueType
from hi.apps.entity.models import Entity, EntityAttribute
from hi.apps.sense.models import Sensor
from hi.integrations.connector.sync_result import IntegrationSyncResult
from hi.integrations.transient_models import IntegrationKey

from hi.services.hass.hass_connector import HassConnector
from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.hass_metadata import HassMetaData
from hi.services.hass.hass_models import HassDeviceInfo, HassEntityRegistry, HassState
from hi.services.hass.integration import HassGateway
from hi.testing.async_task_utils import AsyncTaskTestCase

logging.disable(logging.CRITICAL)


class TestHassConnectorInitialization(TestCase):
    """Test HassConnector initialization and basic setup"""
    
    def test_init_creates_instance_successfully(self):
        """Test HassConnector initialization"""
        synchronizer = HassConnector()
        self.assertIsInstance(synchronizer, HassConnector)
    
    def test_synchronization_lock_name_constant(self):
        """All integration synchronizers share a single process-wide
        sync lock name; the base class declares it and subclasses do
        not override."""
        self.assertEqual(HassConnector.SYNCHRONIZATION_LOCK_NAME, 'integrations_sync')
    
    def test_inherits_from_mixins(self):
        """Test that HassConnector inherits from required mixins"""
        synchronizer = HassConnector()

        # Should inherit from HassMixin
        self.assertTrue(hasattr(synchronizer, 'hass_manager'))


class TestHassConnectorSyncMethod(TestCase):
    """Test main sync() method with database transactions"""
    
    def setUp(self):
        self.synchronizer = HassConnector()
    
    @patch('hi.integrations.connector.integration_connector.ExclusionLockContext')
    @patch.object(HassConnector, '_sync_impl')
    def test_sync_handles_runtime_error(self, mock_sync_impl, mock_lock_context):
        """Test sync method handles RuntimeError exceptions"""
        # Mock RuntimeError in sync helper
        mock_sync_impl.side_effect = RuntimeError("Database connection failed")
        
        # Mock lock context manager properly
        mock_context = Mock()
        mock_context.__enter__ = Mock()
        mock_context.__exit__ = Mock(return_value=False)
        mock_lock_context.return_value = mock_context
        
        result = self.synchronizer.sync(is_initial_connect=True)
        
        # Verify error handling
        self.assertIn('Database connection failed', result.error_list[0])
    
    @patch('hi.integrations.connector.integration_connector.ExclusionLockContext')
    @patch.object(HassConnector, '_sync_impl')
    def test_sync_returns_error_result_on_exception(self, mock_sync_impl, mock_lock_context):
        """Test sync method returns proper error result when _sync_impl raises exception"""
        # Mock RuntimeError in sync helper
        mock_sync_impl.side_effect = RuntimeError("Database connection failed")
        
        # Mock lock context manager properly
        mock_context = Mock()
        mock_context.__enter__ = Mock()
        mock_context.__exit__ = Mock(return_value=False)
        mock_lock_context.return_value = mock_context
        
        result = self.synchronizer.sync(is_initial_connect=True)
        
        # Verify actual error result structure and content
        self.assertEqual(len(result.error_list), 1)
        self.assertIn('Database connection failed', result.error_list[0])
        self.assertEqual(len(result.info_list), 0)  # No success messages on error


class TestHassConnectorSyncHelper(TestCase):
    """Test _sync_impl method logic"""
    
    def setUp(self):
        self.synchronizer = HassConnector()
        
        # Mock hass_manager and dependencies
        self.mock_manager = Mock()
        self.mock_client = Mock()
        self.mock_manager.hass_client = self.mock_client
        self.mock_manager.include_filter = None


class TestHassConnectorStateConversion(TestCase):
    """Test HassConnector with real HASS API data"""
    
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Load real HASS API response data
        test_data_dir = os.path.join(os.path.dirname(__file__), 'data')
        try:
            with open(os.path.join(test_data_dir, 'hass-states.json'), 'r') as f:
                cls.real_hass_states_data = json.load(f)
        except FileNotFoundError:
            cls.real_hass_states_data = []
    
    def setUp(self):
        self.synchronizer = HassConnector()
    
    def test_real_data_entity_id_diversity(self):
        """Test that real HASS data contains diverse entity types for comprehensive testing"""
        if not self.real_hass_states_data:
            self.skipTest("No real HASS data available for testing")
        
        entity_ids = [entity['entity_id'] for entity in self.real_hass_states_data]
        
        # Extract domains
        domains = set()
        for entity_id in entity_ids:
            if '.' in entity_id:
                domain = entity_id.split('.', 1)[0]
                domains.add(domain)
        
        # Verify diverse entity types for sync testing
        expected_domains = ['camera', 'sensor', 'script']
        for expected_domain in expected_domains:
            self.assertIn(expected_domain, domains, 
                          f"Should have {expected_domain} entities for sync testing")
        
        # Verify substantial data for comprehensive sync testing
        self.assertGreaterEqual(len(entity_ids), 10, "Should have substantial entities for sync testing")


class TestHassConnectorTransactionBehavior(TestCase):
    """Test transaction handling and atomicity in sync operations"""
    
    def setUp(self):
        self.synchronizer = HassConnector()
    
    def test_sync_impl_isolates_single_device_failure(self):
        """One device's failure is reported and skipped; the other
        devices are still processed (Issue #422)."""
        with patch.object(self.synchronizer, 'hass_manager') as mock_hass_manager, \
             patch.object(self.synchronizer, '_get_existing_hass_entities') as mock_get_entities:

            mock_manager = Mock()
            mock_manager.hass_client = Mock()
            mock_manager.include_filter = None
            mock_manager.fetch_entity_registry.return_value = HassEntityRegistry()
            mock_hass_manager.return_value = mock_manager

            api_states = {
                'switch.broken': self._create_mock_hass_state('switch.broken', 'switch', 'on'),
                'switch.working': self._create_mock_hass_state('switch.working', 'switch', 'on'),
            }
            mock_manager.fetch_hass_states_from_api.return_value = api_states
            mock_get_entities.return_value = {}

            def create_entity(hass_device, result):
                if hass_device.device_id == 'broken':
                    raise Exception('Entity creation failed')
                result.created_list.append(hass_device.device_id)
                return Mock(spec=Entity)

            with patch.object(self.synchronizer, '_create_entity', side_effect=create_entity):
                result = self.synchronizer._sync_impl(is_initial_connect=True)

            self.assertEqual(result.created_list, ['working'])
            self.assertEqual(len(result.created_entities), 1)
            self.assertEqual(len(result.error_list), 1)
            self.assertIn('switch.broken', result.error_list[0])
            self.assertIn('Entity creation failed', result.error_list[0])
    
    def _create_mock_hass_state(self, entity_id, domain, state):
        """Helper to create mock HASS state for testing"""
        hass_state = Mock(spec=HassState)
        hass_state.entity_id = entity_id
        hass_state.domain = domain
        hass_state.state_value = state
        hass_state.entity_name_sans_prefix = entity_id.split('.', 1)[1]
        hass_state.entity_name_sans_suffix = hass_state.entity_name_sans_prefix
        hass_state.insteon_address = None
        hass_state.attributes = {}
        hass_state.device_class = None
        hass_state.friendly_name = None
        return hass_state


class HassSyncTestMixin:
    """Runs ``_sync_impl`` against given HA states (and, optionally,
    HA's device registry) with a mocked manager."""

    def _api_hass_state(self, entity_id, state='on', attributes=None):
        return HassConverter.create_hass_state({
            'entity_id': entity_id,
            'state': state,
            'attributes': attributes or {},
            'last_changed': '2026-01-01T00:00:00+00:00',
            'last_reported': '2026-01-01T00:00:00+00:00',
            'last_updated': '2026-01-01T00:00:00+00:00',
            'context': {'id': 'ctx', 'parent_id': None, 'user_id': None},
        })

    def _sync_with_states(self, synchronizer, hass_states, entity_id_to_ha_device=None, wrapper_entity_ids=(),
                          include_filter=None):
        mock_manager = Mock()
        mock_manager.hass_client = Mock()
        mock_manager.include_filter = include_filter
        mock_manager.should_add_alarm_events = False
        mock_manager.fetch_hass_states_from_api.return_value = {
            hass_state.entity_id: hass_state for hass_state in hass_states
        }
        # Registry data given means the registry was read; none means
        # it could not be, so grouping falls back to its heuristics.
        mock_manager.fetch_entity_registry.return_value = HassEntityRegistry(
            is_available=bool(entity_id_to_ha_device or wrapper_entity_ids),
            entity_id_to_device=entity_id_to_ha_device or {},
            wrapper_entity_ids=frozenset(wrapper_entity_ids),
        )
        with patch.object(synchronizer, 'hass_manager', return_value=mock_manager):
            return synchronizer._sync_impl(is_initial_connect=False)


class TestHassConnectorUnavailableImportedDevice(HassSyncTestMixin, TestCase):
    """Issue #422 / #507: HA restores an offline device's state
    without its integration attributes (no Insteon address, no fan
    substate attributes). The state must stay with the entity that
    imported it, with no conflict, and its existing models, history
    and Insteon address must be kept until the device is back."""

    def test_unavailable_door_without_insteon_address_keeps_its_entity(self):
        door_entity_id = 'binary_sensor.open_close_sensor_2d_79_55'
        synchronizer = HassConnector()
        imported = self._sync_with_states(synchronizer, [
            self._api_hass_state(door_entity_id, 'off', {
                'insteon_address': '2D.79.55',
                'device_class': 'door',
                'friendly_name': 'Garage Outer Door',
            }),
        ])
        door = imported.created_entities[0]
        self.assertEqual(door.integration_name, 'insteon:2d.79.55')

        result = self._sync_with_states(synchronizer, [
            self._api_hass_state(door_entity_id, 'unavailable', {
                'restored': True,
                'device_class': 'door',
                'friendly_name': 'Garage Outer Door',
            }),
            self._api_hass_state('switch.porch_light', 'on', {'friendly_name': 'Porch Light'}),
        ])

        self.assertEqual(result.error_list, [])
        self.assertEqual(result.conflict_list, [])
        self.assertEqual(result.removed_list, [])
        self.assertEqual(result.detached_list, [])
        self.assertEqual(len(result.created_list), 1)

        door.refresh_from_db()
        self.assertEqual(door.integration_name, 'insteon:2d.79.55')
        self.assertTrue(
            Sensor.objects.filter(entity_state__entity=door, integration_name=door_entity_id).exists()
        )
        self.assertTrue(door.attributes.filter(name=HassConverter.INSTEON_ADDRESS_ATTR_NAME).exists())
        self.assertFalse(
            Entity.objects.filter(integration_name='open_close_sensor_2d_79_55').exists()
        )

    def test_unavailable_fan_keeps_its_substate_models(self):
        """An unavailable fan loses the attributes that imply its
        substates; the update must not prune them or add a bare
        ``fan.x`` model in their place."""
        fan_entity_id = 'fan.bedroom_fan_aa_bb_cc'
        synchronizer = HassConnector()
        imported = self._sync_with_states(synchronizer, [
            self._api_hass_state(fan_entity_id, 'on', {
                'insteon_address': 'AA.BB.CC',
                'percentage': 50,
                'oscillating': False,
                'direction': 'forward',
                'friendly_name': 'Bedroom Fan',
            }),
        ])
        fan = imported.created_entities[0]
        controller_ids_before = set(
            Controller.objects.filter(entity_state__entity=fan).values_list('id', flat=True)
        )
        self.assertTrue(controller_ids_before)

        result = self._sync_with_states(synchronizer, [
            self._api_hass_state(fan_entity_id, 'unavailable', {
                'restored': True,
                'friendly_name': 'Bedroom Fan',
            }),
        ])

        self.assertEqual(result.conflict_list, [])
        self.assertEqual(result.created_list, [])
        self.assertEqual(result.removed_list, [])
        self.assertEqual(result.detached_list, [])
        self.assertEqual(
            set(Controller.objects.filter(entity_state__entity=fan).values_list('id', flat=True)),
            controller_ids_before,
        )
        self.assertTrue(Entity.objects.filter(id=fan.id, integration_name='insteon:aa.bb.cc').exists())


class TestHassConnectorHaDeviceRegroup(HassSyncTestMixin, TestCase):
    """Issue #507: an HA device whose states were imported one entity
    per state is regrouped into one entity. The old entities go
    through the normal removal (deleted, or detached when they hold
    user data) with no conflict reported."""

    CART_ENTITY_IDS = ['sensor.cart_status', 'sensor.cart_raid', 'sensor.cart_load']
    CART = HassDeviceInfo(ha_device_id='cartdev', name='cart')

    def test_split_ha_device_is_regrouped_into_one_entity(self):
        synchronizer = HassConnector()
        states = [self._api_hass_state(x) for x in self.CART_ENTITY_IDS]
        imported = self._sync_with_states(synchronizer, states)
        self.assertEqual(len(imported.created_entities), 3)
        entity_with_user_data = Entity.objects.get(integration_name='cart_raid')
        EntityAttribute.objects.create(
            entity=entity_with_user_data,
            name='Note',
            value='Rack 2',
            value_type_str=str(AttributeValueType.TEXT),
            attribute_type_str=str(AttributeType.CUSTOM),
        )

        result = self._sync_with_states(
            synchronizer,
            states,
            entity_id_to_ha_device={x: self.CART for x in self.CART_ENTITY_IDS},
        )

        self.assertEqual(result.error_list, [])
        self.assertEqual(result.conflict_list, [])
        self.assertEqual(result.created_list, ['cart'])
        self.assertEqual(len(result.removed_list), 2)
        self.assertEqual(len(result.detached_list), 1)

        regrouped = Entity.objects.get(integration_id=HassMetaData.integration_id, integration_name='hadevice:cartdev')
        self.assertEqual(
            set(Sensor.objects.filter(entity_state__entity=regrouped).values_list('integration_name', flat=True)),
            set(self.CART_ENTITY_IDS),
        )
        entity_with_user_data.refresh_from_db()
        self.assertIsNone(entity_with_user_data.integration_id)
        self.assertFalse(
            Entity.objects.filter(integration_name__in=['cart', 'cart_load']).exists()
        )


class TestHassConnectorSwitchWrappers(HassSyncTestMixin, TestCase):
    """HA can present one switch as a light too (switch_as_x), which
    gave HI two states controlling the same load."""

    SWITCH = 'switch.switchlinc_relay_18_36_cb'
    LIGHT = 'light.switchlinc_relay_18_36_cb'

    def _states(self, *entity_ids):
        return [self._api_hass_state(x, 'off', {'friendly_name': 'Fireplace Light'}) for x in entity_ids]

    def _same_ha_device(self, *entity_ids):
        return {x: HassDeviceInfo(ha_device_id='fireplacedev', name='Fireplace Light') for x in entity_ids}

    def _entity_state_keys(self, entity):
        return {
            tuple(sorted(
                [x.integration_name for x in entity_state.sensors.all()]
                + [x.integration_name for x in entity_state.controllers.all()]
            ))
            for entity_state in entity.states.all()
        }

    def test_wrapper_state_is_removed_from_existing_entity(self):
        # Reproduce an import from before wrappers were known: the
        # registry was read but listed no wrappers, so both came in.
        synchronizer = HassConnector()
        both = self._states(self.LIGHT, self.SWITCH)
        entity = self._sync_with_states(
            synchronizer, both, entity_id_to_ha_device=self._same_ha_device(self.LIGHT, self.SWITCH),
        ).created_entities[0]
        self.assertEqual(entity.states.count(), 2)

        result = self._sync_with_states(
            synchronizer,
            both,
            entity_id_to_ha_device=self._same_ha_device(self.LIGHT, self.SWITCH),
            wrapper_entity_ids={self.LIGHT},
        )

        self.assertEqual(result.conflict_list, [])
        self.assertEqual(self._entity_state_keys(entity), {(self.SWITCH, self.SWITCH)})

    def test_wrapper_is_the_load_when_its_switch_is_filtered_out(self):
        result = self._sync_with_states(
            HassConnector(),
            self._states(self.LIGHT, self.SWITCH),
            entity_id_to_ha_device=self._same_ha_device(self.LIGHT, self.SWITCH),
            wrapper_entity_ids={self.LIGHT},
            include_filter='light',
        )
        entity = result.created_entities[0]
        self.assertEqual(self._entity_state_keys(entity), {(self.LIGHT, self.LIGHT)})

    def test_skipped_wrapper_is_not_reported_as_filtered(self):
        result = self._sync_with_states(
            HassConnector(),
            self._states(self.LIGHT, self.SWITCH),
            entity_id_to_ha_device=self._same_ha_device(self.LIGHT, self.SWITCH),
            wrapper_entity_ids={self.LIGHT},
            include_filter='light\nswitch',
        )
        self.assertEqual(result.items_filtered_count, 0)

    def test_light_beside_switch_stays_out_when_registry_unavailable(self):
        synchronizer = HassConnector()
        entity = self._sync_with_states(synchronizer, self._states(self.SWITCH, self.LIGHT)).created_entities[0]
        self._sync_with_states(synchronizer, self._states(self.SWITCH, self.LIGHT))
        self.assertEqual(self._entity_state_keys(entity), {(self.SWITCH, self.SWITCH)})


class TestHassConnectorImportedStateOwners(TestCase):
    """The imported-state map hands each HA state to the one HI entity
    owning it; a state two entities claim is left for grouping to decide
    and the conflict guard to report."""

    def _make_entity(self, integration_name):
        entity = Entity.objects.create(
            name=integration_name,
            entity_type_str='LIGHT',
            integration_id=HassMetaData.integration_id,
            integration_name=integration_name,
        )
        return entity.states.create(name=integration_name, entity_state_type_str='ON_OFF')

    def test_state_claimed_by_two_entities_is_left_out(self):
        entity_state_a = self._make_entity('fan_a')
        entity_state_b = self._make_entity('fan_b')
        Sensor.objects.create(
            name='x', entity_state=entity_state_a, sensor_type_str='DISCRETE',
            integration_id=HassMetaData.integration_id, integration_name='switch.x',
        )
        Sensor.objects.create(
            name='y', entity_state=entity_state_a, sensor_type_str='DISCRETE',
            integration_id=HassMetaData.integration_id, integration_name='switch.y',
        )
        Controller.objects.create(
            name='x', entity_state=entity_state_b, controller_type_str='DISCRETE',
            integration_id=HassMetaData.integration_id, integration_name='switch.x',
        )

        self.assertEqual(HassConnector().load_imported_entity_id_to_device_id(), {'switch.y': 'fan_a'})


class TestHassConnectorErrorScenarios(TestCase):
    """Test comprehensive error handling scenarios"""
    
    def setUp(self):
        self.synchronizer = HassConnector()
    
    @patch.object(HassConnector, 'hass_manager')
    def test_sync_impl_handles_api_fetch_failure(self, mock_hass_manager):
        """Test sync helper handles API fetch failures"""
        # Mock manager with client that fails API fetch
        mock_manager = Mock()
        mock_manager.hass_client = Mock()
        mock_manager.include_filter = None
        mock_manager.fetch_hass_states_from_api.side_effect = Exception("API connection failed")
        mock_hass_manager.return_value = mock_manager
        
        with self.assertRaises(Exception) as context:
            self.synchronizer._sync_impl(is_initial_connect=True)
        
        self.assertEqual(str(context.exception), "API connection failed")
    
    @patch('hi.services.hass.hass_connector.HassDeviceGrouper.group')
    @patch.object(HassConnector, '_get_existing_hass_entities')
    @patch.object(HassConnector, 'hass_manager')
    def test_sync_impl_handles_converter_failure(
            self, mock_hass_manager, 
            mock_get_entities, mock_states_to_devices ):
        """Test sync helper handles converter failures"""
        # Setup mocks
        mock_manager = Mock()
        mock_manager.hass_client = Mock()
        mock_manager.include_filter = None
        mock_manager.fetch_hass_states_from_api.return_value = {'test': Mock()}
        mock_hass_manager.return_value = mock_manager
        
        mock_get_entities.return_value = {}
        
        # Mock converter failure
        mock_states_to_devices.side_effect = ValueError("Invalid state data format")
        
        with self.assertRaises(ValueError) as context:
            self.synchronizer._sync_impl(is_initial_connect=True)
        
        self.assertEqual(str(context.exception), "Invalid state data format")
    
    @patch('hi.services.hass.hass_connector.Entity.objects')
    def test_get_existing_entities_handles_database_error(self, mock_entity_objects):
        """Test _get_existing_hass_entities handles database errors"""
        # Mock database query failure
        mock_entity_objects.filter.side_effect = Exception("Database connection lost")
        
        result = IntegrationSyncResult(title='Test')
        
        with self.assertRaises(Exception) as context:
            self.synchronizer._get_existing_hass_entities(result)
        
        self.assertEqual(str(context.exception), "Database connection lost")


class TestHassConnectorMixinIntegration(TestCase):
    """Test integration with HassMixin"""

    def setUp(self):
        self.synchronizer = HassConnector()

    @patch('hi.services.hass.hass_mixins.HassManager')
    def test_hass_mixin_integration(self, mock_manager_class):
        """Test HassMixin integration provides hass_manager access"""
        mock_manager_instance = Mock()
        mock_manager_class.return_value = mock_manager_instance

        # Should be able to access hass_manager through mixin
        result = self.synchronizer.hass_manager()

        self.assertEqual(result, mock_manager_instance)


class TestHassConnectorSyncResultGrouping(TestCase):
    """Default-grouping behavior: entities are grouped by their
    ``EntityGroupType`` rollup label. Exercised here against
    HassGateway (which uses the framework default) — the same
    behavior applies to any integration that doesn't override
    group_entities_for_placement."""

    def setUp(self):
        self.synchronizer = HassGateway()

    def _entity(self, name, entity_type, integration_name):
        entity = Entity.objects.create(
            name=name,
            entity_type_str=str(entity_type),
            integration_id='hass',
            integration_name=integration_name,
        )
        return entity

    def test_groups_built_by_entity_group_alphabetical(self):
        """Group ordering is alphabetical by rollup label. LIGHT
        rolls up to AUTOMATION; MOTION_SENSOR to SECURITY."""
        entities = [
            self._entity('Kitchen Light', EntityType.LIGHT, 'light.kitchen'),
            self._entity('Hall Sensor', EntityType.MOTION_SENSOR, 'binary_sensor.hall'),
            self._entity('Bedroom Light', EntityType.LIGHT, 'light.bedroom'),
        ]
        placement_input = self.synchronizer.group_entities_for_placement(entities)

        self.assertEqual(placement_input.ungrouped_items, [])
        self.assertEqual(
            [group.label for group in placement_input.groups],
            ['Automation', 'Security'],
        )
        self.assertEqual(
            [item.label for item in placement_input.groups[0].items],
            ['Kitchen Light', 'Bedroom Light'],
        )
        self.assertEqual(
            [item.label for item in placement_input.groups[1].items],
            ['Hall Sensor'],
        )

    def test_unrecognized_type_falls_back_to_general(self):
        """Entities with an unrecognized entity_type_str resolve to
        EntityType.OTHER, which rolls up to EntityGroupType.GENERAL."""
        entity = Entity.objects.create(
            name='Mystery',
            entity_type_str='UNRECOGNIZED_FUTURE_TYPE',
            integration_id='hass',
            integration_name='sensor.mystery',
        )
        placement_input = self.synchronizer.group_entities_for_placement([entity])

        self.assertEqual(placement_input.ungrouped_items, [])
        self.assertEqual(len(placement_input.groups), 1)
        self.assertEqual(placement_input.groups[0].label, 'General')
        self.assertEqual(placement_input.groups[0].items[0].entity, entity)

    def test_empty_input_yields_empty_groups(self):
        placement_input = self.synchronizer.group_entities_for_placement([])
        self.assertEqual(placement_input.groups, [])
        self.assertEqual(placement_input.ungrouped_items, [])
        self.assertTrue(placement_input.is_empty())

    def test_item_key_uses_integration_key(self):
        entity = self._entity('Front Camera', EntityType.CAMERA, 'camera.front')
        placement_input = self.synchronizer.group_entities_for_placement([entity])
        self.assertEqual(placement_input.groups[0].items[0].key, 'hass:camera.front')


class TestHassConnectorCheckNeedsSync(HassSyncTestMixin, AsyncTaskTestCase):
    """Issue #283 — sync-check probe shape for Home Assistant.

    Pins the contract that the upstream key set is *post-allowlist*
    (so the count matches what Refresh would actually import) and
    that the comparison is over aggregated HassDevice ids.

    Uses real Entity rows for the HI side so the probe's
    ``Entity.objects.filter(...)`` query path is exercised end-to-end.
    Only the upstream HTTP boundary
    (``fetch_hass_states_from_api_async``) is mocked.
    """

    def _hass_key(self, name: str):
        return IntegrationKey(
            integration_id=HassMetaData.integration_id,
            integration_name=name,
        )

    def _make_hass_entities(self, integration_names):
        for name in integration_names:
            Entity.objects.create(
                name=f'HASS Device {name}',
                entity_type_str='LIGHT',
                integration_id=HassMetaData.integration_id,
                integration_name=name,
            )

    def _run_check(self, hass_states_payload, allowlist='', entity_id_to_ha_device=None):
        synchronizer = HassConnector()
        manager = Mock()
        manager.include_filter = allowlist

        async def fetch_states(verbose=True):
            return hass_states_payload

        async def fetch_registry():
            return HassEntityRegistry(
                is_available=bool(entity_id_to_ha_device),
                entity_id_to_device=entity_id_to_ha_device or {},
            )

        manager.fetch_hass_states_from_api_async = fetch_states
        manager.fetch_entity_registry_async = fetch_registry

        async def get_manager():
            return manager

        with patch.object(synchronizer, 'hass_manager_async', side_effect=get_manager):
            return self.run_async(synchronizer.check_needs_sync())

    def _hass_state(self, entity_id):
        """Build a minimal valid HassState via the converter helper."""
        return HassConverter.create_hass_state({
            'entity_id': entity_id,
            'state': 'on',
            'attributes': {},
            'last_changed': '2026-05-06T00:00:00+00:00',
            'last_updated': '2026-05-06T00:00:00+00:00',
            'last_reported': '2026-05-06T00:00:00+00:00',
            'context': {'id': '01', 'parent_id': None, 'user_id': None},
        })

    def test_check_agrees_with_sync_after_ha_device_regroup(self):
        cart = HassDeviceInfo(ha_device_id='cartdev', name='cart')
        entity_ids = ['sensor.cart_status', 'sensor.cart_raid']
        states = {x: self._hass_state(x) for x in entity_ids}
        device_map = {x: cart for x in entity_ids}
        self._sync_with_states(HassConnector(), list(states.values()))

        delta = self._run_check(hass_states_payload=states, entity_id_to_ha_device=device_map)
        self.assertEqual(delta.added, {self._hass_key('hadevice:cartdev')})
        self.assertEqual(delta.removed, {self._hass_key('cart'), self._hass_key('cart_raid')})

        self._sync_with_states(HassConnector(), list(states.values()), entity_id_to_ha_device=device_map)
        delta = self._run_check(hass_states_payload=states, entity_id_to_ha_device=device_map)
        self.assertFalse(delta.needs_sync)

    def test_in_sync_when_upstream_devices_match_hi(self):
        self._make_hass_entities(['kitchen', 'hall'])
        states = {
            'switch.kitchen': self._hass_state('switch.kitchen'),
            'switch.hall': self._hass_state('switch.hall'),
        }
        delta = self._run_check(
            hass_states_payload=states,
            allowlist='switch',
        )
        self.assertFalse(delta.needs_sync)

    def test_upstream_added_appears_in_delta(self):
        self._make_hass_entities(['kitchen', 'hall'])
        states = {
            'switch.kitchen': self._hass_state('switch.kitchen'),
            'switch.hall': self._hass_state('switch.hall'),
            'switch.garage': self._hass_state('switch.garage'),
        }
        delta = self._run_check(
            hass_states_payload=states,
            allowlist='switch',
        )
        self.assertEqual(delta.added, {self._hass_key('garage')})
        self.assertEqual(delta.removed, set())
        self.assertEqual(delta.added_names, {self._hass_key('garage'): 'garage'})

    def test_upstream_removed_appears_in_delta(self):
        self._make_hass_entities(['kitchen', 'hall'])
        states = {
            'switch.kitchen': self._hass_state('switch.kitchen'),
        }
        delta = self._run_check(
            hass_states_payload=states,
            allowlist='switch',
        )
        self.assertEqual(delta.added, set())
        self.assertEqual(delta.removed, {self._hass_key('hall')})

    def test_allowlist_filters_upstream_set(self):
        # HA exposes a switch and a sensor; allowlist only allows
        # switch. The sensor should not appear in the upstream set,
        # so a HI side without 'weather' is still in sync.
        self._make_hass_entities(['kitchen'])
        states = {
            'switch.kitchen': self._hass_state('switch.kitchen'),
            'sensor.weather': self._hass_state('sensor.weather'),
        }
        delta = self._run_check(
            hass_states_payload=states,
            allowlist='switch',
        )
        self.assertFalse(delta.needs_sync)

    def test_returns_none_when_manager_not_ready(self):
        synchronizer = HassConnector()

        async def get_manager():
            return None

        with patch.object(synchronizer, 'hass_manager_async', side_effect=get_manager):
            result = self.run_async(synchronizer.check_needs_sync())

        self.assertIsNone(result)
