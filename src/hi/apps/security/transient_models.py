from dataclasses import dataclass
from typing import List, Optional

from .enums import SecurityLevel, SecurityState, SecurityStateAction


@dataclass( frozen = True )
class SecurityActionButton:
    """ One button of the security control. """

    # The override actions and RESUME get icons, as a second cue (beyond
    # styling) that sets them apart from the schedule-driven states.
    ICON_NAME_MAP = {
        SecurityStateAction.SET_AWAY : 'exit',
        SecurityStateAction.SNOOZE   : 'clock',
        SecurityStateAction.DISABLE  : 'disabled',
        SecurityStateAction.RESUME   : 'play',
    }

    action  : SecurityStateAction

    @property
    def icon_name(self) -> Optional[ str ]:
        return self.ICON_NAME_MAP.get( self.action )


@dataclass
class SecurityStatusData:

    current_security_state    : SecurityState
    current_security_level    : SecurityLevel

    # The user action the control shows as active. Differs from the
    # current state's own action during a delayed transition (Away delay,
    # Snooze), when the state is a temporary DISABLED.
    current_action            : SecurityStateAction  = None
    current_action_label      : str                  = None

    def __post_init__(self):
        if self.current_action is None:
            self.current_action = self.current_security_state.action
        if not self.current_action_label:
            self.current_action_label = self.current_security_state.label
        return

    @property
    def schedule_buttons(self) -> List[ SecurityActionButton ]:
        return [ SecurityActionButton( action ) for action in SecurityStateAction.schedule_actions() ]

    @property
    def override_buttons(self) -> List[ SecurityActionButton ]:
        return [ SecurityActionButton( action ) for action in SecurityStateAction.override_actions() ]

    @property
    def resume_button(self) -> SecurityActionButton:
        return SecurityActionButton( SecurityStateAction.RESUME )

    @property
    def is_schedule_overridden(self) -> bool:
        return bool( self.current_action in SecurityStateAction.override_actions() )

    @property
    def is_disabled(self) -> bool:
        return bool( self.current_action == SecurityStateAction.DISABLE )
