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
            self._hass_state( 'switch.porch' ),
        ])
        self.assertEqual( groups, { 'porch': [ 'light.porch', 'switch.porch' ] })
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
            'switchlinc_relay_18_36_41': [ 'light.switchlinc_relay_18_36_41', 'switch.switchlinc_relay_18_36_41' ],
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

    def _group( self, hass_state_list, entity_id_to_ha_device, imported_entity_id_to_device_id = None ):
        result = HassDeviceGrouper.group(
            hass_entity_id_to_state = { x.entity_id: x for x in hass_state_list },
            imported_entity_id_to_device_id = imported_entity_id_to_device_id,
            entity_registry = HassEntityRegistry( entity_id_to_device = entity_id_to_ha_device ),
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
