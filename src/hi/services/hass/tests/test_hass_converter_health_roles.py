import logging

from django.test import TestCase

from hi.apps.alert.enums import AlarmLevel
from hi.apps.entity.enums import EntityStateRole, EntityStateType
from hi.apps.entity.models import EntityState
from hi.apps.event.enums import EventClauseOperator
from hi.apps.event.models import EventDefinition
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

        HassConverter.update_models_for_hass_device( entity = entity, hass_device = device )

        self.assertEqual(
            _roles_by_state_name( entity )[ 'cart_status' ],
            EntityStateRole.HEALTH_STATUS,
        )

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


class TestHealthStatusAlarms( TestCase ):
    """A HEALTH_STATUS state gets two default alarms: its warning
    values raise a WARNING alarm, its error values a CRITICAL one, at
    every security level. Component health states are colored only."""

    def _import( self, add_alarm_events ):
        return HassConverter.create_models_for_hass_device(
            hass_device = _device(
                _enum_state( 'sensor.cart_status', STATUS_OPTIONS ),
                _enum_state( 'sensor.cart_raid', RAID_OPTIONS ),
            ),
            add_alarm_events = add_alarm_events,
        )

    def _alarm_summary( self ):
        summary = dict()
        for event_definition in EventDefinition.objects.all():
            clause = event_definition.event_clauses.get()
            alarm_levels = { x.alarm_level for x in event_definition.alarm_actions.all() }
            summary.setdefault( clause.entity_state.name, set() ).add(
                ( clause.value_operator, clause.value, frozenset( alarm_levels ) ),
            )
            continue
        return summary

    def test_import_creates_warning_and_critical_alarms_for_health_status_only( self ):
        self._import( add_alarm_events = True )

        self.assertEqual( self._alarm_summary(), {
            'cart_status': {
                ( EventClauseOperator.IN, 'warning', frozenset({ AlarmLevel.WARNING }) ),
                ( EventClauseOperator.IN, 'critical,error', frozenset({ AlarmLevel.CRITICAL }) ),
            },
        })

    def test_import_without_alarm_events_creates_no_alarms( self ):
        self._import( add_alarm_events = False )

        self.assertFalse( EventDefinition.objects.exists() )


def _temperature_state( entity_id, friendly_name ):
    return HassConverter.create_hass_state({
        'entity_id': entity_id,
        'state': '107.6',
        'attributes': {
            HassApi.FRIENDLY_NAME_ATTR: friendly_name,
            HassApi.DEVICE_CLASS_ATTR: HassApi.TEMPERATURE_DEVICE_CLASS,
            HassApi.UNIT_OF_MEASUREMENT_ATTR: '°F',
        },
        'last_changed': '2026-01-01T00:00:00+00:00',
        'last_reported': '2026-01-01T00:00:00+00:00',
        'last_updated': '2026-01-01T00:00:00+00:00',
        'context': { 'id': 'ctx', 'parent_id': None, 'user_id': None },
    })


class TestEquipmentTemperatureRoles( TestCase ):
    """A temperature state whose id or name names a CPU or a disk gets
    an equipment role; any other temperature keeps the default."""

    def test_import_assigns_roles_by_keyword( self ):
        entity = HassConverter.create_models_for_hass_device(
            hass_device = _device(
                _temperature_state( 'sensor.cart_cpu_temperature', 'cart CPU temperature' ),
                _temperature_state( 'sensor.cart_disk_temperature', 'cart Disk temperature' ),
                _temperature_state( 'sensor.cart_temp_2', 'Processor Temp' ),
                _temperature_state( 'sensor.cart_nvme0_temperature', 'cart Composite' ),
                _temperature_state( 'sensor.driveway_temperature', 'Driveway Temperature' ),
            ),
            add_alarm_events = False,
        )

        self.assertEqual( _roles_by_state_name( entity ), {
            'cart CPU temperature': EntityStateRole.CPU_TEMPERATURE,
            'cart Disk temperature': EntityStateRole.DISK_TEMPERATURE,
            'Processor Temp': EntityStateRole.CPU_TEMPERATURE,
            'cart Composite': EntityStateRole.DISK_TEMPERATURE,
            'Driveway Temperature': EntityStateRole.TEMPERATURE,
        })


def _numeric_state( entity_id, friendly_name, **attributes ):
    return HassConverter.create_hass_state({
        'entity_id': entity_id,
        'state': '0.41',
        'attributes': { HassApi.FRIENDLY_NAME_ATTR: friendly_name, **attributes },
        'last_changed': '2026-01-01T00:00:00+00:00',
        'last_reported': '2026-01-01T00:00:00+00:00',
        'last_updated': '2026-01-01T00:00:00+00:00',
        'context': { 'id': 'ctx', 'parent_id': None, 'user_id': None },
    })


