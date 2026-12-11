from datetime import datetime, timezone
from unittest.mock import patch

from django.test import SimpleTestCase

from hi.integrations.transient_models import IntegrationKey
from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.hass_models import HassApi
from hi.services.hass.monitors import HassMonitor


class TestHassMonitorSensorResponseMap( SimpleTestCase ):

    TIMESTAMP = datetime( 2026, 12, 2, 12, 0, 0, tzinfo = timezone.utc )

    def _key( self, name : str ) -> IntegrationKey:
        return IntegrationKey( integration_id = 'hass', integration_name = name )

    def _state( self, entity_id : str, state_value : str = 'x', **attributes ):
        return HassConverter.create_hass_state({
            'entity_id': entity_id,
            'state': state_value,
            'attributes': attributes,
            'last_changed': '2026-01-01T00:00:00+00:00',
            'last_reported': '2026-01-01T00:00:00+00:00',
            'last_updated': '2026-01-01T00:00:00+00:00',
            'context': { 'id': 'ctx', 'parent_id': None, 'user_id': None },
        })

    def _response_map( self, *hass_states ):
        return HassMonitor._to_sensor_response_map(
            id_to_hass_state_map = { x.entity_id: x for x in hass_states },
            timestamp = self.TIMESTAMP,
        )

    def test_one_response_per_value_skipping_empty(self):
        value_maps = {
            'light.kitchen': { self._key( 'light.kitchen' ): 'on',
                               self._key( 'light.kitchen.brightness' ): '' },
            'sensor.door': { self._key( 'sensor.door' ): 'open' },
        }
        states = { entity_id: self._state( entity_id ) for entity_id in value_maps }
        with patch.object( HassConverter, 'hass_state_to_sensor_value_map',
                           side_effect = lambda hass_state: value_maps[ hass_state.entity_id ] ):
            response_map = HassMonitor._to_sensor_response_map(
                id_to_hass_state_map = states,
                timestamp = self.TIMESTAMP,
            )
        self.assertEqual(
            { key.integration_name: ( response.value, response.timestamp )
              for key, response in response_map.items() },
            { 'light.kitchen': ( 'on', self.TIMESTAMP ),
              'sensor.door': ( 'open', self.TIMESTAMP ) },
        )

    def test_health_state_reading_carries_integration_attributes( self ):
        status = self._state(
            'sensor.cart_status', 'warning',
            **{ HassApi.DEVICE_CLASS_ATTR: HassApi.ENUM_DEVICE_CLASS,
                HassApi.OPTIONS_ATTR: [ 'ok', 'warning', 'error' ],
                HassApi.ICON_ATTR: 'mdi:server',
                HassApi.FRIENDLY_NAME_ATTR: 'cart Status',
                'status_detail': [ 'cpu_temp 83.0 >= 81.0', 'load 1.9 >= 1.8' ],
                'arrays': { 'md0': 'ok' },
                'time': None },
        )

        response = self._response_map( status )[ self._key( 'sensor.cart_status' ) ]

        # HA's standard attributes and empty values are left out;
        # lists of reasons are joined, nested values kept as JSON.
        self.assertEqual( response.detail_attrs, {
            'Status Detail': 'cpu_temp 83.0 >= 81.0; load 1.9 >= 1.8',
            'Arrays': '{"md0": "ok"}',
        })

    def test_non_health_state_reading_has_no_details( self ):
        mode = self._state(
            'sensor.cart_mode', 'eco',
            **{ HassApi.DEVICE_CLASS_ATTR: HassApi.ENUM_DEVICE_CLASS,
                HassApi.OPTIONS_ATTR: [ 'eco', 'boost' ],
                'detail': 'something' },
        )

        response = self._response_map( mode )[ self._key( 'sensor.cart_mode' ) ]

        self.assertIsNone( response.detail_attrs )
