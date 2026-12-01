from typing import List

from hi.simulator.services.base_models import SimEntityDefinition, SimState
from hi.simulator.services.service_simulator import ServiceSimulator

from .event_manager import FrigateSimEventManager
from .sim_models import (
    FRIGATE_SIM_ENTITY_DEFINITION_LIST,
    FRIGATE_OBJECT_LABEL_NONE,
    FrigateCameraObjectMotionState,
    FrigateCameraObjectPresenceState,
    FrigateCameraSeverityState,
    FrigateCameraSimEntityFields,
    FrigateSimCamera,
)


class FrigateSimulator( ServiceSimulator ):
    """Simulator entry point for the Frigate integration.

    Each camera has two object slots, each with an object class and
    whether that object is moving, and one severity for its objects. The
    override below translates value changes into Frigate events.
    """

    @property
    def id(self) -> str:
        return 'frigate'

    @property
    def label(self) -> str:
        return 'Frigate'

    @property
    def integration_urls(self):
        return [
            ( 'Base URL', 'services/frigate' ),
        ]

    @property
    def sim_entity_definition_list(self) -> List[ SimEntityDefinition ]:
        return FRIGATE_SIM_ENTITY_DEFINITION_LIST

    def get_sim_cameras(self) -> List[ FrigateSimCamera ]:
        """All Frigate camera entities in the active profile, wrapped
        in the ``FrigateSimCamera`` accessor for typed access."""
        return [
            FrigateSimCamera( sim_entity = sim_entity )
            for sim_entity in self.sim_entities
            if sim_entity.sim_entity_definition.sim_entity_fields_class
            == FrigateCameraSimEntityFields
        ]

    def set_sim_state( self,
                       sim_entity_id  : int,
                       sim_state_id   : str,
                       value_str      : str ) -> SimState:
        """Override so object, motion and severity changes drive the
        ``FrigateSimEventManager``. See ``FrigateSimEventHistory`` for the
        event lifecycle."""
        sim_state = super().set_sim_state(
            sim_entity_id = sim_entity_id,
            sim_state_id = sim_state_id,
            value_str = value_str,
        )

        sim_entity = self.get_sim_entity_by_id( sim_entity_id = sim_entity_id )
        sim_camera = FrigateSimCamera( sim_entity = sim_entity )
        if isinstance( sim_state, FrigateCameraObjectPresenceState ):
            FrigateSimEventManager().set_current_object(
                frigate_sim_camera = sim_camera,
                slot = sim_state.SLOT,
                object_label = sim_state.value,
                none_label = FRIGATE_OBJECT_LABEL_NONE,
            )
        elif isinstance( sim_state, FrigateCameraObjectMotionState ):
            FrigateSimEventManager().set_motion(
                frigate_sim_camera = sim_camera,
                slot = sim_state.SLOT,
                motion = sim_state.value,
            )
        elif isinstance( sim_state, FrigateCameraSeverityState ):
            FrigateSimEventManager().raise_severity(
                frigate_sim_camera = sim_camera,
                severity = sim_state.value,
            )
        return sim_state