class TestNumericSensorType( TestCase ):
    """A sensor with no device class is a number when HA gives it a
    numeric state class, and text (DISCRETE) otherwise; a device class
    HI maps keeps its own type."""

    def test_state_class_decides_unclassified_sensor_type( self ):
        cases = [
            ( { HassApi.STATE_CLASS_ATTR: 'measurement' }, EntityStateType.CONTINUOUS ),
            ( { HassApi.STATE_CLASS_ATTR: 'total_increasing' }, EntityStateType.CONTINUOUS ),
            ( {}, EntityStateType.DISCRETE ),
            ( { HassApi.STATE_CLASS_ATTR: 'measurement',
                HassApi.DEVICE_CLASS_ATTR: HassApi.TEMPERATURE_DEVICE_CLASS }, EntityStateType.TEMPERATURE ),
        ]
        for attributes, expected_type in cases:
            with self.subTest( attributes = attributes ):
                hass_state = _numeric_state( 'sensor.thing', 'Thing', **attributes )
                self.assertEqual(
                    HassConverter._determine_entity_state_type_from_mapping( hass_state ),
                    expected_type,
                )


class TestCpuLoadRole( TestCase ):
    """A numeric load gets the CPU_LOAD role only when its unit says it
    is a per-thread ratio; a raw load average keeps the default."""

    def test_import_assigns_cpu_load_role_only_with_ratio_unit( self ):
        entity = HassConverter.create_models_for_hass_device(
            hass_device = _device(
                _numeric_state( 'sensor.cart_load', 'cart CPU load (per thread)',
                                **{ HassApi.STATE_CLASS_ATTR: 'measurement',
                                    HassApi.UNIT_OF_MEASUREMENT_ATTR: '×' } ),
                _numeric_state( 'sensor.cart_load_15m', 'cart Load (15m)',
                                **{ HassApi.STATE_CLASS_ATTR: 'measurement' } ),
            ),
            add_alarm_events = False,
        )

        states = { x.name: x for x in EntityState.objects.filter( entity = entity ) }
        ratio_load = states[ 'cart CPU load (per thread)' ]
        raw_load = states[ 'cart Load (15m)' ]
        self.assertEqual( ratio_load.entity_state_type, EntityStateType.CONTINUOUS )
        self.assertEqual( ratio_load.units, '×' )
        self.assertEqual( ratio_load.entity_state_role, EntityStateRole.CPU_LOAD )
        self.assertEqual( raw_load.entity_state_role, EntityStateRole.CONTINUOUS )


class TestDiskSpaceUsedRole( TestCase ):
    """A numeric percentage gets the DISK_SPACE_USED role only when its
    name says it is a disk's space in use; other percentages, and a
    disk-space number in another unit, keep the default."""

    def test_import_assigns_disk_space_used_role_only_to_disk_use_percentages( self ):
        percent = { HassApi.STATE_CLASS_ATTR: 'measurement',
                    HassApi.UNIT_OF_MEASUREMENT_ATTR: '%' }
        entity = HassConverter.create_models_for_hass_device(
            hass_device = _device(
                _numeric_state( 'sensor.cart_disk_space_used', 'cart Disk space used', **percent ),
                _numeric_state( 'sensor.system_monitor_disk_usage', 'System Monitor Disk usage /',
                                **percent ),
                _numeric_state( 'sensor.cart_cpu_usage', 'cart CPU usage', **percent ),
                _numeric_state( 'sensor.cart_disk_busy', 'cart Disk busy', **percent ),
                _numeric_state( 'sensor.cart_disk_used_gb', 'cart Disk used (GB)',
                                **{ HassApi.STATE_CLASS_ATTR: 'measurement',
                                    HassApi.UNIT_OF_MEASUREMENT_ATTR: 'GB' } ),
            ),
            add_alarm_events = False,
        )

        roles = { x.name: x.entity_state_role for x in EntityState.objects.filter( entity = entity ) }
        self.assertEqual( roles, {
            'cart Disk space used': EntityStateRole.DISK_SPACE_USED,
            'System Monitor Disk usage /': EntityStateRole.DISK_SPACE_USED,
            'cart CPU usage': EntityStateRole.CONTINUOUS,
            'cart Disk busy': EntityStateRole.CONTINUOUS,
            'cart Disk used (GB)': EntityStateRole.CONTINUOUS,
        })
