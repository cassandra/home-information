from datetime import datetime, timedelta
import logging
import threading
from typing import Dict, List, Optional

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.common.singleton import Singleton
from hi.apps.alert.alert import Alert

from .auto_view_stream_selector import AutoViewStream, AutoViewStreamSelector
from .console_helper import ConsoleSettingsHelper
from .constants import ConsoleConstants
from .transient_models import TransientViewSuggestion
from .view_url_utils import ViewUrlUtils

logger = logging.getLogger(__name__)


class TransientViewManager(Singleton):
    """
    Decides what idle consoles should temporarily show (auto-view). A single
    suggestion covers all current alerts; status polls hand it to each
    console once (see ``get_suggestion_created_between``).
    """
    
    def __init_singleton__(self):
        self._current_suggestion: Optional[TransientViewSuggestion] = None
        self._latest_alarm_datetimes: Dict[ int, datetime ] = dict()  # By entity id
        self._lock = threading.Lock()  # Consoles poll on separate threads.
        return

    def update_from_alerts( self, alert_list : List[ Alert ] ):
        """
        Replace the suggestion if the unacknowledged alerts now call for a
        different one. A new alarm on a selected stream shows the selected
        streams for the full duration. Otherwise a change of streams only
        updates a view that is still live, and keeps its revert time.
        """
        with self._lock:
            ranked_streams = AutoViewStreamSelector.get_ranked_streams( alert_list )
            selected_streams = ranked_streams[ : ConsoleConstants.AUTO_VIEW_MAX_ENTITIES ]
            has_new_alarm = any( self._is_new_alarm( stream ) for stream in selected_streams )

            # Includes unselected streams, so that one selected later is not
            # mistaken for having a new alarm.
            self._latest_alarm_datetimes = {
                stream.entity_id: stream.alarm_rank.latest_datetime for stream in ranked_streams
            }
            self._current_suggestion = self._get_next_suggestion(
                selected_streams = selected_streams,
                has_new_alarm = has_new_alarm,
            )
        return

    def get_suggestion_created_between( self,
                                        after  : Optional[ datetime ],
                                        up_to  : datetime ) -> Optional[ TransientViewSuggestion ]:
        """
        The current suggestion, for a console whose previous status poll
        was answered at ``after`` and whose current one is answered at
        ``up_to``. Created in that span and not yet expired, so every
        console receives each suggestion exactly once. A console with no
        previous poll (just loaded, so in use) receives none.
        """
        if after is None:
            return None
        suggestion = self._current_suggestion
        if suggestion is None:
            return None
        if not ( after < suggestion.timestamp <= up_to ):
            return None
        if suggestion.is_expired( at_datetime = up_to ):
            return None
        return suggestion

    def _is_new_alarm( self, stream : AutoViewStream ) -> bool:
        previous_datetime = self._latest_alarm_datetimes.get( stream.entity_id )
        return bool( ( previous_datetime is None )
                     or ( stream.alarm_rank.latest_datetime > previous_datetime ) )

    def _get_next_suggestion(
            self,
            selected_streams  : List[ AutoViewStream ],
            has_new_alarm     : bool ) -> Optional[ TransientViewSuggestion ]:

        console_helper = ConsoleSettingsHelper()
        if not selected_streams or not console_helper.get_auto_view_enabled():
            return None

        # Sorted so that the same streams always give the same URL, which is
        # how a console recognizes the view it is already showing.
        url = ViewUrlUtils.get_live_view_url(
            entity_ids = sorted( stream.entity_id for stream in selected_streams ),
        )
        now_datetime = datetimeproxy.now()
        current = self._current_suggestion

        if has_new_alarm:
            duration = timedelta( seconds = console_helper.get_auto_view_duration() )
            revert_datetime = now_datetime + duration
        elif current and ( url != current.url ) and not current.is_expired( now_datetime ):
            revert_datetime = current.revert_datetime
        else:
            return current

        logger.debug( f'New transient view suggestion: {url} until {revert_datetime}' )
        return TransientViewSuggestion(
            url = url,
            timestamp = now_datetime,
            revert_datetime = revert_datetime,
        )
