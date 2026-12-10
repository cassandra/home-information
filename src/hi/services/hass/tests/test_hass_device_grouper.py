import logging

from django.test import SimpleTestCase

from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.hass_device_grouper import HassDeviceGrouper
from hi.services.hass.hass_models import HassDeviceInfo, HassEntityRegistry

logging.disable( logging.CRITICAL )


class TestHassDeviceGrouper( SimpleTestCase ):

    def _hass_state( self, entity_id, **attributes ):
        return HassConverter.create_hass_state({
            'entity_id': entity_id,
            'state': 'on',
            'attributes': attributes,
        })

    def _group( self, hass_state_list, include_filter = None, imported_entity_id_to_device_id = None ):
        grouping_result = HassDeviceGrouper.group(
            hass_entity_id_to_state = { x.entity_id: x for x in hass_state_list },
            include_filter = include_filter,
            imported_entity_id_to_device_id = imported_entity_id_to_device_id,
        )
        return {
            device_id: sorted( x.entity_id for x in hass_device.hass_state_list )
            for device_id, hass_device in grouping_result.device_id_to_device.items()
        }

    def test_states_with_same_insteon_address_form_one_device( self ):
        groups = self._group([
            self._hass_state( 'switch.keypad_main', insteon_address = '71.83.8B' ),
            self._hass_state( 'switch.keypad_button_a', insteon_address = '71.83.8B' ),
            self._hass_state( 'switch.other', insteon_address = '11.22.33' ),
        ])
        self.assertEqual( groups, {
            'insteon:71.83.8b': [ 'switch.keypad_button_a', 'switch.keypad_main' ],
            'insteon:11.22.33': [ 'switch.other' ],
        })
        return

    def test_insteon_state_is_not_absorbed_by_name_match( self ):
        # The non-Insteon state comes first: before the rules were
        # separated, the Insteon state could join its name device.
        groups = self._group([
            self._hass_state( 'sensor.door_battery' ),
            self._hass_state( 'binary_sensor.door', insteon_address = '2D.6F.D5' ),
        ])
        self.assertEqual( groups, {
            'door': [ 'sensor.door_battery' ],
            'insteon:2d.6f.d5': [ 'binary_sensor.door' ],
        })
        return

    def test_same_name_in_different_domains_forms_one_device( self ):
        groups = self._group([
            self._hass_state( 'light.porch' ),
            self._hass_state( 'binary_sensor.porch' ),
        ])
        self.assertEqual( groups, { 'porch': [ 'binary_sensor.porch', 'light.porch' ] })
        return

    def test_known_suffix_joins_base_name_in_either_order( self ):
        for entity_id_list in ( [ 'light.kitchen', 'sensor.kitchen_temperature' ],
                                [ 'sensor.kitchen_temperature', 'light.kitchen' ] ):
            with self.subTest( order = entity_id_list ):
                groups = self._group([ self._hass_state( x ) for x in entity_id_list ])
                self.assertEqual( groups, { 'kitchen': [ 'light.kitchen', 'sensor.kitchen_temperature' ] })
            continue
        return

    def test_unknown_suffix_stays_separate( self ):
        groups = self._group([
            self._hass_state( 'sensor.cart_status' ),
            self._hass_state( 'sensor.cart_raid' ),
        ])
        self.assertEqual( groups, {
            'cart': [ 'sensor.cart_status' ],
            'cart_raid': [ 'sensor.cart_raid' ],
        })
        return

    def test_filtered_states_are_not_grouped( self ):
        hass_state_list = [
            self._hass_state( 'light.porch' ),
            self._hass_state( 'automation.porch' ),
            self._hass_state( 'sensor.porch_temperature', device_class = 'temperature' ),
        ]
        with self.subTest( include_filter = None ):
            self.assertEqual( self._group( hass_state_list ), {
                'porch': [ 'light.porch', 'sensor.porch_temperature' ],
            })
        with self.subTest( include_filter = 'light' ):
            self.assertEqual( self._group( hass_state_list, include_filter = 'light' ), {
                'porch': [ 'light.porch' ],
            })
        return

    def test_imported_states_keep_their_owning_device( self ):
        # The SwitchLinc case: a light wrapper (no Insteon address) and
        # the Insteon switch were imported together under a name key.
        # (The light is dropped: no registry, so the switch/light
        # fallback applies.)
        groups = self._group(
            [
                self._hass_state( 'light.switchlinc_relay_18_36_41' ),
                self._hass_state( 'switch.switchlinc_relay_18_36_41', insteon_address = '18.36.41' ),
            ],
            imported_entity_id_to_device_id = {
                'light.switchlinc_relay_18_36_41': 'switchlinc_relay_18_36_41',
                'switch.switchlinc_relay_18_36_41': 'switchlinc_relay_18_36_41',
            },
        )
        self.assertEqual( groups, {
            'switchlinc_relay_18_36_41': [ 'switch.switchlinc_relay_18_36_41' ],
        })
        return

    def test_restored_state_without_insteon_address_keeps_insteon_device( self ):
        groups = self._group(
            [ self._hass_state( 'binary_sensor.open_close_sensor_2d_6f_d5', restored = True ) ],
            imported_entity_id_to_device_id = {
                'binary_sensor.open_close_sensor_2d_6f_d5': 'insteon:2d.6f.d5',
            },
        )
        self.assertEqual( groups, {
            'insteon:2d.6f.d5': [ 'binary_sensor.open_close_sensor_2d_6f_d5' ],
        })
        return

    def test_new_state_joins_imported_device_with_same_insteon_id( self ):
        groups = self._group(
            [
                self._hass_state( 'switch.keypad_main', insteon_address = '71.83.8B' ),
                self._hass_state( 'switch.keypad_button_a', insteon_address = '71.83.8B' ),
            ],
            imported_entity_id_to_device_id = { 'switch.keypad_main': 'insteon:71.83.8b' },
        )
        self.assertEqual( groups, {
            'insteon:71.83.8b': [ 'switch.keypad_button_a', 'switch.keypad_main' ],
        })
        return


