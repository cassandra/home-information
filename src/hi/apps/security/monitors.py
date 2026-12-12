import logging

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.enums import AlarmLevel
from hi.apps.console.console_helper import ConsoleSettingsHelper
from hi.apps.config.settings_mixins import SettingsMixin
from hi.apps.monitor.periodic_monitor import PeriodicMonitor
from hi.apps.system.provider_info import ProviderInfo

from .security_mixins import SecurityMixin
from .security_schedule import SecuritySchedule

logger = logging.getLogger(__name__)


class SecurityMonitor( PeriodicMonitor, SettingsMixin, SecurityMixin ):

    MONITOR_ID = 'hi.apps.security.monitor'
    SECURITY_POLLING_INTERVAL_SECS = 5

    def __init__( self ):
        super().__init__( id = self.MONITOR_ID )
        self._last_security_state_check_datetime = datetimeproxy.now()
        return

    def get_polling_interval_secs(self) -> int:
        return self.SECURITY_POLLING_INTERVAL_SECS

    @classmethod
    def get_provider_info(cls) -> ProviderInfo:
        return ProviderInfo(
            provider_id = cls.MONITOR_ID,
            provider_name = 'Security Monitor',
            description = 'Security state monitoring',
        )

    def alarm_ceiling(self):
        # The security monitor drives automatic scheduled state transitions.
        # If it fails, the home can be left in the wrong security mode,
        # which mis-gates alarm and notification delivery for ALL other
        # subsystems — treat health failures here as serious.
        return AlarmLevel.CRITICAL

    async def do_work(self):
        try:
            message = await self._check_security_state()
            self.record_healthy(message)
        except Exception as e:
            error_msg = f"Security state check failed: {str(e)[:50]}"
            logger.exception(error_msg)
            self.record_error(error_msg)
        return

    async def _check_security_state( self ) -> str:
        """Check security state and return status message."""
        logger.debug( 'Security monitor: Checking security state.' )
        settings_manager = await self.settings_manager_async()
        if not settings_manager:
            return "Settings manager not available"
        security_manager = await self.security_manager_async()
        if not security_manager:
            return "Security manager not available"

        current_datetime = datetimeproxy.now()
        tz_name = ConsoleSettingsHelper().get_tz_name()
        current_state = security_manager.security_state

        try:
            # Whether a schedule start time passed is decided first, even
            # when automated changes are blocked, so a blocked state can
            # still react to the boundary.
            security_schedule = SecuritySchedule.from_settings(
                settings_manager = settings_manager,
                tz_name = tz_name,
            )
            schedule_start_passed = security_schedule.has_start_between(
                start_datetime = self._last_security_state_check_datetime,
                end_datetime = current_datetime,
            )

            # Some states do not allow automated changes
            if not security_manager.auto_change_allowed:
                logger.debug( f'Security state "{current_state}". Auto-change not allowed.' )
                return f"Auto-change blocked ({current_state.label} mode)"

            if schedule_start_passed:
                # Several start times can pass within one polling interval,
                # so this resolves to a single state rather than applying
                # each in turn.
                new_security_state = security_schedule.active_state_at( current_datetime )
                logger.debug( f'Security state check: Setting as {new_security_state}.' )
                security_manager.update_security_state_auto(
                    new_security_state = new_security_state,
                )
                return f"Transitioned {current_state.label} → {new_security_state.label}"

            logger.debug( 'Security monitor: No change needed.' )
            return f"No change needed ({current_state.label} mode)"
        finally:
            self._last_security_state_check_datetime = current_datetime
