from datetime import datetime
import logging
from typing import Dict

from django.http import HttpRequest

from hi.apps.common.singleton import Singleton
from hi.apps.console.transient_view_manager import TransientViewManager
from hi.apps.security.security_mixins import SecurityMixin
from hi.apps.notify.notify_mixins import NotificationMixin
from hi.constants import DIVID

from .alert import Alert
from .alert_helpers import AlertHelpers
from .alert_queue import AlertQueue
from .alarm import Alarm, AlarmSignature
from .alert_status import AlertStatusData
from .transient_models import AlertMaintenanceResult

logger = logging.getLogger(__name__)


class AlertManager( Singleton, NotificationMixin, SecurityMixin ):

    def __init_singleton__(self):
        self._alert_queue = AlertQueue()
        self._was_initialized = False
        return

    def ensure_initialized(self):
        if self._was_initialized:
            return
        # Any future heavyweight initializations go here (e.g., any DB operations).
        self._was_initialized = True
        return

    @property
    def unacknowledged_alert_list(self):
        return self._alert_queue.unacknowledged_alert_list

    def get_alert( self, alert_id : str ) -> Alert:
        return self._alert_queue.get_alert( alert_id = alert_id )

    def get_alert_status_data( self, last_alert_status_datetime : datetime ) -> AlertStatusData:
        
        # Things to check on alert status:
        #
        #   1) Has a new alert been added?  If so, tell the client so it
        #      can signal the user (audible).
        #
        #   2) What is the most critical alert in the list?  This is sent
        #      to the client so it can periodically re-notify that there are
        #      unacknowledged events.
        #
        # The alert banner itself is delivered separately, through
        # get_status_id_replace_map().
        
        new_alert = self._alert_queue.get_most_important_unacknowledged_alert(
            since_datetime = last_alert_status_datetime,
        )
        if new_alert:
            max_alert = new_alert
        else:
            max_alert = self._alert_queue.get_most_important_unacknowledged_alert()
        
        if new_alert:
            logger.debug(f'New Alert = {new_alert}')
            
        # Delegate auto-view decisions to TransientViewManager
        # If there's a new alert, consider it for auto-view switching
        if new_alert:
            TransientViewManager().consider_alert_for_auto_view(new_alert)
        
        return AlertStatusData(
            max_audio_signal = max_alert.audio_signal if max_alert else None,
            new_audio_signal = new_alert.audio_signal if new_alert else None,
        )

    def get_status_id_replace_map( self, request : HttpRequest ) -> Dict[ str, str ]:
        # Ages are rendered client-side, so this HTML changes only when the
        # alert list does and the client's hash check skips the rest.
        alert_list_html_str = AlertHelpers.alert_list_to_html_str(
            request = request,
            alert_list = self.unacknowledged_alert_list,
        )
        return {
            DIVID['ALERT_BANNER_CONTENT']: alert_list_html_str,
        }

    def acknowledge_alert( self, alert_id : str ):
        self._alert_queue.acknowledge_alert( alert_id = alert_id )
        return

    def clear_alarms( self, signature : AlarmSignature ) -> int:
        """Drop any alert in the queue whose signature matches, so the
        next bad-state alarm with the same signature creates a fresh
        alert rather than being absorbed by a stale dedup anchor.
        Returns the number of alerts removed; zero is a normal
        outcome -- producers may call speculatively on every
        recovery transition."""
        return self._alert_queue.clear_signature( signature = signature )
    
    async def upsert_alarm_async( self, alarm : Alarm ):
        notification_manager = await self.notification_manager_async()
        if not notification_manager:
            return
        security_manager = await self.security_manager_async()
        if not security_manager:
            return
        self._upsert_alarm_impl(
            alarm = alarm,
            notification_manager = notification_manager,
            security_state = security_manager.security_state,
        )
        return

    def upsert_alarm( self, alarm : Alarm ):
        """
        Synchronous peer of upsert_alarm_async. Both AlertQueue.add_alarm
        and NotificationManager.add_notification_item are sync
        thread-safe; the async wrapper exists only for compatibility
        with async callers. Use this from sync code (e.g.,
        HealthStatusProvider transition dispatch).
        """
        notification_manager = self.notification_manager()
        if not notification_manager:
            return
        self._upsert_alarm_impl(
            alarm = alarm,
            notification_manager = notification_manager,
            security_state = self.security_manager().security_state,
        )
        return

    def _upsert_alarm_impl( self, alarm : Alarm, notification_manager, security_state ):
        logging.debug( f'Adding Alarm: {alarm}' )
        try:
            alert = self._alert_queue.add_alarm( alarm = alarm )
            if security_state.uses_notifications and alert.has_single_alarm:
                notification_manager.add_notification_item(
                    notification_item = alert.to_notification_item(),
                )
        except ValueError as ve:
            logging.info( str(ve) )
        except Exception:
            logger.exception( 'Problem adding alarm to alert queue.' )
        return
    
    async def do_periodic_maintenance(self) -> AlertMaintenanceResult:
        """Perform alert queue cleanup and return execution results."""
        result = AlertMaintenanceResult()

        try:
            # Capture state before cleanup
            result.alerts_before_cleanup = len(self._alert_queue)

            # Perform cleanup and get detailed results
            cleanup_result = self._alert_queue.remove_expired_alerts()
            result.expired_alerts_removed = cleanup_result.expired_removed
            result.acknowledged_alerts_removed = cleanup_result.acknowledged_removed

            # Capture state after cleanup
            result.alerts_after_cleanup = len(self._alert_queue)

        except Exception as e:
            logger.exception( 'Problem doing periodic alert maintenance.' )
            result.error_message = str(e)[:100]  # Truncate long error messages

        return result