class TestHassDeviceGrouperHaDevices( SimpleTestCase ):
    """Grouping by Home Assistant's device registry."""

    SERVER_HEALTH_ENTITY_IDS = [
        'sensor.cart_status',
        'sensor.cart_raid',
        'sensor.cart_disks',
        'sensor.cart_cpu_temperature',
        'sensor.cart_disk_temperature',
        'sensor.cart_load',
        'binary_sensor.cart_connectivity',
    ]
    CART = HassDeviceInfo( ha_device_id = 'cartdev', name = 'cart' )
    DEN = HassDeviceInfo( ha_device_id = 'dendev', name = 'Den Light Switch' )

    def _hass_state( self, entity_id, **attributes ):
        return HassConverter.create_hass_state({
            'entity_id': entity_id,
            'state': 'on',
            'attributes': attributes,
        })

    def _group( self, hass_state_list, entity_id_to_ha_device, imported_entity_id_to_device_id = None,
                include_filter = None ):
        result = HassDeviceGrouper.group(
            hass_entity_id_to_state = { x.entity_id: x for x in hass_state_list },
            include_filter = include_filter,
            imported_entity_id_to_device_id = imported_entity_id_to_device_id,
            entity_registry = HassEntityRegistry( is_available = True, entity_id_to_device = entity_id_to_ha_device ),
        )
        groups = {
            device_id: sorted( x.entity_id for x in hass_device.hass_state_list )
            for device_id, hass_device in result.device_id_to_device.items()
        }
        return result, groups

    def _den_states( self ):
        return [
            self._hass_state( 'light.switchlinc_relay_18_36_41' ),
            self._hass_state( 'light.switchlinc_relay_18_36_41_2' ),
            self._hass_state( 'switch.switchlinc_relay_18_36_41', insteon_address = '18.36.41' ),
        ]

    def test_new_ha_device_forms_one_device_named_after_it( self ):
        hass_state_list = [ self._hass_state( x ) for x in self.SERVER_HEALTH_ENTITY_IDS ]
        hass_state_list.append( self._hass_state( 'light.porch' ) )
        result, groups = self._group(
            hass_state_list,
            entity_id_to_ha_device = { x: self.CART for x in self.SERVER_HEALTH_ENTITY_IDS },
        )
        self.assertEqual( groups, {
            'hadevice:cartdev': sorted( self.SERVER_HEALTH_ENTITY_IDS ),
            'porch': [ 'light.porch' ],
        })
        self.assertEqual( result.device_id_to_device[ 'hadevice:cartdev' ].name, 'cart' )
        self.assertEqual( result.superseded_device_ids, set() )

    def test_new_ha_device_with_one_insteon_address_is_keyed_by_it( self ):
        den_state_list = self._den_states()
        _, groups = self._group(
            den_state_list,
            entity_id_to_ha_device = { x.entity_id: self.DEN for x in den_state_list },
        )
        self.assertEqual( groups, {
            'insteon:18.36.41': sorted( x.entity_id for x in den_state_list ),
        })

    def test_new_state_joins_entity_holding_the_rest_of_its_ha_device( self ):
        result, groups = self._group(
            [ self._hass_state( x ) for x in self.SERVER_HEALTH_ENTITY_IDS ],
            entity_id_to_ha_device = { x: self.CART for x in self.SERVER_HEALTH_ENTITY_IDS },
            imported_entity_id_to_device_id = { x: 'cart' for x in self.SERVER_HEALTH_ENTITY_IDS[:-1] },
        )
        self.assertEqual( groups, { 'cart': sorted( self.SERVER_HEALTH_ENTITY_IDS ) })
        self.assertEqual( result.superseded_device_ids, set() )

    def test_ha_device_split_over_several_entities_is_regrouped( self ):
        # Server Health as the name rules imported it: one entity per state.
        imported = {
            'sensor.cart_status': 'cart',
            'sensor.cart_raid': 'cart_raid',
            'sensor.cart_disks': 'cart_disks',
            'sensor.cart_cpu_temperature': 'cart_cpu',
            'sensor.cart_disk_temperature': 'cart_disk',
            'sensor.cart_load': 'cart_load',
            'binary_sensor.cart_connectivity': 'cart_connectivity',
        }
        result, groups = self._group(
            [ self._hass_state( x ) for x in self.SERVER_HEALTH_ENTITY_IDS ],
            entity_id_to_ha_device = { x: self.CART for x in self.SERVER_HEALTH_ENTITY_IDS },
            imported_entity_id_to_device_id = imported,
        )
        self.assertEqual( groups, { 'hadevice:cartdev': sorted( self.SERVER_HEALTH_ENTITY_IDS ) })
        self.assertEqual( result.superseded_device_ids, set( imported.values() ))

    def test_split_insteon_ha_device_is_regrouped_under_its_insteon_key( self ):
        den_state_list = self._den_states()
        result, groups = self._group(
            den_state_list,
            entity_id_to_ha_device = { x.entity_id: self.DEN for x in den_state_list },
            imported_entity_id_to_device_id = {
                'light.switchlinc_relay_18_36_41': 'switchlinc_relay_18_36_41',
                'switch.switchlinc_relay_18_36_41': 'switchlinc_relay_18_36_41',
                'light.switchlinc_relay_18_36_41_2': 'switchlinc_relay_18_36_41_2',
            },
        )
        self.assertEqual( groups, {
            'insteon:18.36.41': sorted( x.entity_id for x in den_state_list ),
        })
        self.assertEqual( result.superseded_device_ids, {
            'switchlinc_relay_18_36_41', 'switchlinc_relay_18_36_41_2',
        })

    def test_entity_holding_states_of_two_ha_devices_is_not_split( self ):
        result, groups = self._group(
            [ self._hass_state( 'light.kitchen' ), self._hass_state( 'sensor.kitchen_temperature' ) ],
            entity_id_to_ha_device = {
                'light.kitchen': HassDeviceInfo( ha_device_id = 'lightdev', name = 'Kitchen Light' ),
                'sensor.kitchen_temperature': HassDeviceInfo( ha_device_id = 'tempdev', name = 'Kitchen Sensor' ),
            },
            imported_entity_id_to_device_id = {
                'light.kitchen': 'kitchen',
                'sensor.kitchen_temperature': 'kitchen',
            },
        )
        self.assertEqual( groups, { 'kitchen': [ 'light.kitchen', 'sensor.kitchen_temperature' ] })
        self.assertEqual( result.superseded_device_ids, set() )

    def test_unavailable_state_of_imported_ha_device_keeps_its_key( self ):
        door_entity_id = 'binary_sensor.open_close_sensor_2d_6f_d5'
        _, groups = self._group(
            [ self._hass_state( door_entity_id, restored = True ) ],
            entity_id_to_ha_device = {
                door_entity_id: HassDeviceInfo( ha_device_id = 'doordev', name = 'Back Patio Door' ),
            },
            imported_entity_id_to_device_id = { door_entity_id: 'insteon:2d.6f.d5' },
        )
        self.assertEqual( groups, { 'insteon:2d.6f.d5': [ door_entity_id ] })

    def test_regroup_into_an_existing_owner_keeps_that_owner( self ):
        # The Insteon switch's entity is already keyed by its address,
        # so the regrouped device keeps it; only the other owner goes.
        hass_state_list = [
            self._hass_state( 'switch.switchlinc_relay_18_36_41', insteon_address = '18.36.41' ),
            self._hass_state( 'sensor.switchlinc_relay_18_36_41_power' ),
        ]
        result, groups = self._group(
            hass_state_list,
            entity_id_to_ha_device = { x.entity_id: self.DEN for x in hass_state_list },
            imported_entity_id_to_device_id = {
                'switch.switchlinc_relay_18_36_41': 'insteon:18.36.41',
                'sensor.switchlinc_relay_18_36_41_power': 'switchlinc_relay_18_36_41_power',
            },
        )
        self.assertEqual( groups, { 'insteon:18.36.41': sorted( x.entity_id for x in hass_state_list ) })
        self.assertEqual( result.superseded_device_ids, { 'switchlinc_relay_18_36_41_power' })

    def test_owner_also_holding_a_state_outside_the_ha_device_is_not_split( self ):
        kitchen_device = HassDeviceInfo( ha_device_id = 'kitchendev', name = 'Kitchen' )
        other_device = HassDeviceInfo( ha_device_id = 'otherdev', name = 'Other' )
        hass_state_list = [ self._hass_state( 'light.kitchen' ), self._hass_state( 'sensor.kitchen_x' ) ]
        imported = { 'light.kitchen': 'kitchen', 'sensor.kitchen_x': 'kitchen' }
        for label, entity_id_to_ha_device, include_filter, expected in (
                ( 'state with no HA device',
                  { 'light.kitchen': kitchen_device }, None,
                  [ 'light.kitchen', 'sensor.kitchen_x' ] ),
                ( 'state of another HA device, filtered out',
                  { 'light.kitchen': kitchen_device, 'sensor.kitchen_x': other_device }, 'light',
                  [ 'light.kitchen' ] ),
        ):
            with self.subTest( label ):
                result, groups = self._group(
                    hass_state_list,
                    entity_id_to_ha_device = entity_id_to_ha_device,
                    imported_entity_id_to_device_id = imported,
                    include_filter = include_filter,
                )
                self.assertEqual( groups, { 'kitchen': expected })
                self.assertEqual( result.superseded_device_ids, set() )
            continue

    def test_ha_device_with_an_owner_also_holding_another_device_is_left_alone( self ):
        hass_state_list = [
            self._hass_state( 'sensor.cart_status' ),
            self._hass_state( 'sensor.cart_raid' ),
            self._hass_state( 'light.desk' ),
        ]
        result, groups = self._group(
            hass_state_list,
            entity_id_to_ha_device = {
                'sensor.cart_status': self.CART,
                'sensor.cart_raid': self.CART,
                'light.desk': HassDeviceInfo( ha_device_id = 'deskdev', name = 'Desk' ),
            },
            imported_entity_id_to_device_id = {
                'sensor.cart_status': 'cart',
                'sensor.cart_raid': 'desk',
                'light.desk': 'desk',
            },
        )
        self.assertEqual( groups, { 'cart': [ 'sensor.cart_status' ], 'desk': [ 'light.desk', 'sensor.cart_raid' ] })
        self.assertEqual( result.superseded_device_ids, set() )

    def test_new_ha_device_with_several_insteon_addresses_is_keyed_by_ha_device( self ):
        hass_state_list = [
            self._hass_state( 'switch.hub_a', insteon_address = '11.11.11' ),
            self._hass_state( 'switch.hub_b', insteon_address = '22.22.22' ),
        ]
        _, groups = self._group(
            hass_state_list,
            entity_id_to_ha_device = { x.entity_id: self.DEN for x in hass_state_list },
        )
        self.assertEqual( groups, { 'hadevice:dendev': [ 'switch.hub_a', 'switch.hub_b' ] })


