from django.test import TestCase

from hi.apps.config.settings_manager import SettingsManager
from hi.apps.console.console_helper import ConsoleSettingsHelper
from hi.apps.console.settings import ConsoleSetting


class TestStatusPollingInterval( TestCase ):

    def setUp(self):
        # Fresh singletons: the helper caches its settings manager.
        for singleton_class in ( SettingsManager, ConsoleSettingsHelper ):
            singleton_class._instance = None
            self.addCleanup( setattr, singleton_class, '_instance', None )
        return

    def test_stored_seconds_become_milliseconds(self):
        SettingsManager().set_setting_value( ConsoleSetting.STATUS_POLLING_INTERVAL, '5' )
        self.assertEqual( ConsoleSettingsHelper().get_status_polling_interval_ms(), 5000 )

    def test_unusable_value_falls_back_to_setting_default(self):
        default_ms = int( ConsoleSetting.STATUS_POLLING_INTERVAL.definition.initial_value ) * 1000
        for stored_value in [ '', 'abc' ]:
            with self.subTest( stored_value = stored_value ):
                SettingsManager().set_setting_value( ConsoleSetting.STATUS_POLLING_INTERVAL, stored_value )
                self.assertEqual( ConsoleSettingsHelper().get_status_polling_interval_ms(), default_ms )
            continue
