import logging
from datetime import datetime, timezone
from unittest.mock import Mock, patch, AsyncMock

from hi.testing.async_task_utils import AsyncTaskFastTestCase

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.security.disabled_reminder import SecurityDisabledReminder
from hi.apps.security.enums import SecurityState
from hi.apps.security.monitors import SecurityMonitor
from hi.apps.security.settings import SecuritySetting

logging.disable(logging.CRITICAL)


class TestSecurityMonitor(AsyncTaskFastTestCase):
    """Test SecurityMonitor async behavior and time-based transitions.
    
    Uses AsyncTaskTestCase to avoid database locking issues with async code.
    """
    
    def setUp(self):
        super().setUp()
        datetimeproxy.reset()
    
    def test_security_monitor_initialization(self):
        """Test SecurityMonitor initialization - basic monitor setup."""
        monitor = SecurityMonitor()
        
        # Should be properly configured as periodic monitor
        self.assertEqual(monitor.id, monitor.MONITOR_ID)
        self.assertEqual(monitor.get_polling_interval_secs(), SecurityMonitor.SECURITY_POLLING_INTERVAL_SECS)
        self.assertIsNotNone(monitor._last_security_state_check_datetime)
    
    def test_security_monitor_interval_timing(self):
        """Test monitor interval configuration - important for polling frequency."""
        monitor = SecurityMonitor()
        
        # Should use configured polling interval
        self.assertEqual(monitor.get_polling_interval_secs(), 5)  # SECURITY_POLLING_INTERVAL_SECS
    
    async def test_do_work_calls_check_security_state(self):
        """Test do_work method calls security state checking."""
        monitor = SecurityMonitor()
        
        with patch.object(monitor, '_check_security_state', new_callable=AsyncMock) as mock_check:
            await monitor.do_work()
            
            mock_check.assert_called_once()
    
    async def test_check_security_state_no_settings_manager(self):
        """Test security state check with missing settings manager - graceful handling."""
        monitor = SecurityMonitor()
        
        with patch.object(monitor, 'settings_manager_async', new_callable=AsyncMock) as mock_settings:
            mock_settings.return_value = None
            
            with patch.object(monitor, 'security_manager_async', new_callable=AsyncMock) as mock_security:
                await monitor._check_security_state()
                
                # Should not call security manager if settings manager unavailable
                mock_security.assert_not_called()
    
    async def test_check_security_state_no_security_manager(self):
        """Test security state check with missing security manager - graceful handling."""
        monitor = SecurityMonitor()
        
        mock_settings_manager = Mock()
        with patch.object(monitor, 'settings_manager_async', new_callable=AsyncMock) as mock_settings:
            mock_settings.return_value = mock_settings_manager
            
            with patch.object(monitor, 'security_manager_async', new_callable=AsyncMock) as mock_security:
                mock_security.return_value = None
                
                await monitor._check_security_state()
                
                # Should exit gracefully without error
                # (No exceptions should be raised)
    
    @patch('hi.apps.security.monitors.datetimeproxy')
    async def test_check_security_state_updates_last_check_time(self, mock_datetimeproxy):
        """Test last check time tracking - important for time interval calculations."""
        monitor = SecurityMonitor()
        initial_time = monitor._last_security_state_check_datetime
        
        mock_current_time = Mock()
        mock_datetimeproxy.now.return_value = mock_current_time
        
        mock_settings_manager = Mock()
        mock_settings_manager.get_setting_value.return_value = None  # No scheduled start times
        mock_security_manager = Mock()
        mock_security_manager.security_state = SecurityState.DAY
        mock_security_manager.auto_change_allowed = True

        with patch.object(monitor, 'settings_manager_async', new_callable=AsyncMock) as mock_settings:
            mock_settings.return_value = mock_settings_manager

            with patch.object(monitor, 'security_manager_async', new_callable=AsyncMock) as mock_security:
                mock_security.return_value = mock_security_manager

                await monitor._check_security_state()

                # Should update last check time even if no state change
                self.assertEqual(monitor._last_security_state_check_datetime, mock_current_time)
                self.assertNotEqual(monitor._last_security_state_check_datetime, initial_time)
    
    @patch('hi.apps.security.monitors.datetimeproxy')
    async def test_check_security_state_updates_time_on_exception(self, mock_datetimeproxy):
        """Test last check time updated even when exceptions occur - ensures proper time tracking."""
        monitor = SecurityMonitor()
        
        mock_current_time = Mock()
        mock_datetimeproxy.now.return_value = mock_current_time
        
        mock_settings_manager = Mock()
        mock_security_manager = Mock()
        mock_security_manager.security_state = SecurityState.DAY
        
        # Force an exception during processing after try block starts
        with patch.object(monitor, 'settings_manager_async', new_callable=AsyncMock) as mock_settings:
            mock_settings.return_value = mock_settings_manager
            
            with patch.object(monitor, 'security_manager_async', new_callable=AsyncMock) as mock_security:
                mock_security.return_value = mock_security_manager
                # Force exception in the try block
                mock_security_manager.auto_change_allowed = True
                mock_settings_manager.get_setting_value.side_effect = Exception("Test exception")
                
                with self.assertRaises(Exception):
                    await monitor._check_security_state()
                
                # Should still update last check time due to finally block
                self.assertEqual(monitor._last_security_state_check_datetime, mock_current_time)
    
    def test_security_monitor_mixin_inheritance(self):
        """Test SecurityMonitor inheritance - ensures proper mixin integration."""
        monitor = SecurityMonitor()
        
        # Should inherit from PeriodicMonitor
        from hi.apps.monitor.periodic_monitor import PeriodicMonitor
        self.assertIsInstance(monitor, PeriodicMonitor)
        
        # Should inherit from SecurityMixin
        from hi.apps.security.security_mixins import SecurityMixin
        self.assertIsInstance(monitor, SecurityMixin)
        
        # Should inherit from SettingsMixin
        from hi.apps.config.settings_mixins import SettingsMixin
        self.assertIsInstance(monitor, SettingsMixin)
        
        # Should have access to mixin methods
        self.assertTrue(hasattr(monitor, 'security_manager'))
        self.assertTrue(hasattr(monitor, 'security_manager_async'))
        self.assertTrue(hasattr(monitor, 'settings_manager'))
        self.assertTrue(hasattr(monitor, 'settings_manager_async'))


    async def test_do_work_reports_health_status_success(self):
        """Test do_work reports healthy status when security state check succeeds."""
        monitor = SecurityMonitor()
        
        with patch.object(monitor, "_check_security_state", new_callable=AsyncMock) as mock_check:
            with patch.object(monitor, "record_healthy") as mock_healthy:
                mock_check.return_value = "No change needed (Day mode)"
                
                await monitor.do_work()
                
                mock_check.assert_called_once()
                mock_healthy.assert_called_once_with("No change needed (Day mode)")

    async def test_do_work_reports_health_status_error(self):
        """Test do_work reports error status when security state check fails."""
        monitor = SecurityMonitor()
        
        with patch.object(monitor, "_check_security_state", new_callable=AsyncMock) as mock_check:
            with patch.object(monitor, "record_error") as mock_error:
                mock_check.side_effect = Exception("Test exception")
                
                await monitor.do_work()
                
                mock_check.assert_called_once()
                mock_error.assert_called_once()
                # Check that error message contains the exception
                error_call_args = mock_error.call_args[0][0]
                self.assertIn("Security state check failed", error_call_args)
                self.assertIn("Test exception", error_call_args)

    async def test_check_security_state_returns_appropriate_messages(self):
        """Test _check_security_state returns appropriate status messages."""
        monitor = SecurityMonitor()
        
        # Test settings manager not available
        with patch.object(monitor, "settings_manager_async", new_callable=AsyncMock) as mock_settings:
            mock_settings.return_value = None
            
            result = await monitor._check_security_state()
            
            self.assertEqual(result, "Settings manager not available")

    async def test_check_security_state_security_manager_not_available(self):
        """Test _check_security_state handles missing security manager."""
        monitor = SecurityMonitor()
        
        mock_settings_manager = Mock()
        
        with patch.object(monitor, "settings_manager_async", new_callable=AsyncMock) as mock_settings:
            with patch.object(monitor, "security_manager_async", new_callable=AsyncMock) as mock_security:
                mock_settings.return_value = mock_settings_manager
                mock_security.return_value = None
                
                result = await monitor._check_security_state()
                
                self.assertEqual(result, "Security manager not available")

    async def test_check_security_state_auto_change_blocked(self):
        """Test _check_security_state reports when auto-change is blocked."""
        monitor = SecurityMonitor()

        mock_settings_manager = Mock()
        mock_settings_manager.get_setting_value.return_value = None  # No schedule start times
        mock_security_manager = Mock()
        mock_security_manager.security_state = SecurityState.AWAY
        mock_security_manager.auto_change_allowed = False
        mock_security_manager.is_disabled = False

        with patch.object(monitor, "settings_manager_async", new_callable=AsyncMock) as mock_settings:
            with patch.object(monitor, "security_manager_async", new_callable=AsyncMock) as mock_security:
                with patch("hi.apps.security.monitors.ConsoleSettingsHelper") as mock_console:
                    mock_settings.return_value = mock_settings_manager
                    mock_security.return_value = mock_security_manager
                    mock_console.return_value.get_tz_name.return_value = "UTC"

                    result = await monitor._check_security_state()

                    self.assertEqual(result, "Auto-change blocked (Away mode)")

    async def _check_security_state_between( self,
                                             last_check_datetime  : datetime,
                                             current_datetime     : datetime,
                                             current_state        : SecurityState ):
        monitor = SecurityMonitor()
        monitor._last_security_state_check_datetime = last_check_datetime
        datetimeproxy.set( current_datetime )

        mock_settings_manager = Mock()
        mock_settings_manager.get_setting_value.side_effect = {
            SecuritySetting.SECURITY_DAY_START: '08:00',
            SecuritySetting.SECURITY_NIGHT_START: '23:00',
        }.get
        mock_security_manager = Mock()
        mock_security_manager.security_state = current_state
        mock_security_manager.auto_change_allowed = True
        mock_security_manager.is_disabled = False

        with patch.object(monitor, 'settings_manager_async', new_callable=AsyncMock) as mock_settings:
            with patch.object(monitor, 'security_manager_async', new_callable=AsyncMock) as mock_security:
                with patch('hi.apps.security.monitors.ConsoleSettingsHelper') as mock_console:
                    mock_settings.return_value = mock_settings_manager
                    mock_security.return_value = mock_security_manager
                    mock_console.return_value.get_tz_name.return_value = 'UTC'
                    result = await monitor._check_security_state()

        return result, mock_security_manager

    async def test_check_security_state_day_start_transition(self):
        result, mock_security_manager = await self._check_security_state_between(
            last_check_datetime = datetime( 2026, 3, 10, 7, 59, 58, tzinfo = timezone.utc ),
            current_datetime = datetime( 2026, 3, 10, 8, 0, 3, tzinfo = timezone.utc ),
            current_state = SecurityState.NIGHT,
        )
        self.assertEqual( result, 'Transitioned Night → Day' )
        mock_security_manager.update_security_state_auto.assert_called_once_with(
            new_security_state = SecurityState.DAY,
        )

    async def test_check_security_state_night_start_transition(self):
        result, mock_security_manager = await self._check_security_state_between(
            last_check_datetime = datetime( 2026, 3, 10, 22, 59, 58, tzinfo = timezone.utc ),
            current_datetime = datetime( 2026, 3, 10, 23, 0, 3, tzinfo = timezone.utc ),
            current_state = SecurityState.DAY,
        )
        self.assertEqual( result, 'Transitioned Day → Night' )
        mock_security_manager.update_security_state_auto.assert_called_once_with(
            new_security_state = SecurityState.NIGHT,
        )

    async def test_check_security_state_no_change_needed(self):
        result, mock_security_manager = await self._check_security_state_between(
            last_check_datetime = datetime( 2026, 3, 10, 12, 0, 0, tzinfo = timezone.utc ),
            current_datetime = datetime( 2026, 3, 10, 12, 0, 5, tzinfo = timezone.utc ),
            current_state = SecurityState.DAY,
        )
        self.assertEqual( result, 'No change needed (Day mode)' )
        mock_security_manager.update_security_state_auto.assert_not_called()


