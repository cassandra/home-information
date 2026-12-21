import json
import logging
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from hi.apps.control.controller_manager import ControllerManager
from hi.apps.control.models import Controller
from hi.apps.control.simple_control_service import (
    SimpleControlService,
)
from hi.apps.control.transient_models import ControllerData, SimpleControl
from hi.apps.entity.enums import EntityStateRole, EntityStateType, EntityStateValue, EntityType
from hi.apps.entity.models import Entity, EntityState, EntityStateDelegation
from hi.apps.monitor.status_data import EntityStateStatusData
from hi.apps.monitor.status_display_manager import StatusDisplayManager
from hi.apps.sense.models import Sensor
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.transient_models import IntegrationControlResult
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


def _make_state( entity, state_type, role = None, value_range_str = '' ):
    state = EntityState.objects.create(
        entity = entity,
        entity_state_type_str = str(state_type),
        name = f'{state_type.label} State',
        value_range_str = value_range_str,
    )
    if role is not None:
        state.entity_state_role = role
        state.save()
    return state


def _add_controller( state, name = 'ctrl' ):
    return Controller.objects.create(
        entity_state = state,
        name = name,
        controller_type_str = 'DEFAULT',
    )


class TestFindSimpleControl(BaseTestCase):
    """Which state and controller an entity's simple control uses."""

    def test_unknown_entity_type_falls_back_to_default_on_off(self):
        # No override entry → curated default ON_OFF applies.
        # A WALL_SWITCH-style entity with an ON_OFF-role controlled
        # state gets a simple control.
        entity = Entity.objects.create(
            name = 'Wall Switch',
            entity_type_str = str(EntityType.WALL_SWITCH),
        )
        state = _make_state( entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF )
        controller = _add_controller( state )

        picked = SimpleControlService().get_simple_control_for_entity( entity = entity ).controller
        self.assertEqual( picked, controller )

    def test_light_override_prefers_light_on_off_over_other_roles(self):
        # LIGHT override = [LIGHT_ON_OFF]; the LIGHT_BRIGHTNESS role
        # state is ignored even though it has a controller. The
        # default ON_OFF tail still applies if no LIGHT_ON_OFF state
        # is present (covered in the next test).
        entity = Entity.objects.create(
            name = 'Smart Bulb',
            entity_type_str = str(EntityType.LIGHT),
        )
        brightness = _make_state(
            entity, EntityStateType.LIGHT_DIMMER, EntityStateRole.LIGHT_BRIGHTNESS,
            value_range_str = json.dumps({ 'min': 0, 'max': 100 }),
        )
        _add_controller( brightness, name = 'brightness-ctrl' )

        on_off = _make_state(
            entity, EntityStateType.ON_OFF, EntityStateRole.LIGHT_ON_OFF,
        )
        on_off_controller = _add_controller( on_off, name = 'on-off-ctrl' )

        picked = SimpleControlService().get_simple_control_for_entity( entity = entity ).controller
        self.assertEqual( picked, on_off_controller )

    def test_color_bulb_without_light_on_off_uses_light_brightness(self):
        # Fully-modeled color bulbs (HA's substate-decomposition
        # path) carry refined roles only — LIGHT_BRIGHTNESS, HUE,
        # SATURATION, COLOR_TEMPERATURE, COLOR_MODE — with no plain
        # ON_OFF or LIGHT_ON_OFF state. The LIGHT override falls
        # through to LIGHT_BRIGHTNESS so the bulb's brightness
        # slider toggles between off and full on in one action.
        entity = Entity.objects.create(
            name = 'Color Bulb',
            entity_type_str = str(EntityType.LIGHT),
        )
        brightness = _make_state(
            entity, EntityStateType.LIGHT_DIMMER, EntityStateRole.LIGHT_BRIGHTNESS,
            value_range_str = json.dumps({ 'min': 0, 'max': 100 }),
        )
        controller = _add_controller( brightness, name = 'brightness-ctrl' )
        _make_state( entity, EntityStateType.HUE, EntityStateRole.LIGHT_HUE )

        picked = SimpleControlService().get_simple_control_for_entity( entity = entity ).controller
        self.assertEqual( picked, controller )

    def test_light_without_light_on_off_falls_through_to_default_on_off(self):
        # LIGHT override is [LIGHT_ON_OFF]; default appends ON_OFF.
        # A light minimally modeled (only an ON_OFF-role state) still
        # gets a simple control via the default fallback.
        entity = Entity.objects.create(
            name = 'Plain Light',
            entity_type_str = str(EntityType.LIGHT),
        )
        on_off = _make_state(
            entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF,
        )
        controller = _add_controller( on_off )

        picked = SimpleControlService().get_simple_control_for_entity( entity = entity ).controller
        self.assertEqual( picked, controller )

    def test_light_dimmer_wins_over_unrelated_on_off_states(self):
        # A keypad dimmer: the load is a bare-key dimmer (LIGHT_DIMMER
        # role) and the scene buttons are ON_OFF switches. The control
        # must toggle the load, not whichever button sorts first.
        entity = Entity.objects.create(
            name = 'Keypad Dimmer',
            entity_type_str = str(EntityType.LIGHT),
        )
        button = _make_state( entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF )
        _add_controller( button, name = 'button-ctrl' )
        load = _make_state(
            entity, EntityStateType.LIGHT_DIMMER, EntityStateRole.LIGHT_DIMMER,
            value_range_str = json.dumps({ 'min': 0, 'max': 100 }),
        )
        load_controller = _add_controller( load, name = 'load-ctrl' )

        picked = SimpleControlService().get_simple_control_for_entity( entity = entity ).controller
        self.assertEqual( picked, load_controller )

    def test_thermometer_with_no_controllable_state_is_unsupported(self):
        # Sensor-only entity: no controllers → no simple control.
        entity = Entity.objects.create(
            name = 'Thermometer',
            entity_type_str = str(EntityType.THERMOMETER),
        )
        _make_state( entity, EntityStateType.TEMPERATURE )

        self.assertIsNone( SimpleControlService().get_simple_control_for_entity( entity = entity ))

    def test_thermostat_with_only_complex_substates_is_unsupported(self):
        # THERMOSTAT has no override and no plain ON_OFF state — the
        # default ON_OFF fallback finds nothing. The setpoint and
        # mode substates carry domain-prefixed roles
        # (THERMOSTAT_TARGET_TEMPERATURE_*, HVAC_MODE, etc.) that
        # aren't in the curated default or any override, so a simple control
        # is correctly refused even though those states have
        # controllers.
        entity = Entity.objects.create(
            name = 'Thermostat',
            entity_type_str = str(EntityType.THERMOSTAT),
        )
        setpoint = _make_state(
            entity, EntityStateType.TEMPERATURE,
            EntityStateRole.THERMOSTAT_TARGET_TEMPERATURE,
            value_range_str = json.dumps({ 'min': 60, 'max': 80 }),
        )
        _add_controller( setpoint, name = 'setpoint-ctrl' )

        self.assertIsNone( SimpleControlService().get_simple_control_for_entity( entity = entity ))

    def test_speed_only_fan_falls_through_to_power_level_default(self):
        # Speed-only fans (no oscillation / direction / presets) are
        # imported as a bare-key POWER_LEVEL state — not the
        # FAN_SPEED-role substate. The default tail includes
        # POWER_LEVEL so the bare-key shape still gets a simple control.
        entity = Entity.objects.create(
            name = 'Speed Fan',
            entity_type_str = str(EntityType.CEILING_FAN),
        )
        speed = _make_state(
            entity, EntityStateType.POWER_LEVEL, EntityStateRole.POWER_LEVEL,
            value_range_str = json.dumps({ 'min': 0, 'max': 100 }),
        )
        controller = _add_controller( speed )

        picked = SimpleControlService().get_simple_control_for_entity( entity = entity ).controller
        self.assertEqual( picked, controller )

    def test_open_close_position_cover_falls_through_to_default(self):
        # Covers with position (blinds, shades, generic covers)
        # carry the OPEN_CLOSE_POSITION role. The default tail
        # includes it so the bare-key continuous cover toggles
        # between closed and open.
        entity = Entity.objects.create(
            name = 'Window Blind',
            entity_type_str = str(EntityType.OPEN_CLOSE_ACTUATOR),
        )
        position = _make_state(
            entity, EntityStateType.OPEN_CLOSE_POSITION, EntityStateRole.OPEN_CLOSE_POSITION,
            value_range_str = json.dumps({ 'min': 0, 'max': 100 }),
        )
        controller = _add_controller( position )

        picked = SimpleControlService().get_simple_control_for_entity( entity = entity ).controller
        self.assertEqual( picked, controller )

    def test_execute_toggles_on_to_off_through_full_pipeline(self):
        # End-to-end glue test: a controllable ON_OFF state whose
        # latest sensor reading is "on" should toggle to "off" via
        # get_simple_control_for_entity → _create_simple_control →
        # ControllerManager.do_control.
        # Mocks at the integration boundary (do_control) and at the
        # sensor-response boundary (latest reading); everything in
        # between is exercised for real.
        entity = Entity.objects.create(
            name = 'Wall Switch',
            entity_type_str = str(EntityType.WALL_SWITCH),
        )
        state = _make_state( entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF )
        controller = Controller.objects.create(
            entity_state = state,
            name = 'wall-ctrl',
            controller_type_str = 'DEFAULT',
            integration_id = 'home_assistant',
            integration_name = 'Home Assistant',
        )

        sensor = Sensor.objects.create(
            name = 'wall-sensor',
            entity_state = state,
            sensor_type_str = 'DEFAULT',
        )
        latest_response = SensorResponse(
            integration_key = controller.integration_key,
            sensor = sensor,
            value = 'on',
            timestamp = datetime.now( timezone.utc ),
        )

        mock_control_result = IntegrationControlResult(
            new_value = 'off', error_list = [],
        )
        mock_integration_controller = Mock()
        mock_integration_controller.do_control.return_value = mock_control_result
        mock_integration_gateway = Mock()
        mock_integration_gateway.get_connector.return_value.get_controller.return_value = mock_integration_controller
        mock_integration_manager = Mock()
        mock_integration_manager.get_integration_gateway.return_value = mock_integration_gateway

        with patch.object( ControllerManager, '_instance', None ), \
             patch( 'hi.apps.control.controller_manager.IntegrationManager',
                    return_value = mock_integration_manager ), \
             patch.object( StatusDisplayManager, '_get_latest_sensor_responses_helper',
                           return_value = { sensor: [ latest_response ] } ):
            service = SimpleControlService()
            outcome = service.execute_simple_control(
                simple_control = service.get_simple_control_for_entity( entity = entity ),
            )

        # do_control received the toggle target value derived from the
        # current "on" sensor reading.
        call_kwargs = mock_integration_controller.do_control.call_args.kwargs
        self.assertEqual( call_kwargs[ 'hi_control_value' ], 'off' )
        self.assertEqual( call_kwargs[ 'integration_details' ].key,
                          controller.integration_key )

        self.assertFalse( outcome.has_errors )
        self.assertEqual( outcome.new_value, 'off' )
        self.assertEqual( outcome.controller, controller )

    def test_execute_picks_first_value_when_no_sensor_history(self):
        # When there's no sensor history the current value is unknown
        # and _determine_control_value falls through to
        # toggle_values()[0]. End-to-end: pipeline still dispatches.
        entity = Entity.objects.create(
            name = 'Wall Switch',
            entity_type_str = str(EntityType.WALL_SWITCH),
        )
        state = _make_state( entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF )
        controller = Controller.objects.create(
            entity_state = state,
            name = 'wall-ctrl',
            controller_type_str = 'DEFAULT',
            integration_id = 'home_assistant',
            integration_name = 'Home Assistant',
        )
        first_toggle = state.toggle_values()[ 0 ]

        mock_control_result = IntegrationControlResult(
            new_value = first_toggle, error_list = [],
        )
        mock_integration_controller = Mock()
        mock_integration_controller.do_control.return_value = mock_control_result
        mock_integration_gateway = Mock()
        mock_integration_gateway.get_connector.return_value.get_controller.return_value = mock_integration_controller
        mock_integration_manager = Mock()
        mock_integration_manager.get_integration_gateway.return_value = mock_integration_gateway

        with patch.object( ControllerManager, '_instance', None ), \
             patch( 'hi.apps.control.controller_manager.IntegrationManager',
                    return_value = mock_integration_manager ), \
             patch.object( StatusDisplayManager, '_get_latest_sensor_responses_helper',
                           return_value = {} ):
            service = SimpleControlService()
            outcome = service.execute_simple_control(
                simple_control = service.get_simple_control_for_entity( entity = entity ),
            )

        call_kwargs = mock_integration_controller.do_control.call_args.kwargs
        self.assertEqual( call_kwargs[ 'hi_control_value' ], first_toggle )
        self.assertFalse( outcome.has_errors )
        self.assertEqual( outcome.controller, controller )

    def test_too_many_toggle_values_disqualifies_state(self):
        # A controllable state with more than CHOICE_LIMIT
        # toggle values isn't simple-control eligible (cycling through
        # many discrete options isn't a usable single-click
        # affordance). With no other eligible state, the entity is
        # NotSupported.
        entity = Entity.objects.create(
            name = 'Multi-mode',
            entity_type_str = str(EntityType.WALL_SWITCH),
        )
        many_values = _make_state(
            entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF,
            value_range_str = json.dumps([ 'a', 'b', 'c', 'd', 'e' ]),
        )
        _add_controller( many_values )

        self.assertIsNone( SimpleControlService().get_simple_control_for_entity( entity = entity ))


