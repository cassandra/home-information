from django.test import TestCase

from hi.apps.config.models import SubsystemAttribute
from hi.apps.config.settings_manager import SettingsManager
from hi.apps.console.console_helper import ConsoleSettingsHelper
from hi.apps.console.settings import ConsoleSetting
from hi.testing.base_test_case import BaseTestCase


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


class TestConsoleSettingsHelperAutoView( BaseTestCase ):

    def setUp( self ):
        super().setUp()
        for singleton_class in ( SettingsManager, ConsoleSettingsHelper ):
            singleton_class._instance = None
            self.addCleanup( setattr, singleton_class, '_instance', None )
        self.helper = ConsoleSettingsHelper()
        self.manager = self.helper.settings_manager()
        return

    def test_get_auto_view_enabled_returns_boolean( self ):
        for stored_value, expected in ( ( 'true', True ), ( 'false', False ) ):
            with self.subTest( stored_value = stored_value ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, stored_value )
                self.assertIs( self.helper.get_auto_view_enabled(), expected )
                self.assertEqual(
                    SubsystemAttribute.objects.get( setting_key = ConsoleSetting.AUTO_VIEW_ENABLED.key ).value,
                    stored_value,
                )
        return

    def test_get_auto_view_duration_returns_integer( self ):
        for duration in ( 30, 60, 120 ):
            with self.subTest( duration = duration ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, str( duration ) )
                result = self.helper.get_auto_view_duration()
                self.assertIsInstance( result, int )
                self.assertEqual( result, duration )
        return

    def test_auto_view_settings_persist_after_manager_recreation( self ):
        self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, 'false' )
        self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, '120' )

        SettingsManager._instance = None
        ConsoleSettingsHelper._instance = None
        helper = ConsoleSettingsHelper()
        self.assertIs( helper.get_auto_view_enabled(), False )
        self.assertEqual( helper.get_auto_view_duration(), 120 )

        manager = helper.settings_manager()
        manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, 'true' )
        manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, '60' )
        self.assertIs( helper.get_auto_view_enabled(), True )
        self.assertEqual( helper.get_auto_view_duration(), 60 )
        return

    def test_invalid_enabled_values_fall_back_to_initial_value( self ):
        expected = ConsoleSetting.AUTO_VIEW_ENABLED.definition.initial_value == 'true'
        for stored_value in ( None, '', 'not-a-boolean', '1' ):
            with self.subTest( stored_value = stored_value ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, stored_value )
                self.assertIs( self.helper.get_auto_view_enabled(), expected )
        return

    def test_invalid_duration_values_fall_back_to_initial_value( self ):
        expected = int( ConsoleSetting.AUTO_VIEW_DURATION.definition.initial_value )
        for stored_value in ( None, '', 'not-an-integer', '1.5', 'true' ):
            with self.subTest( stored_value = stored_value ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, stored_value )
                self.assertEqual( self.helper.get_auto_view_duration(), expected )
        return

    def test_missing_auto_view_settings_fall_back_to_initial_values( self ):
        settings = ( ConsoleSetting.AUTO_VIEW_ENABLED, ConsoleSetting.AUTO_VIEW_DURATION )
        SubsystemAttribute.objects.filter( setting_key__in = [ setting.key for setting in settings ] ).delete()
        self.manager.reload()
        for setting in settings:
            self.assertIsNone( self.manager.get_setting_value( setting ) )

        self.assertIs(
            self.helper.get_auto_view_enabled(),
            ConsoleSetting.AUTO_VIEW_ENABLED.definition.initial_value == 'true',
        )
        self.assertEqual(
            self.helper.get_auto_view_duration(),
            int( ConsoleSetting.AUTO_VIEW_DURATION.definition.initial_value ),
        )
        return

    def test_clean_install_uses_initial_values( self ):
        self.assertIs(
            self.helper.get_auto_view_enabled(),
            ConsoleSetting.AUTO_VIEW_ENABLED.definition.initial_value == 'true',
        )
        self.assertEqual(
            self.helper.get_auto_view_duration(),
            int( ConsoleSetting.AUTO_VIEW_DURATION.definition.initial_value ),
        )
        return

    def test_database_changes_are_visible_after_reload( self ):
        self.assertIs( self.helper.get_auto_view_enabled(), True )
        self.assertEqual( self.helper.get_auto_view_duration(), 30 )
        SubsystemAttribute.objects.filter( setting_key = ConsoleSetting.AUTO_VIEW_ENABLED.key ).update( value = 'false' )
        SubsystemAttribute.objects.filter( setting_key = ConsoleSetting.AUTO_VIEW_DURATION.key ).update( value = '120' )
        self.manager.reload()
        self.assertIs( self.helper.get_auto_view_enabled(), False )
        self.assertEqual( self.helper.get_auto_view_duration(), 120 )
        return
