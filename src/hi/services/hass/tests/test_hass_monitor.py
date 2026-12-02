from datetime import datetime, timezone
import logging
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from hi.integrations.transient_models import IntegrationKey
from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.monitors import HassMonitor

logging.disable( logging.CRITICAL )


class TestHassMonitorSensorResponseMap( SimpleTestCase ):

    TIMESTAMP = datetime( 2026, 12, 2, 12, 0, 0, tzinfo = timezone.utc )

    def _key( self, name : str ) -> IntegrationKey:
        return IntegrationKey( integration_id = 'hass', integration_name = name )

    def _state( self, entity_id : str ):
        return SimpleNamespace( entity_id = entity_id, state_value = 'x', device_class = None )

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
            { key.integration_name: response.value for key, response in response_map.items() },
            { 'light.kitchen': 'on', 'sensor.door': 'open' },
        )
        self.assertTrue( all( response.timestamp == self.TIMESTAMP
                              for response in response_map.values() ))
