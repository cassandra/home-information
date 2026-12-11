import logging

from django.test import TestCase

from hi.apps.entity.enums import EntityStateRole
from hi.apps.entity.models import EntityState
from hi.services.hass.hass_converter import HassConverter
from hi.services.hass.hass_models import HassApi, HassDevice

logging.disable(logging.CRITICAL)


STATUS_OPTIONS = [ 'ok', 'warning', 'error' ]
RAID_OPTIONS = [ 'ok', 'checking', 'rebuilding', 'degraded', 'failed', 'unreadable', 'none' ]
MODE_OPTIONS = [ 'eco', 'boost' ]


def _enum_state( entity_id, options ):
    return HassConverter.create_hass_state({
        'entity_id': entity_id,
        'state': options[0],
        'attributes': {
            HassApi.FRIENDLY_NAME_ATTR: entity_id.split( '.', 1 )[1],
            HassApi.DEVICE_CLASS_ATTR: HassApi.ENUM_DEVICE_CLASS,
            HassApi.OPTIONS_ATTR: options,
        },
        'last_changed': '2026-01-01T00:00:00+00:00',
        'last_reported': '2026-01-01T00:00:00+00:00',
        'last_updated': '2026-01-01T00:00:00+00:00',
        'context': { 'id': 'ctx', 'parent_id': None, 'user_id': None },
    })


def _device( *hass_states ):
    device = HassDevice( device_id = 'cart' )
    for hass_state in hass_states:
        device.add_state( hass_state )
        continue
    return device


def _roles_by_state_name( entity ):
    return {
        state.name: state.entity_state_role
        for state in EntityState.objects.filter( entity = entity )
    }


class TestHealthRoles( TestCase ):
    """Enum states whose options read as health words get a health
    role at import, and existing states are brought in line on
    refresh (e.g., servers imported before the roles existed)."""

    def test_import_assigns_health_roles_by_options( self ):
        entity = HassConverter.create_models_for_hass_device(
            hass_device = _device(
                _enum_state( 'sensor.cart_status', STATUS_OPTIONS ),
                _enum_state( 'sensor.cart_raid', RAID_OPTIONS ),
                _enum_state( 'sensor.cart_mode', MODE_OPTIONS ),
            ),
            add_alarm_events = False,
        )

        roles = _roles_by_state_name( entity )
        self.assertEqual( roles[ 'cart_status' ], EntityStateRole.HEALTH_STATUS )
        self.assertEqual( roles[ 'cart_raid' ], EntityStateRole.COMPONENT_HEALTH )
        self.assertEqual( roles[ 'cart_mode' ], EntityStateRole.DISCRETE )

    def test_refresh_assigns_health_role_to_previously_imported_state( self ):
        device = _device( _enum_state( 'sensor.cart_status', STATUS_OPTIONS ) )
        entity = HassConverter.create_models_for_hass_device(
            hass_device = device,
            add_alarm_events = False,
        )
        EntityState.objects.filter( entity = entity ).update(
            role_str = str( EntityStateRole.DISCRETE ),
        )

        messages = HassConverter.update_models_for_hass_device( entity = entity, hass_device = device )

        self.assertEqual(
            _roles_by_state_name( entity )[ 'cart_status' ],
            EntityStateRole.HEALTH_STATUS,
        )
        self.assertEqual( len( [ m for m in messages if 'role' in m ] ), 1 )

    def test_refresh_restores_default_role_when_options_stop_reading_as_health( self ):
        entity = HassConverter.create_models_for_hass_device(
            hass_device = _device( _enum_state( 'sensor.cart_status', STATUS_OPTIONS ) ),
            add_alarm_events = False,
        )

        HassConverter.update_models_for_hass_device(
            entity = entity,
            hass_device = _device( _enum_state( 'sensor.cart_status', MODE_OPTIONS ) ),
        )

        self.assertEqual(
            _roles_by_state_name( entity )[ 'cart_status' ],
            EntityStateRole.DISCRETE,
        )
