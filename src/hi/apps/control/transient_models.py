from dataclasses import dataclass, replace
from typing import List, Optional

from django.urls import reverse

from hi.apps.entity.enums import EntityStateValue
from hi.apps.sense.transient_models import SensorResponse

from .models import Controller


@dataclass
class ControllerData:
    controller              : Controller
    latest_sensor_response  : SensorResponse
    error_list              : List[ str ]    = None

    @property
    def entity(self):
        return self.controller.entity_state.entity

    @property
    def entity_state(self):
        return self.controller.entity_state

    @property
    def entity_state_history_url(self):
        return reverse( 'entity_state_history',
                        kwargs = { 'entity_state_id': self.controller.entity_state.id })

    @property
    def css_class(self):
        return self.controller.entity_state.css_class


@dataclass
class ControllerOutcome:
    controller              : Controller
    new_value               : str
    error_list              : List[ str ]    = None

    @property
    def has_errors(self):
        return bool( self.error_list )


@dataclass
class SimpleControl:
    """An entity's single-action control: the controller to use and the
    value one action sets it to. ``current_value`` is the controlled
    state's latest reported value, or None when it has not reported."""

    GENERIC_ACTION_LABEL = 'Toggle'
    UNKNOWN_VALUE_LABEL = 'Unknown'

    controller     : Controller
    current_value  : Optional[ str ]
    target_value   : str

    @property
    def entity_state(self):
        return self.controller.entity_state

    @property
    def action_label(self) -> str:
        """Names the result ("Change to Off") when it can be stated
        honestly. Falls back to a generic label when the current state
        is unknown, or the target has no readable name (e.g., a
        dimmer's numeric extreme)."""
        if self.current_value is None:
            return self.GENERIC_ACTION_LABEL
        target_label = EntityStateValue.to_display_label( self.target_value )
        if not target_label or target_label[ 0 ].isdigit():
            return self.GENERIC_ACTION_LABEL
        return f'Change to {target_label}'

    @property
    def current_label(self) -> str:
        if self.current_value is None:
            return self.UNKNOWN_VALUE_LABEL
        return EntityStateValue.to_display_label( self.current_value )

    def with_target_value( self, target_value : str ) -> 'SimpleControl':
        """This control, set to send ``target_value`` instead: the value a
        user was shown, which may no longer be the computed target if the
        state has since changed. Raises ValueError unless it is a value
        the action can set."""
        if target_value not in self.entity_state.toggle_values():
            raise ValueError( f'Not a value this control can set: {target_value!r}' )
        return replace( self, target_value = target_value )
