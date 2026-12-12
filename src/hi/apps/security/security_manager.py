import logging
from threading import Timer, Lock, current_thread
from typing import Dict, Optional, Tuple

from django.core.exceptions import BadRequest
from django.http import HttpRequest
from django.template.loader import get_template

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.common.redis_client import get_safe_cache_client
from hi.apps.common.singleton import Singleton
from hi.apps.config.settings_mixins import SettingsMixin
from hi.apps.console.console_helper import ConsoleSettingsHelper

from hi.constants import DIVID

from .constants import SecurityConstants
from .enums import SecurityLevel, SecurityState, SecurityStateAction
from .security_schedule import SecuritySchedule
from .settings import SecuritySetting
from .transient_models import SecurityStatusData

logger = logging.getLogger(__name__)


class SecurityManager( Singleton, SettingsMixin ):

    DEFAULT_TRANSITION_DELAY_SECS = 5 * 60
    MIN_TRANSITION_DELAY_SECS = 1
    SECURITY_STATE_LABEL_DELAYED_AWAY = 'Away (Delayed)'
    SECURITY_STATE_LABEL_SNOOZED = 'Snoozed'

    # Where RESUME goes when no schedule start times are configured.
    RESUME_FALLBACK_SECURITY_STATE = SecurityState.DAY

    # The user actions that go through a delayed transition.
    TRANSITION_DELAY_SETTING_MAP = {
        SecurityStateAction.SET_AWAY : SecuritySetting.SECURITY_AWAY_DELAY_MINS,
        SecurityStateAction.SNOOZE   : SecuritySetting.SECURITY_SNOOZE_DELAY_MINS,
    }

    SECURITY_STATE_CACHE_KEY = 'hi.security.state'
    CONSOLE_AWAY_LOCK_TIMESTAMP_CACHE_KEY = 'hi.console.away.lock_timestamp'
    
    def __init_singleton__(self):
        self._security_state = SecurityState.default()
        self._security_level = SecurityLevel.OFF

        # A pending delayed transition: the user action that started it
        # (SET_AWAY or SNOOZE; both may target AWAY, so the target alone
        # cannot tell them apart), the state it will apply, and its timer.
        self._delayed_security_action = None
        self._delayed_security_state = None
        self._delayed_security_state_timer = None

        self._security_status_lock = Lock()
        self._was_initialized = False
        return

    @property
    def _redis_client(self):
        # Resolved on each use rather than captured: this is a singleton, so a
        # client captured while Redis was unreachable would stay unusable for
        # the life of the process even after the connection is re-established.
        # Losing the cache here costs a reset default, so degrading is correct.
        return get_safe_cache_client()
    
    def cleanup(self):
        """Clean up resources, particularly timer threads."""
        if self._delayed_security_state_timer:
            self._delayed_security_state_timer.cancel()
            self._delayed_security_state_timer = None
        self._delayed_security_action = None
        self._delayed_security_state = None
        return

    def ensure_initialized(self):
        if self._was_initialized:
            return
        try:
            self._initialize_security_state()
        except Exception:
            logger.exception( 'Problem trying to initialize security state' )
            self._security_state = SecurityState.DISABLED
        self._was_initialized = True
        return
    
    @property
    def security_state(self) -> SecurityState:
        return self._security_state

    @property
    def security_level(self) -> SecurityLevel:
        return self._security_level

    def get_console_away_lock_timestamp( self ) -> Optional[str]:
        return self._redis_client.get( self.CONSOLE_AWAY_LOCK_TIMESTAMP_CACHE_KEY )
    
    def get_security_status_data(self) -> SecurityStatusData:
        with self._security_status_lock:
            current_action_label = self._security_state.label
            current_action = self._security_state.action

            if self._is_snoozed:
                current_action_label = self.SECURITY_STATE_LABEL_SNOOZED
                current_action = SecurityStateAction.SNOOZE
            elif self._delayed_security_action == SecurityStateAction.SET_AWAY:
                current_action_label = self.SECURITY_STATE_LABEL_DELAYED_AWAY
                current_action = SecurityStateAction.SET_AWAY
                    
            return SecurityStatusData(
                current_security_level = self._security_level,
                current_security_state = self._security_state,
                current_action = current_action,
                current_action_label = current_action_label,
            )
        return

    def get_status_id_replace_map( self, request : HttpRequest ) -> Dict[ str, str ]:

        security_status_data = self.get_security_status_data()
        context = { 'security_status_data': security_status_data }
        template = get_template( SecurityConstants.SECURITY_STATE_CONTROL_TEMPLATE_NAME )
        security_control_html_str = template.render( context, request = request )
        return {
            DIVID['SECURITY_STATE_CONTROL']: security_control_html_str,
        }

    def update_security_state_user( self, security_state_action : SecurityStateAction ):
        delay_secs = self._transition_delay_secs( security_state_action )
        self._update_security_state(
            security_state_action = security_state_action,
            delay_secs = delay_secs,
        )
        return

    def _transition_delay_secs( self, security_state_action : SecurityStateAction ) -> int:
        delay_setting = self.TRANSITION_DELAY_SETTING_MAP.get( security_state_action )
        if not delay_setting:
            return 0
        delay_mins_str = self.settings_manager().get_setting_value( delay_setting )
        if not delay_mins_str:
            delay_secs = 0
        else:
            try:
                delay_secs = int(delay_mins_str) * 60
            except (TypeError,ValueError):
                logger.error( f'Bad security state delay minutes setting "{delay_mins_str}"' )
                delay_secs = self.DEFAULT_TRANSITION_DELAY_SECS

        # A future state is only applied through the delayed transition,
        # so a zero delay setting (e.g., AWAY delay of 0) must still delay.
        return max( delay_secs, self.MIN_TRANSITION_DELAY_SECS )

    def _update_security_state( self,
                                security_state_action  : SecurityStateAction,
                                delay_secs             : int ):
        # Where an action goes depends on the current (possibly pending)
        # state, so it is decided under the lock: otherwise a concurrent
        # scheduler update to a snooze's pending state could be lost.
        with self._security_status_lock:
            immediate_security_state, future_security_state = self._user_action_security_states(
                security_state_action = security_state_action,
            )
            self.update_security_state_immediate(
                new_security_state = immediate_security_state,
                lock_acquired = True,
            )
            if future_security_state:
                self._update_security_state_delayed(
                    delayed_security_action = security_state_action,
                    target_security_state = future_security_state,
                    delay_secs = delay_secs,
                    lock_acquired = True,
                )
        return

    def _user_action_security_states(
            self,
            security_state_action : SecurityStateAction ) -> Tuple[ SecurityState, Optional[ SecurityState ]]:
        """ The state to apply now, and the state to apply after the delay (if any). Caller holds the lock. """
        if security_state_action == SecurityStateAction.SET_AWAY:
            return ( SecurityState.DISABLED, SecurityState.AWAY )
        if security_state_action == SecurityStateAction.SNOOZE:
            return ( SecurityState.DISABLED, self._snooze_return_security_state() )
        if security_state_action == SecurityStateAction.RESUME:
            return ( self._resume_security_state(), None )
        try:
            return ( SecurityState.from_action( security_state_action ), None )
        except ValueError:
            logger.error( f'Unsupported security state action "{security_state_action}"' )
            raise BadRequest( 'Unsupported security state action.' )

    def _update_security_state_delayed( self,
                                        delayed_security_action  : SecurityStateAction,
                                        target_security_state    : SecurityState,
                                        delay_secs               : int,
                                        lock_acquired            : bool          = False ):
        if not lock_acquired:
            self._security_status_lock.acquire()
        try:
            self._delayed_security_action = delayed_security_action
            self._delayed_security_state = target_security_state
            if self._delayed_security_state_timer:
                self._delayed_security_state_timer.cancel()
            self._delayed_security_state_timer = Timer( delay_secs, self._apply_delayed_state )
            self._delayed_security_state_timer.start()

            # N.B. We want to set the cached security state to the desired
            # future state.  Otherwise, if system restarts during the
            # SNOOZE or SET_AWAY transition period, it will come back up in
            # the (transitional) DISABLED state, which is undesirable.
            #
            self._redis_client.set( self.SECURITY_STATE_CACHE_KEY, str(self._delayed_security_state ))
            
        finally:
            if not lock_acquired:
                self._security_status_lock.release()
        return

    def _apply_delayed_state( self ):
        """ Timer callback: runs on the timer's own thread. """
        with self._security_status_lock:
            # A timer that was replaced (e.g., snoozing again) or cancelled
            # just as it fired must not apply its state or cancel the newer
            # timer.
            if current_thread() is not self._delayed_security_state_timer:
                logger.debug( 'Ignoring a superseded delayed security state timer.' )
                return
            delayed_security_state = self._delayed_security_state
            logger.debug( f'Applying delayed security state = {delayed_security_state}' )
            self.update_security_state_immediate(
                new_security_state = delayed_security_state,
                lock_acquired = True,
            )
            if delayed_security_state == SecurityState.AWAY:
                self._set_console_away_lock_timestamp()
        return

    def _set_console_away_lock_timestamp( self ) -> None:
        self._redis_client.set(
            self.CONSOLE_AWAY_LOCK_TIMESTAMP_CACHE_KEY,
            str( datetimeproxy.now() ),
        )
        return

    def _delete_console_away_lock_timestamp( self ) -> None:
        self._redis_client.delete( self.CONSOLE_AWAY_LOCK_TIMESTAMP_CACHE_KEY )
        return
    
    @property
    def is_disabled(self) -> bool:
        """
        Disabled by the user's explicit choice: the DISABLED state with no
        pending transition. Snooze and the Away delay also pass through
        DISABLED, but they end on their own.
        """
        with self._security_status_lock:
            return bool( ( self._security_state == SecurityState.DISABLED )
                         and ( self._delayed_security_action is None ))

    @property
    def _is_snoozed(self) -> bool:
        return bool( self._delayed_security_action == SecurityStateAction.SNOOZE )

    def _resume_security_state(self) -> SecurityState:
        """
        Where RESUME goes. Ending a snooze early lands where the snooze would
        have: its pending state, which the scheduler keeps current if a
        schedule start time passes during the snooze. Every other override
        returns to whatever the schedule calls for now.
        """
        if self._is_snoozed:
            return self._delayed_security_state
        scheduled_security_state = self._scheduled_security_state()
        if scheduled_security_state:
            return scheduled_security_state
        return self.RESUME_FALLBACK_SECURITY_STATE

    def _snooze_return_security_state(self) -> SecurityState:
        """
        Where a snooze returns. Snoozing an active state pauses it. Snoozing
        while security is already off (Disabled, a snooze, the Away delay)
        is a delayed RESUME, so it never returns to the temporary DISABLED;
        snoozing again during a snooze keeps its pending state and restarts
        the delay.
        """
        if self._security_state == SecurityState.DISABLED:
            return self._resume_security_state()
        return self._security_state

    def _scheduled_security_state(self) -> Optional[ SecurityState ]:
        """ The state the time-of-day schedule calls for now, if any start times are configured. """
        security_schedule = SecuritySchedule.from_settings(
            settings_manager = self.settings_manager(),
            tz_name = ConsoleSettingsHelper().get_tz_name(),
        )
        return security_schedule.active_state_at( datetimeproxy.now() )

    @property
    def auto_change_allowed(self) -> bool:
        """
        Whether automation may change the security state.  During a delayed
        transition (SET_AWAY or SNOOZE) the current state is a temporary
        DISABLED, so the pending state decides.
        """
        if self._delayed_security_state:
            return self._delayed_security_state.auto_change_allowed
        return self._security_state.auto_change_allowed

    def update_security_state_auto( self, new_security_state  : SecurityState ):
        """
        Special updating when coming from automation since extra handling is
        needed if state is in a delayed transition (via SET_AWAY or
        SNOOZE).
        """
        with self._security_status_lock:
            # This also keeps automation from risking a change of a
            # delayed SET_AWAY to a lesser security state.
            if not self.auto_change_allowed:
                logger.info( f'Security state auto update not allowed: state={self._security_state},'
                             f' delayed={self._delayed_security_state}' )
                return

            if not self._delayed_security_state:
                self.update_security_state_immediate(
                    new_security_state = new_security_state,
                    lock_acquired = True,
                )
                return

            # A SNOOZE is in progress. When it comes out of snooze, it
            # should honor the state the automation believes it should now
            # be in.  e.g., If SNOOZE in NIGHT state just before the
            # configured DAY start time of day, then after SNOOZE it should
            # be in DAY state.
            #
            self._delayed_security_state = new_security_state
            self._redis_client.set( self.SECURITY_STATE_CACHE_KEY, str( self._delayed_security_state ))
            return
        
    def update_security_state_immediate( self,
                                         new_security_state  : SecurityState,
                                         lock_acquired       : bool          = False ):
        if not lock_acquired:
            self._security_status_lock.acquire()
        try:
            self._cancel_security_state_transition()

            if new_security_state is None:
                logger.error( 'Missing security state for immediate update.' )
                return

            self._security_level = new_security_state.security_level
            previous_state = self._security_state
            self._security_state = new_security_state
            self._redis_client.set( self.SECURITY_STATE_CACHE_KEY, str( self._security_state ))

            if previous_state == SecurityState.AWAY and new_security_state != SecurityState.AWAY:
                self._delete_console_away_lock_timestamp()

        finally:
            if not lock_acquired:
                self._security_status_lock.release()
        return

    def _cancel_security_state_transition(self):
        self._delayed_security_action = None
        self._delayed_security_state = None
        if self._delayed_security_state_timer:
            self._delayed_security_state_timer.cancel()
            self._delayed_security_state_timer = None
        return

    def _initialize_security_state(self):
        
        # This makes sure any DISABLED or AWAY state is preserved.
        previous_security_state_str = self._redis_client.get( self.SECURITY_STATE_CACHE_KEY )
        if previous_security_state_str:
            previous_security_state = SecurityState.from_name_safe( previous_security_state_str )
            if not previous_security_state.auto_change_allowed:
                self.update_security_state_immediate( new_security_state = previous_security_state )
                if previous_security_state == SecurityState.AWAY:
                    self._set_console_away_lock_timestamp()
                return
        
        # Else, revert to look at time of day to initialize the state.
        initial_security_state = self._scheduled_security_state()
        if not initial_security_state:
            return
        self.update_security_state_immediate( new_security_state = initial_security_state )
        return
        