class TestSecurityMonitorDisabledReminder(AsyncTaskFastTestCase):
    """While the user has security disabled, each schedule start time
    raises a reminder (clearing any earlier one first, which an
    acknowledged alert would otherwise absorb). It is cleared, once, on
    the first poll after security is no longer disabled."""

    # Day starts at 08:00; these polls straddle it or not.
    ACROSS_START = ( datetime( 2026, 3, 10, 7, 59, 58, tzinfo = timezone.utc ),
                     datetime( 2026, 3, 10, 8, 0, 3, tzinfo = timezone.utc ))
    NO_START = ( datetime( 2026, 3, 10, 12, 0, 0, tzinfo = timezone.utc ),
                 datetime( 2026, 3, 10, 12, 0, 5, tzinfo = timezone.utc ))

    def setUp(self):
        super().setUp()
        self.monitor = SecurityMonitor()
        self.mock_alert_manager = Mock()
        self.mock_alert_manager.upsert_alarm_async = AsyncMock()
        self.addCleanup( datetimeproxy.reset )
        return

    async def _poll( self,
                     poll_window           : tuple,
                     security_state        : SecurityState,
                     auto_change_allowed   : bool,
                     is_disabled           : bool,
                     alert_available       : bool  = True ) -> str:
        self.monitor._last_security_state_check_datetime, current_datetime = poll_window
        datetimeproxy.set( current_datetime )

        mock_settings_manager = Mock()
        mock_settings_manager.get_setting_value.side_effect = {
            SecuritySetting.SECURITY_DAY_START: '08:00',
            SecuritySetting.SECURITY_NIGHT_START: '23:00',
        }.get
        mock_security_manager = Mock()
        mock_security_manager.security_state = security_state
        mock_security_manager.auto_change_allowed = auto_change_allowed
        mock_security_manager.is_disabled = is_disabled

        with patch.object( self.monitor, 'settings_manager_async', new_callable = AsyncMock,
                           return_value = mock_settings_manager ):
            with patch.object( self.monitor, 'security_manager_async', new_callable = AsyncMock,
                               return_value = mock_security_manager ):
                with patch.object( self.monitor, 'alert_manager_async', new_callable = AsyncMock,
                                   return_value = self.mock_alert_manager if alert_available else None ):
                    with patch( 'hi.apps.security.monitors.ConsoleSettingsHelper' ) as mock_console:
                        mock_console.return_value.get_tz_name.return_value = 'UTC'
                        return await self.monitor._check_security_state()

    async def _poll_disabled( self, poll_window : tuple ) -> str:
        return await self._poll( poll_window, SecurityState.DISABLED,
                                 auto_change_allowed = False, is_disabled = True )

    async def test_schedule_start_while_disabled_clears_then_raises_reminder(self):
        await self._poll_disabled( self.ACROSS_START )

        signature = SecurityDisabledReminder.signature()
        self.mock_alert_manager.clear_alarms.assert_called_once_with( signature = signature )
        self.mock_alert_manager.upsert_alarm_async.assert_awaited_once()
        alarm = self.mock_alert_manager.upsert_alarm_async.await_args.kwargs['alarm']
        self.assertEqual( alarm.signature, signature )
        # The clear must come first, or an acknowledged earlier reminder absorbs the new one.
        self.assertEqual( [ name for name, _, _ in self.mock_alert_manager.mock_calls ],
                          [ 'clear_alarms', 'upsert_alarm_async' ] )

    async def test_no_reminder_without_schedule_start(self):
        await self._poll_disabled( self.NO_START )
        self.mock_alert_manager.upsert_alarm_async.assert_not_awaited()

    async def test_no_reminder_when_not_user_disabled(self):
        cases = [
            # Snooze and the Away delay are temporarily DISABLED with a
            # pending state; only the Away delay also blocks automation.
            ( 'snoozed', SecurityState.DISABLED, True ),
            ( 'away delayed', SecurityState.DISABLED, False ),
            ( 'away', SecurityState.AWAY, False ),
        ]
        for name, security_state, auto_change_allowed in cases:
            with self.subTest( name ):
                await self._poll( self.ACROSS_START, security_state,
                                  auto_change_allowed = auto_change_allowed, is_disabled = False )
                self.mock_alert_manager.upsert_alarm_async.assert_not_awaited()
            continue
        return

    async def test_reminder_cleared_once_after_reenabling(self):
        await self._poll_disabled( self.ACROSS_START )
        self.mock_alert_manager.clear_alarms.reset_mock()

        for _ in range( 2 ):
            await self._poll( self.NO_START, SecurityState.DAY,
                              auto_change_allowed = True, is_disabled = False )
            continue
        self.mock_alert_manager.clear_alarms.assert_called_once_with(
            signature = SecurityDisabledReminder.signature(),
        )

    async def test_reminder_clear_retried_when_alert_manager_unavailable(self):
        await self._poll_disabled( self.ACROSS_START )
        self.mock_alert_manager.clear_alarms.reset_mock()

        await self._poll( self.NO_START, SecurityState.DAY, auto_change_allowed = True,
                          is_disabled = False, alert_available = False )
        await self._poll( self.NO_START, SecurityState.DAY, auto_change_allowed = True,
                          is_disabled = False )
        self.mock_alert_manager.clear_alarms.assert_called_once_with(
            signature = SecurityDisabledReminder.signature(),
        )

    async def test_backward_clock_jump_is_not_a_schedule_start(self):
        # Polled just after the start, then the clock went back to just before it.
        backward_across_start = ( self.ACROSS_START[1], self.ACROSS_START[0] )

        await self._poll_disabled( backward_across_start )
        self.mock_alert_manager.upsert_alarm_async.assert_not_awaited()

        result = await self._poll( backward_across_start, SecurityState.NIGHT,
                                   auto_change_allowed = True, is_disabled = False )
        self.assertTrue( result.startswith( 'No change needed' ), result )
