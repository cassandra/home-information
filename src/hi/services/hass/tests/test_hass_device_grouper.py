import logging

from django.test import SimpleTestCase

from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.hass_device_grouper import HassDeviceGrouper

logging.disable( logging.CRITICAL )


class TestHassDeviceGrouper( SimpleTestCase ):

    def _hass_state( self, entity_id, **attributes ):
        return HassConverter.create_hass_state({
            'entity_id': entity_id,
            'state': 'on',
            'attributes': attributes,
        })

    def _group( self, hass_state_list, include_filter = None, imported_entity_id_to_device_id = None ):
        device_id_to_device = HassDeviceGrouper.group(
            hass_entity_id_to_state = { x.entity_id: x for x in hass_state_list },
            include_filter = include_filter,
            imported_entity_id_to_device_id = imported_entity_id_to_device_id,
        )
        return {
            device_id: sorted( x.entity_id for x in hass_device.hass_state_list )
            for device_id, hass_device in device_id_to_device.items()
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