class TestHassDeviceGrouperSwitchWrappers( SimpleTestCase ):
    """One HA switch can also appear as a light (switch_as_x); only one
    state per load is grouped."""

    SWITCH = 'switch.fireplace'
    LIGHT = 'light.fireplace'
    FIREPLACE = HassDeviceInfo( ha_device_id = 'fireplacedev', name = 'Fireplace Light' )

    def _hass_state( self, entity_id ):
        return HassConverter.create_hass_state({ 'entity_id': entity_id, 'state': 'on', 'attributes': {} })

    def _group( self, entity_id_list, entity_registry, include_filter = None ):
        result = HassDeviceGrouper.group(
            hass_entity_id_to_state = { x: self._hass_state( x ) for x in entity_id_list },
            include_filter = include_filter,
            entity_registry = entity_registry,
        )
        groups = {
            device_id: sorted( x.entity_id for x in hass_device.hass_state_list )
            for device_id, hass_device in result.device_id_to_device.items()
        }
        return result, groups

    def _registry( self, wrapper_entity_ids = () ):
        return HassEntityRegistry(
            is_available = True,
            entity_id_to_device = { self.SWITCH: self.FIREPLACE, self.LIGHT: self.FIREPLACE },
            wrapper_entity_ids = frozenset( wrapper_entity_ids ),
        )

    def test_without_registry_a_light_beside_a_switch_is_dropped( self ):
        for entity_id_list in ( [ self.SWITCH, self.LIGHT ], [ self.LIGHT, self.SWITCH ] ):
            with self.subTest( order = entity_id_list ):
                result, groups = self._group( entity_id_list, HassEntityRegistry() )
                self.assertEqual( groups, { 'fireplace': [ self.SWITCH ] })
                self.assertEqual( result.duplicate_entity_ids, { self.LIGHT })
            continue

    def test_without_registry_a_light_alone_is_kept( self ):
        _, groups = self._group( [ 'light.dimmer' ], HassEntityRegistry() )
        self.assertEqual( groups, { 'dimmer': [ 'light.dimmer' ] })

    def test_with_registry_a_real_light_beside_a_switch_is_kept( self ):
        # E.g., a dimmer whose HA device also has a configuration switch.
        result, groups = self._group( [ self.SWITCH, self.LIGHT ], self._registry() )
        self.assertEqual( groups, { 'hadevice:fireplacedev': [ self.LIGHT, self.SWITCH ] })
        self.assertEqual( result.duplicate_entity_ids, set() )

    def test_wrapper_is_dropped_when_its_switch_is_grouped( self ):
        result, groups = self._group( [ self.SWITCH, self.LIGHT ], self._registry({ self.LIGHT }) )
        self.assertEqual( groups, { 'hadevice:fireplacedev': [ self.SWITCH ] })
        self.assertEqual( result.duplicate_entity_ids, { self.LIGHT })

    def test_wrapper_is_kept_when_its_switch_is_not_grouped( self ):
        for label, entity_id_list, include_filter in (
                ( 'switch filtered out', [ self.SWITCH, self.LIGHT ], 'light' ),
                ( 'switch absent', [ self.LIGHT ], None ),
        ):
            with self.subTest( label ):
                result, groups = self._group( entity_id_list, self._registry({ self.LIGHT }), include_filter )
                self.assertEqual( groups, { 'hadevice:fireplacedev': [ self.LIGHT ] })
                self.assertEqual( result.duplicate_entity_ids, set() )
            continue

