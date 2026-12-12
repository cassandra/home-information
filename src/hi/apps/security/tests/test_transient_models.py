import logging

from hi.apps.security.enums import SecurityState, SecurityStateAction
from hi.apps.security.transient_models import SecurityStatusData
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestSecurityStatusData(BaseTestCase):
    """The control's notion of "active" follows the user action, not the
    raw state: during a delayed transition (Away delay, Snooze) the state
    is a temporary DISABLED, which must not read as the user's Disable."""

    def _status( self, security_state, current_action = None ):
        return SecurityStatusData(
            current_security_state = security_state,
            current_security_level = security_state.security_level,
            current_action = current_action,
        )

    def test_current_action_defaults_to_state_action(self):
        status = self._status( SecurityState.EVENING )
        self.assertEqual( status.current_action, SecurityStateAction.SET_EVENING )
        self.assertFalse( status.is_schedule_overridden )
        self.assertFalse( status.is_disabled )

    def test_user_disable_is_disabled_and_overridden(self):
        status = self._status( SecurityState.DISABLED )
        self.assertTrue( status.is_disabled )
        self.assertTrue( status.is_schedule_overridden )

    def test_delayed_transitions_are_overridden_but_not_disabled(self):
        for action in ( SecurityStateAction.SNOOZE, SecurityStateAction.SET_AWAY ):
            with self.subTest( action = action ):
                status = self._status( SecurityState.DISABLED, current_action = action )
                self.assertFalse( status.is_disabled )
                self.assertTrue( status.is_schedule_overridden )
            continue
        return

    def test_away_is_overridden_but_not_disabled(self):
        status = self._status( SecurityState.AWAY )
        self.assertTrue( status.is_schedule_overridden )
        self.assertFalse( status.is_disabled )
