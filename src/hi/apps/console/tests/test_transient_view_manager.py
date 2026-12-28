from datetime import datetime, timedelta, timezone
from typing import List, Optional

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.alert.alert import Alert
from hi.apps.alert.enums import AlarmLevel
from hi.apps.config.settings_manager import SettingsManager
from hi.apps.console.console_helper import ConsoleSettingsHelper
from hi.apps.console.console_manager import ConsoleManager
from hi.apps.console.constants import ConsoleConstants
from hi.apps.console.settings import ConsoleSetting
from hi.apps.console.transient_models import TransientViewSuggestion
from hi.apps.console.transient_view_manager import TransientViewManager
from hi.apps.console.view_url_utils import ViewUrlUtils
from hi.apps.entity.models import Entity
from hi.apps.sense.models import Sensor
from hi.testing.base_test_case import BaseTestCase

from .synthetic_data import AutoViewSyntheticData


class TestTransientViewManager( BaseTestCase ):

    T0 = datetime( 2026, 12, 2, 12, 0, 0, tzinfo = timezone.utc )
    DURATION_SECS = 30

    def setUp( self ):
        super().setUp()
        # Fresh singletons: the helper caches its settings manager.
        for singleton_class in ( SettingsManager, ConsoleSettingsHelper, TransientViewManager ):
            singleton_class._instance = None
            self.addCleanup( setattr, singleton_class, '_instance', None )
            continue
        # The singleton's camera cache outlives a test.
        ConsoleManager()._invalidate_camera_control_cache()
        self.addCleanup( ConsoleManager()._invalidate_camera_control_cache )
        self.addCleanup( datetimeproxy.reset )
        self.settings_manager = ConsoleSettingsHelper().settings_manager()
        self.settings_manager.set_setting_value(
            ConsoleSetting.AUTO_VIEW_DURATION, str( self.DURATION_SECS ) )
        self.manager = TransientViewManager()
        self.sensors = [ AutoViewSyntheticData.create_motion_sensor( f'Camera {idx}' )
                         for idx in range( ConsoleConstants.AUTO_VIEW_MAX_ENTITIES + 1 ) ]
        self.porch, self.garage = self.sensors[ : 2 ]

    def _at( self, seconds : float ) -> datetime:
        return self.T0 + timedelta( seconds = seconds )

    def _alarm( self, sensor : Sensor, seconds : int, level : AlarmLevel = AlarmLevel.WARNING ):
        return AutoViewSyntheticData.create_alarm(
            sensors = [ sensor ],
            timestamp = self._at( seconds ),
            alarm_level = level,
        )

    def _alert( self, sensor : Sensor, seconds : int, **kwargs ) -> Alert:
        return Alert( self._alarm( sensor, seconds, **kwargs ) )

    def _update( self,
                 seconds  : float,
                 *alerts  : Alert ) -> Optional[ TransientViewSuggestion ]:
        """ The suggestion this creates, if any, as a console polling now sees it. """
        datetimeproxy.set( self._at( seconds ) )
        self.manager.update_from_alerts( lambda: list( alerts ) )
        return self.manager.get_suggestion_created_between(
            after = self._at( seconds ) - timedelta( seconds = 1 ),
            up_to = datetimeproxy.now(),
        )

    def _assert_shows( self,
                       suggestion      : Optional[ TransientViewSuggestion ],
                       sensors         : List[ Sensor ],
                       revert_seconds  : float ):
        self.assertIsNotNone( suggestion )
        entity_ids = sorted( sensor.entity_state.entity.id for sensor in sensors )
        self.assertEqual( suggestion.url, ViewUrlUtils.get_live_view_url( entity_ids ) )
        # The clock keeps running during a test.
        self.assertAlmostEqual( suggestion.revert_datetime, self._at( revert_seconds ),
                                delta = timedelta( seconds = 1 ))

    # What is shown, and until when

    def test_new_alarm_shows_stream_for_the_full_duration( self ):
        self._assert_shows( self._update( 2, self._alert( self.porch, 0 ) ),
                            sensors = [ self.porch ], revert_seconds = 32 )

    def test_duration_does_not_depend_on_the_alarm_timestamp( self ):
        """ A camera server's clock can be well behind. """
        self._assert_shows( self._update( 0, self._alert( self.porch, -300 ) ),
                            sensors = [ self.porch ], revert_seconds = 30 )

    def test_unchanged_alerts_suggest_nothing_more( self ):
        alert = self._alert( self.porch, 0 )
        self._update( 0, alert )
        self.assertIsNone( self._update( 10, alert ) )
        self.assertIsNone( self._update( 60, alert ) )

    def test_new_stream_merged_into_existing_alert_is_added( self ):
        alert = self._alert( self.porch, 0 )
        self._update( 0, alert )
        alert.upsert_alarm( self._alarm( self.garage, 10 ))
        self._assert_shows( self._update( 10, alert ),
                            sensors = [ self.porch, self.garage ], revert_seconds = 40 )

    def test_new_alarm_on_shown_streams_extends_with_the_same_url( self ):
        """ Also when it reorders the streams: consoles extend only a view
        whose URL matches. """
        porch_alert, garage_alert = self._alert( self.porch, 0 ), self._alert( self.garage, 1 )
        first = self._update( 1, porch_alert, garage_alert )
        porch_alert.upsert_alarm( self._alarm( self.porch, 20 ))
        extended = self._update( 20, porch_alert, garage_alert )
        self._assert_shows( extended, sensors = [ self.porch, self.garage ], revert_seconds = 50 )
        self.assertEqual( extended.url, first.url )

    def test_new_alarm_after_revert_shows_the_same_streams_again( self ):
        alert = self._alert( self.porch, 0 )
        self._update( 0, alert )
        alert.upsert_alarm( self._alarm( self.porch, 300 ))
        self._assert_shows( self._update( 300, alert ),
                            sensors = [ self.porch ], revert_seconds = 330 )

    def test_removed_stream_updates_live_view_and_keeps_revert_time( self ):
        porch_alert, garage_alert = self._alert( self.porch, 0 ), self._alert( self.garage, 0 )
        self._update( 0, porch_alert, garage_alert )
        self._assert_shows( self._update( 10, porch_alert ),
                            sensors = [ self.porch ], revert_seconds = 30 )

    def test_removed_stream_after_revert_suggests_nothing( self ):
        porch_alert, garage_alert = self._alert( self.porch, 0 ), self._alert( self.garage, 0 )
        self._update( 0, porch_alert, garage_alert )
        self.assertIsNone( self._update( 31, porch_alert ) )

    def test_losing_the_newest_alarm_is_not_a_new_alarm( self ):
        older_alert = self._alert( self.porch, 0 )
        newer_alert = self._alert( self.porch, 5, level = AlarmLevel.INFO )
        self._update( 5, older_alert, newer_alert )
        self.assertIsNone( self._update( 10, older_alert ) )

    def test_no_streams_left_suggests_nothing( self ):
        self._update( 0, self._alert( self.porch, 0 ) )
        self.assertIsNone( self._update( 5 ) )
        self.assertIsNone( self.manager.get_suggestion_created_between(
            after = self._at( -1 ), up_to = self._at( 5 ) ))

    # Limit on streams

    def test_shows_only_the_highest_ranked_streams( self ):
        alerts = [ self._alert( sensor, idx ) for idx, sensor in enumerate( self.sensors ) ]
        self._assert_shows( self._update( 10, *alerts ),
                            sensors = self.sensors[ 1 : ], revert_seconds = 40 )

    def test_new_alarm_on_unselected_stream_suggests_nothing( self ):
        alerts = [ self._alert( sensor, 0 ) for sensor in self.sensors[ 1 : ] ]
        self._update( 0, *alerts )
        minor_alert = self._alert( self.porch, 10, level = AlarmLevel.INFO )
        self.assertIsNone( self._update( 10, minor_alert, *alerts ) )

    def test_stream_promoted_after_revert_is_not_a_new_alarm( self ):
        alerts = [ self._alert( sensor, idx ) for idx, sensor in enumerate( self.sensors ) ]
        self._update( 10, *alerts )
        self.assertIsNone( self._update( 60, *alerts[ : -1 ] ) )

    def test_camera_that_becomes_available_again_is_not_a_new_alarm( self ):
        alert = self._alert( self.porch, 0 )
        self._update( 0, alert )
        for seconds, is_disabled in ( ( 60, True ), ( 70, False ) ):
            Entity.objects.filter( id = self.porch.entity_state.entity_id ).update(
                is_disabled = is_disabled )
            ConsoleManager()._invalidate_camera_control_cache()
            self.assertIsNone( self._update( seconds, alert ) )
            continue

    # Setting

    def test_disabled_suggests_nothing_even_once_enabled_again( self ):
        alert = self._alert( self.porch, 0 )
        self.settings_manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, 'false' )
        self.assertIsNone( self._update( 0, alert ) )
        self.settings_manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, 'true' )
        self.assertIsNone( self._update( 5, alert ), 'alarm predates enabling' )

    # Delivery to consoles

    def _suggest_at( self, seconds : float ):
        self._update( seconds, self._alert( self.porch, 0 ) )

    def test_every_console_receives_a_suggestion_once( self ):
        """Each console's poll covers (its previous poll, now]: all
        consoles get the suggestion, none get it twice."""
        self._suggest_at( 1 )
        for console in [ 'kitchen', 'hallway' ]:
            with self.subTest( console = console ):
                self.assertIsNotNone( self.manager.get_suggestion_created_between(
                    after = self._at( 0 ), up_to = self._at( 2 ) ))
            continue
        self.assertIsNone( self.manager.get_suggestion_created_between(
            after = self._at( 2 ), up_to = self._at( 4 ) ))

    def test_suggestion_created_after_response_time_waits_for_next_poll( self ):
        """Created by another console's poll while this one was being
        answered: delivered by the next poll, not this one, so never twice."""
        self._suggest_at( 3 )
        self.assertIsNone( self.manager.get_suggestion_created_between(
            after = self._at( 0 ), up_to = self._at( 2 ) ))
        self.assertIsNotNone( self.manager.get_suggestion_created_between(
            after = self._at( 2 ), up_to = self._at( 4 ) ))

    def test_console_without_previous_poll_receives_nothing( self ):
        self._suggest_at( 1 )
        self.assertIsNone( self.manager.get_suggestion_created_between(
            after = None, up_to = self._at( 2 ) ))

    def test_expired_suggestion_is_not_delivered( self ):
        self._suggest_at( 1 )
        self.assertIsNone( self.manager.get_suggestion_created_between(
            after = self._at( 0 ), up_to = self._at( 40 ) ))