def _status_data( state, controller, value = None ):
    """Status data as the display layer builds it: the state, its
    controller, and (optionally) its latest reported value."""
    sensor_response_list = []
    if value is not None:
        sensor_response_list = [ SensorResponse(
            integration_key = controller.integration_key,
            value = value,
            timestamp = datetime.now( timezone.utc ),
        ) ]
    return EntityStateStatusData(
        entity_state = state,
        sensor_response_list = sensor_response_list,
        controller_data_list = [ ControllerData(
            controller = controller,
            latest_sensor_response = sensor_response_list[ 0 ] if sensor_response_list else None,
        ) ],
        has_sensor = bool( sensor_response_list ),
        has_controller = True,
    )


class TestSimpleControlFromStatusData(BaseTestCase):
    """Target value and action label, derived from the controlled
    state's latest reported value."""

    def _simple_control( self, entity_type, state_type, role, value,
                         value_range_str = '' ):
        entity = Entity.objects.create(
            name = 'Item', entity_type_str = str( entity_type ),
        )
        state = _make_state( entity, state_type, role, value_range_str = value_range_str )
        controller = _add_controller( state )
        return SimpleControlService().get_simple_control(
            entity = entity,
            entity_state_status_data_list = [ _status_data( state, controller, value ) ],
        )

    def test_on_targets_off_and_names_it(self):
        control = self._simple_control(
            EntityType.WALL_SWITCH, EntityStateType.ON_OFF, EntityStateRole.ON_OFF, 'on',
        )
        self.assertEqual( control.current_value, 'on' )
        self.assertEqual( control.target_value, 'off' )
        self.assertEqual( control.action_label, 'Change to Off' )

    def test_closed_targets_open_and_names_it(self):
        control = self._simple_control(
            EntityType.GARAGE_DOOR_OPENER, EntityStateType.OPEN_CLOSE,
            EntityStateRole.OPEN_CLOSE, 'closed',
        )
        self.assertEqual( control.target_value, 'open' )
        self.assertEqual( control.action_label, 'Change to Open' )

    def test_unknown_current_value_still_names_the_value_sent(self):
        # Without a reading the target is the first toggle value. The
        # label names it: a state that never reports (no readings for
        # the override to patch) always gets this same value, and a
        # generic "Toggle" would promise an alternation it never does.
        control = self._simple_control(
            EntityType.WALL_SWITCH, EntityStateType.ON_OFF, EntityStateRole.ON_OFF, None,
        )
        self.assertIsNone( control.current_value )
        target_label = EntityStateValue.to_display_label( control.target_value )
        self.assertEqual( control.action_label, f'Change to {target_label}' )

    def test_dimmer_partial_level_targets_off_with_generic_label(self):
        # A partial level normalizes to "on" (the maximum), so the
        # action turns it off. Numeric targets have no readable name.
        control = self._simple_control(
            EntityType.LIGHT, EntityStateType.LIGHT_DIMMER, EntityStateRole.LIGHT_DIMMER,
            '40', value_range_str = json.dumps({ 'min': 0, 'max': 100 }),
        )
        self.assertEqual( control.current_value, '40' )
        self.assertEqual( control.target_value, '0' )
        self.assertEqual( control.action_label, SimpleControl.GENERIC_ACTION_LABEL )

    def test_free_form_value_is_humanized_in_label(self):
        control = self._simple_control(
            EntityType.WALL_SWITCH, EntityStateType.ON_OFF, EntityStateRole.ON_OFF,
            'fan_only', value_range_str = json.dumps([ 'fan_only', 'heat_cool' ]),
        )
        self.assertEqual( control.target_value, 'heat_cool' )
        self.assertEqual( control.action_label, 'Change to Heat Cool' )

    def test_current_label_names_reported_value_or_unknown(self):
        reported = self._simple_control(
            EntityType.WALL_SWITCH, EntityStateType.ON_OFF, EntityStateRole.ON_OFF, 'on',
        )
        unreported = self._simple_control(
            EntityType.WALL_SWITCH, EntityStateType.ON_OFF, EntityStateRole.ON_OFF, None,
        )
        self.assertEqual( reported.current_label, 'On' )
        self.assertEqual( unreported.current_label, SimpleControl.UNKNOWN_VALUE_LABEL )

    def test_with_target_value_keeps_a_settable_value_even_if_not_the_computed_one(self):
        # The user may act on a popover shown before the state changed:
        # the value they were shown is sent, not a recomputed one.
        control = self._simple_control(
            EntityType.WALL_SWITCH, EntityStateType.ON_OFF, EntityStateRole.ON_OFF, 'on',
        )
        requested = control.with_target_value( 'on' )
        self.assertEqual( requested.target_value, 'on' )
        self.assertEqual( requested.controller, control.controller )
        self.assertEqual( control.target_value, 'off' )

    def test_with_target_value_rejects_values_the_action_cannot_set(self):
        control = self._simple_control(
            EntityType.LIGHT, EntityStateType.LIGHT_DIMMER, EntityStateRole.LIGHT_DIMMER,
            '40', value_range_str = json.dumps({ 'min': 0, 'max': 100 }),
        )
        for value in [ '40', 'on', '', None ]:
            with self.assertRaises( ValueError, msg = repr( value )):
                control.with_target_value( value )
        self.assertEqual( control.with_target_value( '100' ).target_value, '100' )

    def test_state_without_controller_is_skipped(self):
        entity = Entity.objects.create(
            name = 'Item', entity_type_str = str( EntityType.WALL_SWITCH ),
        )
        state = _make_state( entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF )
        status_data = EntityStateStatusData(
            entity_state = state,
            sensor_response_list = [],
            controller_data_list = [],
        )
        self.assertIsNone( SimpleControlService().get_simple_control(
            entity = entity,
            entity_state_status_data_list = [ status_data ],
        ))


