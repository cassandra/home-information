import logging
from typing import Dict, List, Optional

from hi.apps.control.controller_manager import ControllerManager
from hi.apps.entity.entity_state_role_order import ENTITY_CONTROL_STATE_ORDERING
from hi.apps.entity.models import Entity, EntityState
from hi.apps.monitor.status_data import EntityStateStatusData
from hi.apps.monitor.status_display_manager import StatusDisplayManager

from .transient_models import ControllerOutcome, SimpleControl

logger = logging.getLogger(__name__)


class OneClickNotSupported(Exception):
    """Raised when an entity has no one-click control target."""
    pass


class OneClickError(Exception):
    """Raised when a one-click control attempt fails."""
    pass


class OneClickControlService:
    """Answers "for this entity, what would a single control action
    do?" and runs that action. Whether and where the action is offered
    is the caller's decision.

    The lookup works from already-loaded ``EntityStateStatusData``
    (states with their controllers and latest sensor responses), so a
    caller rendering many entities can resolve them all without
    further queries."""

    # Toggling cycles through ``EntityState.toggle_values()``. Past a
    # certain length the cycle stops being a usable one-click
    # affordance, so we cap discrete one-click eligibility here.
    ONE_CLICK_CHOICE_LIMIT = 3

    def get_simple_control(
            self,
            entity                         : Entity,
            entity_state_status_data_list  : List[ EntityStateStatusData ],
    ) -> Optional[ SimpleControl ]:
        """The entity's simple control, or None if it has none.

        Considers only states whose role is listed in
        ``ENTITY_CONTROL_STATE_ORDERING.order_for`` for the entity's
        EntityType, walking that role order strictly. States with
        unlisted roles (e.g., a thermostat's
        ``THERMOSTAT_TARGET_TEMPERATURE``) are never chosen, even when
        controllable. Within a role, the given list order decides."""
        status_data_by_role : Dict[ object, List[ EntityStateStatusData ]] = dict()
        for status_data in entity_state_status_data_list:
            role = status_data.entity_state.entity_state_role
            status_data_by_role.setdefault( role, [] ).append( status_data )
            continue

        role_order = ENTITY_CONTROL_STATE_ORDERING.order_for( entity.entity_type )
        for role in role_order:
            for status_data in status_data_by_role.get( role, [] ):
                if not status_data.controller_data_list:
                    continue
                if not self._is_toggle_eligible( status_data.entity_state ):
                    continue
                return self._create_simple_control( status_data )
            continue
        return None

    def get_simple_control_for_entity( self, entity : Entity ) -> Optional[ SimpleControl ]:
        """Single-entity convenience that loads the status data itself."""
        entity_to_status_data_list = (
            StatusDisplayManager().get_entity_to_entity_state_status_data_list(
                entities = { entity },
            )
        )
        return self.get_simple_control(
            entity = entity,
            entity_state_status_data_list = entity_to_status_data_list.get( entity, [] ),
        )

    def execute_simple_control( self, simple_control : SimpleControl ) -> ControllerOutcome:
        logger.debug( f'Calling control: {simple_control.entity_state}'
                      f' : {simple_control.current_value} -> {simple_control.target_value}' )
        return ControllerManager().do_control(
            controller = simple_control.controller,
            control_value = simple_control.target_value,
        )

    def execute_one_click_control( self, entity : Entity ) -> ControllerOutcome:
        simple_control = self.get_simple_control_for_entity( entity = entity )
        if not simple_control:
            raise OneClickNotSupported( f'No one-click target for {entity}' )
        return self.execute_simple_control( simple_control = simple_control )

    def _create_simple_control( self, status_data : EntityStateStatusData ) -> SimpleControl:
        entity_state = status_data.entity_state
        latest_sensor_response = status_data.latest_sensor_response
        current_value = latest_sensor_response.value if latest_sensor_response else None
        target_value = self._determine_control_value(
            entity_state = entity_state,
            current_toggle_value = self._to_toggle_value( entity_state, current_value ),
        )
        return SimpleControl(
            controller = status_data.controller_data_list[ 0 ].controller,
            current_value = current_value,
            target_value = target_value,
        )

    def _is_toggle_eligible( self, entity_state : EntityState ) -> bool:
        """A state is toggle-eligible when it has a non-empty
        ``toggle_values`` list within ``ONE_CLICK_CHOICE_LIMIT``.
        States outside this range exist (continuous sensors, large
        discrete enums) but don't have a meaningful one-click
        affordance."""
        toggle_values = entity_state.toggle_values()
        if not toggle_values:
            return False
        if len( toggle_values ) > self.ONE_CLICK_CHOICE_LIMIT:
            return False
        return True

    def _to_toggle_value( self,
                          entity_state   : EntityState,
                          current_value  : Optional[ str ] ) -> Optional[ str ]:
        """Normalizes a reported value onto the toggle values, e.g., a
        dimmer's 40 becomes its maximum."""
        if current_value is None:
            return None
        try:
            return entity_state.to_toggle_value( actual_value = current_value )
        except Exception as e:
            logger.warning( f'Problem normalizing value for: {entity_state} - {e}' )
            return None

    def _determine_control_value( self,
                                  entity_state          : EntityState,
                                  current_toggle_value  : Optional[ str ] ) -> str:
        toggle_state_value_list = entity_state.toggle_values()
        logger.debug( f' Next for {current_toggle_value} : {toggle_state_value_list}' )
        for idx, toggle_state_value in enumerate( toggle_state_value_list ):
            if toggle_state_value != current_toggle_value:
                continue
            next_idx = idx + 1
            if next_idx < len( toggle_state_value_list ):
                return toggle_state_value_list[ next_idx ]
            return toggle_state_value_list[ 0 ]

        return toggle_state_value_list[ 0 ]
