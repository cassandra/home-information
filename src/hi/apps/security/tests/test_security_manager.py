import logging
from datetime import datetime, timezone
from unittest.mock import Mock, patch
from threading import Timer
import threading

from django.core.exceptions import BadRequest
from django.test import RequestFactory

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.security.enums import SecurityLevel, SecurityState, SecurityStateAction
from hi.apps.security.security_manager import SecurityManager
from hi.apps.security.settings import SecuritySetting
from hi.apps.security.transient_models import SecurityStatusData
from hi.constants import DIVID
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestSecurityManager(BaseTestCase):

    def setUp(self):
        super().setUp()
        # Reset singleton instance for each test
        SecurityManager._instance = None

    def test_security_manager_singleton_behavior(self):
        """Test SecurityManager singleton pattern - critical for system consistency."""
        manager1 = SecurityManager()
        manager2 = SecurityManager()
        
        # Should be the same instance
        self.assertIs(manager1, manager2)
        
        # Should maintain state across references
        manager1._security_state = SecurityState.AWAY
        self.assertEqual(manager2._security_state, SecurityState.AWAY)

    def test_security_manager_initialization_state(self):
        """Test initial state values - important for system startup."""
        manager = SecurityManager()
        
        # Should start with default values
        self.assertEqual(manager._security_state, SecurityState.default())
        self.assertEqual(manager._security_level, SecurityLevel.OFF)
        self.assertIsNone(manager._delayed_security_state_timer)
        self.assertIsNone(manager._delayed_security_state)
        self.assertFalse(manager._was_initialized)

    @patch('hi.apps.security.security_manager.get_safe_cache_client')
    def test_ensure_initialized_tracking(self, mock_get_redis_client):
        """Test initialization tracking - important for lazy loading."""
        mock_redis = Mock()
        mock_get_redis_client.return_value = mock_redis
        mock_redis.get.return_value = None
        
        manager = SecurityManager()
        
        # Should start uninitialized
        self.assertFalse(manager._was_initialized)
        
        # Should initialize once
        with patch.object(manager, 'settings_manager') as mock_settings:
            mock_settings_manager = Mock()
            mock_settings.return_value = mock_settings_manager
            mock_settings_manager.get_setting_value.side_effect = ['08:00', '23:00']
            
            manager.ensure_initialized()
            self.assertTrue(manager._was_initialized)
            
            # Should not reinitialize
            manager.ensure_initialized()
            self.assertTrue(manager._was_initialized)

    def test_update_security_state_immediate_state_level_mapping(self):
        """Test state to level mapping - critical for security system behavior."""
        manager = SecurityManager()
        
        # Test DISABLED -> OFF
        manager.update_security_state_immediate(SecurityState.DISABLED)
        self.assertEqual(manager.security_state, SecurityState.DISABLED)
        self.assertEqual(manager.security_level, SecurityLevel.OFF)
        
        # Test DAY -> LOW
        manager.update_security_state_immediate(SecurityState.DAY)
        self.assertEqual(manager.security_state, SecurityState.DAY)
        self.assertEqual(manager.security_level, SecurityLevel.LOW)
        
        # Test NIGHT -> HIGH
        manager.update_security_state_immediate(SecurityState.NIGHT)
        self.assertEqual(manager.security_state, SecurityState.NIGHT)
        self.assertEqual(manager.security_level, SecurityLevel.HIGH)
        
        # Test AWAY -> HIGH
        manager.update_security_state_immediate(SecurityState.AWAY)
        self.assertEqual(manager.security_state, SecurityState.AWAY)
        self.assertEqual(manager.security_level, SecurityLevel.HIGH)

    @patch('hi.apps.security.security_manager.get_safe_cache_client')
    def test_update_security_state_immediate_redis_caching(self, mock_get_redis_client):
        """Test Redis state caching - important for persistence across restarts."""
        mock_redis = Mock()
        mock_get_redis_client.return_value = mock_redis
        
        manager = SecurityManager()
        manager.update_security_state_immediate(SecurityState.AWAY)
        
        # Should cache state in Redis
        mock_redis.set.assert_called_with(
            SecurityManager.SECURITY_STATE_CACHE_KEY,
            str(SecurityState.AWAY)
        )

    def test_update_security_state_immediate_cancels_delayed_transitions(self):
        """Test immediate update cancels delayed transitions - critical for state consistency."""
        manager = SecurityManager()
        
        # Set up a delayed transition
        mock_timer = Mock(spec=Timer)
        manager._delayed_security_state_timer = mock_timer
        manager._delayed_security_state = SecurityState.AWAY
        
        # Immediate update should cancel delayed state
        manager.update_security_state_immediate(SecurityState.DAY)
        
        mock_timer.cancel.assert_called_once()
        self.assertIsNone(manager._delayed_security_state)
        self.assertIsNone(manager._delayed_security_state_timer)

    def _user_action( self,
                      security_state_action  : SecurityStateAction,
                      security_state         : SecurityState  = SecurityState.DAY,
                      delay_setting_value    : str            = '5' ):
        """ Apply a user action with Timer and settings mocked; returns (manager, mock Timer class). """
        manager = SecurityManager()
        self._patch_redis_client()
        manager._security_state = security_state
        timer_patcher = patch( 'hi.apps.security.security_manager.Timer' )
        mock_timer_class = timer_patcher.start()
        self.addCleanup( timer_patcher.stop )
        with patch.object( manager, 'settings_manager' ) as mock_settings:
            mock_settings.return_value.get_setting_value.return_value = delay_setting_value
            manager.update_security_state_user( security_state_action )
        return manager, mock_timer_class

    def test_update_security_state_user_immediate_actions(self):
        """Disable/Day/Night apply at once, with no delayed transition."""
        cases = [
            ( SecurityStateAction.DISABLE, SecurityState.DISABLED ),
            ( SecurityStateAction.SET_DAY, SecurityState.DAY ),
            ( SecurityStateAction.SET_NIGHT, SecurityState.NIGHT ),
        ]
        for security_state_action, expected_security_state in cases:
            with self.subTest( security_state_action = security_state_action ):
                SecurityManager._instance = None
                manager, mock_timer_class = self._user_action( security_state_action,
                                                               security_state = SecurityState.EVENING )
                self.assertEqual( manager.security_state, expected_security_state )
                self.assertIsNone( manager._delayed_security_state )
                mock_timer_class.assert_not_called()
            continue
        return

    def test_update_security_state_user_away_action_with_delay(self):
        manager, mock_timer_class = self._user_action( SecurityStateAction.SET_AWAY, delay_setting_value = '3' )
        self.assertEqual( manager.security_state, SecurityState.DISABLED )
        self.assertEqual( manager._delayed_security_state, SecurityState.AWAY )
        self.assertEqual( manager._delayed_security_action, SecurityStateAction.SET_AWAY )
        self.assertEqual( mock_timer_class.call_args[0][0], 180 )

    def test_update_security_state_user_away_action_with_zero_delay(self):
        """A zero AWAY delay setting still transitions to AWAY, after the minimum delay."""
        manager, mock_timer_class = self._user_action( SecurityStateAction.SET_AWAY, delay_setting_value = '0' )
        self.assertEqual( manager._delayed_security_state, SecurityState.AWAY )
        self.assertEqual( mock_timer_class.call_args[0][0], SecurityManager.MIN_TRANSITION_DELAY_SECS )

    def test_update_security_state_user_snooze_action(self):
        """Snoozing an active state returns to it after the delay."""
        manager, mock_timer_class = self._user_action( SecurityStateAction.SNOOZE,
                                                       security_state = SecurityState.NIGHT )
        self.assertEqual( manager.security_state, SecurityState.DISABLED )
        self.assertEqual( manager._delayed_security_state, SecurityState.NIGHT )
        self.assertEqual( manager._delayed_security_action, SecurityStateAction.SNOOZE )
        self.assertEqual( mock_timer_class.call_args[0][0], 300 )

    def test_update_security_state_user_invalid_delay_setting(self):
        """An unparseable delay setting falls back to the default delay."""
        manager, mock_timer_class = self._user_action( SecurityStateAction.SET_AWAY,
                                                       delay_setting_value = 'invalid' )
        self.assertEqual( mock_timer_class.call_args[0][0], SecurityManager.DEFAULT_TRANSITION_DELAY_SECS )

    def test_update_security_state_user_unsupported_action(self):
        """Test unsupported action handling - raises BadRequest."""
        manager = SecurityManager()
        
        # Create a mock action that's not in the enum
        mock_action = Mock()
        mock_action.__str__ = Mock(return_value='INVALID_ACTION')
        
        with self.assertRaises(BadRequest):
            manager.update_security_state_user(mock_action)

    @patch('hi.apps.security.security_manager.Timer')
    @patch('hi.apps.security.security_manager.get_safe_cache_client')
    def test_update_security_state_delayed_timer_setup(self, mock_get_redis_client, mock_timer_class):
        """Test delayed state timer setup and Redis caching."""
        mock_redis = Mock()
        mock_get_redis_client.return_value = mock_redis
        mock_timer = Mock()
        mock_timer_class.return_value = mock_timer
        
        manager = SecurityManager()
        manager._update_security_state_delayed(SecurityStateAction.SET_AWAY, SecurityState.AWAY, 300)
        
        # Should create and start timer
        mock_timer_class.assert_called_once_with(300, manager._apply_delayed_state)
        mock_timer.start.assert_called_once()
        
        # Should cache future state in Redis
        mock_redis.set.assert_called_with(
            SecurityManager.SECURITY_STATE_CACHE_KEY,
            str(SecurityState.AWAY)
        )
        
        # Should track delayed state
        self.assertEqual(manager._delayed_security_state, SecurityState.AWAY)
        self.assertEqual(manager._delayed_security_state_timer, mock_timer)

    @patch('hi.apps.security.security_manager.Timer')
    def test_update_security_state_delayed_cancels_existing_timer(self, mock_timer_class):
        """Test delayed state update cancels existing timer."""
        manager = SecurityManager()
        
        # Set up existing timer
        existing_timer = Mock()
        manager._delayed_security_state_timer = existing_timer
        
        new_timer = Mock()
        mock_timer_class.return_value = new_timer
        
        manager._update_security_state_delayed(SecurityStateAction.SET_AWAY, SecurityState.AWAY, 300)
        
        # Should cancel existing timer
        existing_timer.cancel.assert_called_once()

    def _patch_redis_client(self):
        """
        The manager resolves its cache client per use so that a reconnect
        reaches this singleton, so tests patch the resolver rather than
        assigning an instance attribute.
        """
        patcher = patch( 'hi.apps.security.security_manager.get_safe_cache_client',
                         return_value = Mock() )
        patcher.start()
        self.addCleanup( patcher.stop )
        return

    def _pending_transition( self, delayed_security_state : SecurityState ) -> SecurityManager:
        """ A manager whose pending timer is this thread, as when the Timer fires its callback. """
        manager = SecurityManager()
        manager._delayed_security_state = delayed_security_state
        manager._delayed_security_state_timer = threading.current_thread()
        self._patch_redis_client()
        return manager

    def test_apply_delayed_state(self):
        """Test apply delayed state - calls immediate update with delayed state."""
        manager = self._pending_transition( SecurityState.AWAY )

        with patch.object(manager, 'update_security_state_immediate') as mock_update:
            manager._apply_delayed_state()

            mock_update.assert_called_once_with(new_security_state=SecurityState.AWAY, lock_acquired=True)

    def test_apply_delayed_state_ignores_superseded_timer(self):
        """A timer replaced just as it fired (e.g., snoozing again) applies nothing."""
        manager = self._pending_transition( SecurityState.NIGHT )
        newer_timer = Mock()
        manager._delayed_security_state_timer = newer_timer

        with patch.object(manager, 'update_security_state_immediate') as mock_update:
            manager._apply_delayed_state()

        mock_update.assert_not_called()
        newer_timer.cancel.assert_not_called()

    def test_apply_delayed_state_away_sets_lock_timestamp(self):
        """Test delayed AWAY transition sets console auto-lock timestamp."""
        manager = self._pending_transition( SecurityState.AWAY )

        with patch.object( manager, 'update_security_state_immediate' ):
            manager._apply_delayed_state()

        manager._redis_client.set.assert_called_once_with(
            SecurityManager.CONSOLE_AWAY_LOCK_TIMESTAMP_CACHE_KEY,
            manager._redis_client.set.call_args[0][1],  # timestamp string
        )
        return

    def test_apply_delayed_state_non_away_does_not_set_timestamp(self):
        """Test delayed non-AWAY transition does not set auto-lock timestamp."""
        manager = self._pending_transition( SecurityState.NIGHT )

        with patch.object( manager, 'update_security_state_immediate' ):
            manager._apply_delayed_state()

        manager._redis_client.set.assert_not_called()
        return

    def test_leaving_away_deletes_lock_timestamp(self):
        """Test transitioning out of AWAY deletes the auto-lock timestamp."""
        manager = SecurityManager()
        manager._security_state = SecurityState.AWAY
        self._patch_redis_client()

        manager.update_security_state_immediate( SecurityState.DAY )

        manager._redis_client.delete.assert_called_once_with(
            SecurityManager.CONSOLE_AWAY_LOCK_TIMESTAMP_CACHE_KEY,
        )
        return

    def test_staying_in_away_does_not_delete_timestamp(self):
        """Test re-entering AWAY does not delete the auto-lock timestamp."""
        manager = SecurityManager()
        manager._security_state = SecurityState.AWAY
        self._patch_redis_client()

        manager.update_security_state_immediate( SecurityState.AWAY )

        manager._redis_client.delete.assert_not_called()
        return

    def test_non_away_transition_does_not_delete_timestamp(self):
        """Test non-AWAY to non-AWAY transition does not delete timestamp."""
        manager = SecurityManager()
        manager._security_state = SecurityState.DAY
        self._patch_redis_client()

        manager.update_security_state_immediate( SecurityState.NIGHT )

        manager._redis_client.delete.assert_not_called()
        return

    @patch('hi.apps.security.security_manager.get_safe_cache_client')
    def test_initialize_away_sets_lock_timestamp(self, mock_get_redis_client):
        """Test initializing with AWAY state sets a fresh lock timestamp."""
        mock_redis = Mock()
        mock_get_redis_client.return_value = mock_redis
        mock_redis.get.return_value = str( SecurityState.AWAY )

        manager = SecurityManager()
        manager._initialize_security_state()

        # Should set the lock timestamp (second set call after the state set)
        set_calls = mock_redis.set.call_args_list
        timestamp_calls = [
            c for c in set_calls
            if c[0][0] == SecurityManager.CONSOLE_AWAY_LOCK_TIMESTAMP_CACHE_KEY
        ]
        self.assertEqual( len( timestamp_calls ), 1 )
        return

    def _initialize_with_schedule( self, cached_state : SecurityState, start_time_map : dict ) -> SecurityManager:
        manager = SecurityManager()
        self._patch_redis_client()
        manager._redis_client.get.return_value = str( cached_state )
        datetimeproxy.set( datetime( 2026, 3, 10, 2, 0, tzinfo = timezone.utc ))
        self.addCleanup( datetimeproxy.reset )

        mock_settings_manager = Mock()
        mock_settings_manager.get_setting_value.side_effect = start_time_map.get
        with patch.object( manager, 'settings_manager', return_value = mock_settings_manager ):
            with patch( 'hi.apps.security.security_manager.ConsoleSettingsHelper' ) as mock_console:
                mock_console.return_value.get_tz_name.return_value = 'UTC'
                manager._initialize_security_state()
        return manager

    def test_initialize_auto_changeable_cached_state_uses_schedule(self):
        manager = self._initialize_with_schedule(
            cached_state = SecurityState.DAY,
            start_time_map = {
                SecuritySetting.SECURITY_DAY_START: '08:00',
                SecuritySetting.SECURITY_NIGHT_START: '23:00',
            },
        )
        self.assertEqual( manager.security_state, SecurityState.NIGHT )
        self.assertEqual( manager.security_level, SecurityLevel.HIGH )
        return

    def test_initialize_with_empty_schedule_leaves_state_unchanged(self):
        manager = self._initialize_with_schedule(
            cached_state = SecurityState.DAY,
            start_time_map = {},
        )
        self.assertEqual( manager.security_state, SecurityState.default() )
        self.assertEqual( manager.security_level, SecurityLevel.OFF )
        return

    # Pending transitions, as ( delayed action, pending state ).
    AWAY_DELAYED = ( SecurityStateAction.SET_AWAY, SecurityState.AWAY )
    SNOOZED_EVENING = ( SecurityStateAction.SNOOZE, SecurityState.EVENING )
    SNOOZED_AWAY = ( SecurityStateAction.SNOOZE, SecurityState.AWAY )

    def _apply_user_action( self,
                            security_state_action  : SecurityStateAction,
                            security_state         : SecurityState,
                            delayed_transition     : tuple          = None,
                            start_time_map         : dict           = None ) -> SecurityManager:
        """ Apply the user action at 02:00 UTC (schedule says NIGHT) from the given state and pending transition. """
        manager = SecurityManager()
        self._patch_redis_client()
        timer_patcher = patch( 'hi.apps.security.security_manager.Timer' )
        timer_patcher.start()
        self.addCleanup( timer_patcher.stop )
        manager._security_state = security_state
        if delayed_transition:
            manager._delayed_security_action, manager._delayed_security_state = delayed_transition
            manager._delayed_security_state_timer = Mock()
        datetimeproxy.set( datetime( 2026, 3, 10, 2, 0, tzinfo = timezone.utc ))
        self.addCleanup( datetimeproxy.reset )

        if start_time_map is None:
            start_time_map = {
                SecuritySetting.SECURITY_DAY_START: '08:00',
                SecuritySetting.SECURITY_NIGHT_START: '23:00',
            }
        mock_settings_manager = Mock()
        mock_settings_manager.get_setting_value.side_effect = start_time_map.get
        with patch.object( manager, 'settings_manager', return_value = mock_settings_manager ):
            with patch( 'hi.apps.security.security_manager.ConsoleSettingsHelper' ) as mock_console:
                mock_console.return_value.get_tz_name.return_value = 'UTC'
                manager.update_security_state_user( security_state_action )
        return manager

    def _resume( self, security_state : SecurityState, delayed_transition : tuple = None,
                 start_time_map : dict = None ) -> SecurityManager:
        return self._apply_user_action( SecurityStateAction.RESUME, security_state,
                                        delayed_transition, start_time_map )

    def _snooze( self, security_state : SecurityState, delayed_transition : tuple = None ) -> SecurityManager:
        return self._apply_user_action( SecurityStateAction.SNOOZE, security_state, delayed_transition )

    def test_snooze_while_off_returns_to_resume_state(self):
        cases = [
            ( 'disabled', None, SecurityState.NIGHT ),
            ( 'away delayed', self.AWAY_DELAYED, SecurityState.NIGHT ),
            ( 'already snoozed', self.SNOOZED_EVENING, SecurityState.EVENING ),
            ( 'already snoozed from away', self.SNOOZED_AWAY, SecurityState.AWAY ),
        ]
        for name, delayed_transition, expected_return_state in cases:
            with self.subTest( name ):
                SecurityManager._instance = None
                manager = self._snooze( SecurityState.DISABLED, delayed_transition )
                self.assertEqual( manager.security_state, SecurityState.DISABLED )
                self.assertEqual( manager._delayed_security_state, expected_return_state )
                self.assertEqual( manager._delayed_security_action, SecurityStateAction.SNOOZE )
            continue
        return

    def test_snooze_while_active_returns_to_same_state(self):
        for security_state in ( SecurityState.DAY, SecurityState.AWAY ):
            with self.subTest( security_state = security_state ):
                SecurityManager._instance = None
                manager = self._snooze( security_state )
                self.assertEqual( manager.security_state, SecurityState.DISABLED )
                self.assertEqual( manager._delayed_security_state, security_state )
                self.assertEqual( manager._delayed_security_action, SecurityStateAction.SNOOZE )
            continue
        return

    def test_resume_from_overrides_goes_to_scheduled_state(self):
        cases = [
            ( 'disabled', SecurityState.DISABLED, None ),
            ( 'away', SecurityState.AWAY, None ),
            ( 'away delayed', SecurityState.DISABLED, self.AWAY_DELAYED ),
        ]
        for name, security_state, delayed_transition in cases:
            with self.subTest( name ):
                SecurityManager._instance = None
                manager = self._resume( security_state, delayed_transition )
                self.assertEqual( manager.security_state, SecurityState.NIGHT )
                self.assertIsNone( manager._delayed_security_action )
                self.assertIsNone( manager._delayed_security_state )
                self.assertIsNone( manager._delayed_security_state_timer )
            continue
        return

    def test_resume_from_snooze_goes_to_pending_state_not_schedule(self):
        # Schedule says NIGHT; the snooze's pending state wins, even when it is AWAY.
        for delayed_transition in ( self.SNOOZED_EVENING, self.SNOOZED_AWAY ):
            with self.subTest( delayed_transition = delayed_transition ):
                SecurityManager._instance = None
                manager = self._resume( SecurityState.DISABLED, delayed_transition )
                self.assertEqual( manager.security_state, delayed_transition[1] )
                self.assertIsNone( manager._delayed_security_state )
            continue
        return

    def test_is_disabled_only_for_user_disable(self):
        cases = [
            ( 'disabled', SecurityState.DISABLED, None, True ),
            ( 'snoozed', SecurityState.DISABLED, self.SNOOZED_EVENING, False ),
            ( 'away delayed', SecurityState.DISABLED, self.AWAY_DELAYED, False ),
            ( 'day', SecurityState.DAY, None, False ),
        ]
        for name, security_state, delayed_transition, expected in cases:
            with self.subTest( name ):
                SecurityManager._instance = None
                manager = SecurityManager()
                manager._security_state = security_state
                if delayed_transition:
                    manager._delayed_security_action, manager._delayed_security_state = delayed_transition
                self.assertEqual( manager.is_disabled, expected )
            continue
        return

    def test_resume_without_schedule_falls_back(self):
        manager = self._resume( SecurityState.DISABLED, start_time_map = {} )
        self.assertEqual( manager.security_state, SecurityManager.RESUME_FALLBACK_SECURITY_STATE )
        return

    def test_update_security_state_auto_blocked_by_state(self):
        """Test auto update blocked by non-auto-changeable state."""
        manager = SecurityManager()
        manager._security_state = SecurityState.DISABLED  # auto_change_allowed = False
        
        with patch.object(manager, 'update_security_state_immediate') as mock_update:
            manager.update_security_state_auto(SecurityState.DAY)
            
            # Should not update when auto change is not allowed
            mock_update.assert_not_called()

    def test_update_security_state_auto_no_delayed_state(self):
        """Test auto update with no delayed state - normal immediate update."""
        manager = SecurityManager()
        manager._security_state = SecurityState.DAY  # auto_change_allowed = True
        manager._delayed_security_state = None
        
        with patch.object(manager, 'update_security_state_immediate') as mock_update:
            manager.update_security_state_auto(SecurityState.NIGHT)
            
            mock_update.assert_called_once_with(
                new_security_state=SecurityState.NIGHT,
                lock_acquired=True
            )

    def test_update_security_state_auto_blocked_by_delayed_state(self):
        """Test auto update blocked by non-auto-changeable delayed state."""
        manager = SecurityManager()
        manager._security_state = SecurityState.DISABLED  # Transitional state of SET_AWAY
        manager._delayed_security_state = SecurityState.AWAY  # auto_change_allowed = False
        
        with patch.object(manager, 'update_security_state_immediate') as mock_update:
            manager.update_security_state_auto(SecurityState.NIGHT)
            
            # Should not update when delayed state doesn't allow auto change
            mock_update.assert_not_called()

    def test_update_security_state_auto_updates_snooze_target(self):
        """Test auto update modifies snooze target state - important for time transitions."""
        manager = SecurityManager()
        manager._security_state = SecurityState.DISABLED  # Transitional state of SNOOZE
        manager._delayed_security_state = SecurityState.NIGHT  # Snoozing NIGHT state (auto_change_allowed = True)
        self._patch_redis_client()
        
        with patch.object(manager, 'update_security_state_immediate') as mock_update:
            manager.update_security_state_auto(SecurityState.DAY)
            mock_update.assert_not_called()
        
        # Should update the delayed state to honor time-based transition
        self.assertEqual(manager._delayed_security_state, SecurityState.DAY)
        self.assertTrue(manager.auto_change_allowed)

    def test_get_security_status_data_basic_states(self):
        """Test security status data generation for basic states."""
        manager = SecurityManager()
        
        # Test DAY state
        manager._security_state = SecurityState.DAY
        manager._security_level = SecurityLevel.LOW
        status = manager.get_security_status_data()
        
        self.assertIsInstance(status, SecurityStatusData)
        self.assertEqual(status.current_security_level, SecurityLevel.LOW)
        self.assertEqual(status.current_security_state, SecurityState.DAY)
        self.assertEqual(status.current_action, SecurityStateAction.SET_DAY)
        self.assertEqual(status.current_action_label, 'Day')

    def test_get_security_status_data_delayed_away_state(self):
        """Test security status data with delayed away transition."""
        manager = SecurityManager()
        manager._security_state = SecurityState.DISABLED
        manager._delayed_security_action = SecurityStateAction.SET_AWAY
        manager._delayed_security_state = SecurityState.AWAY
        
        status = manager.get_security_status_data()
        
        self.assertEqual(status.current_action_label, SecurityManager.SECURITY_STATE_LABEL_DELAYED_AWAY)
        self.assertEqual(status.current_action, SecurityStateAction.SET_AWAY)

    def test_get_security_status_data_snoozed_state(self):
        """Test security status data with snoozed state."""
        manager = SecurityManager()
        manager._security_state = SecurityState.DISABLED
        manager._delayed_security_action = SecurityStateAction.SNOOZE

        # Snoozing AWAY targets AWAY, like the Away delay, but is still a snooze.
        for delayed_security_state in ( SecurityState.NIGHT, SecurityState.AWAY ):
            with self.subTest( delayed_security_state = delayed_security_state ):
                manager._delayed_security_state = delayed_security_state
                status = manager.get_security_status_data()
                self.assertEqual(status.current_action_label, SecurityManager.SECURITY_STATE_LABEL_SNOOZED)
                self.assertEqual(status.current_action, SecurityStateAction.SNOOZE)
            continue

    @patch('hi.apps.security.security_manager.get_template')
    def test_get_status_id_replace_map_template_rendering(self, mock_get_template):
        """Test status ID replace map template rendering."""
        mock_template = Mock()
        mock_get_template.return_value = mock_template
        mock_template.render.return_value = '<div>Security Control</div>'
        
        manager = SecurityManager()
        request = RequestFactory().get('/')
        
        result = manager.get_status_id_replace_map(request)
        
        # Should render template with security status data
        mock_get_template.assert_called_once()
        mock_template.render.assert_called_once()
        
        # Should return proper div ID mapping
        expected_result = {
            DIVID['SECURITY_STATE_CONTROL']: '<div>Security Control</div>'
        }
        self.assertEqual(result, expected_result)

    def test_thread_safety_concurrent_state_updates(self):
        """Test thread safety of concurrent state updates - critical for multi-threaded access."""
        manager = SecurityManager()
        results = []
        errors = []
        
        def update_state(state):
            try:
                manager.update_security_state_immediate(state)
                results.append(manager.security_state)
            except Exception as e:
                errors.append(e)
        
        # Create multiple threads updating state concurrently
        threads = []
        states = [SecurityState.DAY, SecurityState.NIGHT, SecurityState.AWAY, SecurityState.DISABLED] * 5
        
        for state in states:
            thread = threading.Thread(target=update_state, args=(state,))
            threads.append(thread)
        
        # Start all threads
        for thread in threads:
            thread.start()
        
        # Wait for completion
        for thread in threads:
            thread.join()
        
        # Should complete without errors
        self.assertEqual(len(errors), 0)
        self.assertEqual(len(results), len(states))
        
        # Final state should be one of the valid states
        self.assertIn(manager.security_state, [SecurityState.DAY, SecurityState.NIGHT, SecurityState.AWAY, SecurityState.DISABLED])
