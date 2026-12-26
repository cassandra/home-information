from typing import List, Optional

from hi.apps.control.simple_control_service import SimpleControlService
from hi.apps.control.transient_models import SimpleControl
from hi.apps.entity.models import Entity
from hi.apps.monitor.status_data import EntityStateStatusData
from hi.apps.monitor.status_display_manager import StatusDisplayManager


class EntityTapPolicy:
    """What a tap on an entity in a location view offers, decided by
    what the entity can do, never by which view it is in. In order:

      1. An entity with a live view (video or snapshot) opens its status,
         which shows that view: seeing it is what the entity is for.
      2. Otherwise, an entity with a simple control offers it in the
         control popover, marked by the control cue.
      3. Otherwise, the entity opens its status.

    Everything that depends on the answer (the cue, the tap, and running
    the offered control) asks here, so they cannot disagree. A capability
    that should win a tap belongs in this order, not in its callers."""

    def __init__(self):
        self._simple_control_service = SimpleControlService()

    def get_tap_control(
            self,
            entity                         : Entity,
            entity_state_status_data_list  : List[ EntityStateStatusData ],
    ) -> Optional[ SimpleControl ]:
        """The control a tap offers, or None when a tap opens status.
        Uses only already-loaded data, so a view can ask for every
        entity without further queries."""
        if entity.has_live_view:
            return None
        return self._simple_control_service.get_simple_control(
            entity = entity,
            entity_state_status_data_list = entity_state_status_data_list,
        )

    def get_tap_control_for_entity( self, entity : Entity ) -> Optional[ SimpleControl ]:
        """Single-entity convenience that loads the status data itself."""
        entity_to_status_data_list = (
            StatusDisplayManager().get_entity_to_entity_state_status_data_list(
                entities = { entity },
            )
        )
        return self.get_tap_control(
            entity = entity,
            entity_state_status_data_list = entity_to_status_data_list.get( entity, [] ),
        )