class TestSimpleControlForViews(BaseTestCase):
    """The lookup as a view uses it: delegated states, and no queries
    beyond what the display layer already loaded."""

    def test_delegate_area_uses_principal_controller(self):
        principal = Entity.objects.create(
            name = 'Sprinkler Controller', entity_type_str = str( EntityType.WALL_SWITCH ),
        )
        state = _make_state( principal, EntityStateType.ON_OFF, EntityStateRole.ON_OFF )
        controller = _add_controller( state )
        area = Entity.objects.create(
            name = 'Front Lawn', entity_type_str = str( EntityType.AREA ),
        )
        EntityStateDelegation.objects.create( entity_state = state, delegate_entity = area )

        control = SimpleControlService().get_simple_control_for_entity( entity = area )
        self.assertEqual( control.controller, controller )

    def test_lookup_on_loaded_status_data_issues_no_queries(self):
        entities = set()
        for idx in range( 3 ):
            entity = Entity.objects.create(
                name = f'Switch {idx}', entity_type_str = str( EntityType.WALL_SWITCH ),
            )
            state = _make_state( entity, EntityStateType.ON_OFF, EntityStateRole.ON_OFF )
            _add_controller( state )
            entities.add( entity )

        manager = StatusDisplayManager()
        with patch.object( manager, '_get_latest_sensor_responses_helper', return_value = {} ):
            entity_to_status_data_list = manager.get_entity_to_entity_state_status_data_list(
                entities = entities,
            )

        service = SimpleControlService()
        with self.assertNumQueries( 0 ):
            for entity in entities:
                control = service.get_simple_control(
                    entity = entity,
                    entity_state_status_data_list = entity_to_status_data_list[ entity ],
                )
                self.assertIsNotNone( control )
                _ = control.controller.id
