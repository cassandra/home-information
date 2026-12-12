from dataclasses import dataclass
from typing import List

from .enums import SecurityLevel, SecurityState, SecurityStateAction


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
    def schedule_actions(self) -> List[ SecurityStateAction ]:
        return SecurityStateAction.schedule_actions()

    @property
    def override_actions(self) -> List[ SecurityStateAction ]:
        return SecurityStateAction.override_actions()

    @property
    def resume_action(self) -> SecurityStateAction:
        return SecurityStateAction.RESUME

    @property
    def is_schedule_overridden(self) -> bool:
        return bool( self.current_action in SecurityStateAction.override_actions() )

    @property
    def is_disabled(self) -> bool:
        return bool( self.current_action == SecurityStateAction.DISABLE )
