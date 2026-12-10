from hi.apps.common.utils import str_to_bool
from hi.apps.config.forms import SubsystemAttributeForm
from hi.apps.config.models import SubsystemAttribute
from hi.apps.config.settings_manager import SettingsManager
from hi.apps.console.console_helper import ConsoleSettingsHelper
from hi.apps.console.settings import ConsoleSetting
from hi.testing.base_test_case import BaseTestCase


class TestConsoleSettingsHelper( BaseTestCase ):

    DEFAULT_AUTO_VIEW_ENABLED = str_to_bool( ConsoleSetting.AUTO_VIEW_ENABLED.definition.initial_value )
    DEFAULT_AUTO_VIEW_DURATION = int( ConsoleSetting.AUTO_VIEW_DURATION.definition.initial_value )
    DEFAULT_POLLING_INTERVAL_MS = int( ConsoleSetting.STATUS_POLLING_INTERVAL.definition.initial_value ) * 1000

    def setUp( self ):
        super().setUp()
        # Fresh singletons: the helper caches its settings manager.
        for singleton_class in ( SettingsManager, ConsoleSettingsHelper ):
            singleton_class._instance = None
            self.addCleanup( setattr, singleton_class, '_instance', None )
            continue
        self.helper = ConsoleSettingsHelper()
        self.manager = self.helper.settings_manager()
        return

    def test_get_auto_view_enabled_returns_boolean( self ):
        # Capitalized forms are what the settings form stores.
        for stored_value, expected in ( ( 'true', True ), ( 'false', False ),
                                        ( 'True', True ), ( 'False', False ) ):
            with self.subTest( stored_value = stored_value ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, stored_value )
                self.assertIs( self.helper.get_auto_view_enabled(), expected )
            continue
        return

    def test_blank_enabled_values_fall_back_to_initial_value( self ):
        for stored_value in ( None, '', '   ' ):
            with self.subTest( stored_value = stored_value ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, stored_value )
                self.assertIs( self.helper.get_auto_view_enabled(), self.DEFAULT_AUTO_VIEW_ENABLED )
            continue
        return

    def test_enabled_value_saved_through_settings_form_round_trips( self ):
        attribute = SubsystemAttribute.objects.get( setting_key = ConsoleSetting.AUTO_VIEW_ENABLED.key )
        for posted_value, expected in ( ( 'false', False ), ( 'true', True ) ):
            with self.subTest( posted_value = posted_value ):
                form = SubsystemAttributeForm(
                    instance = attribute,
                    data = {
                        'name': attribute.name,
                        'value': posted_value,
                        'order_id': attribute.order_id,
                    },
                )
                self.assertTrue( form.is_valid(), form.errors )
                form.save()
                self.manager.reload()
                self.assertIs( self.helper.get_auto_view_enabled(), expected )
            continue
        return

    def test_get_auto_view_duration_returns_integer( self ):
        for duration in ( 30, 60, 120 ):
            with self.subTest( duration = duration ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, str( duration ) )
                result = self.helper.get_auto_view_duration()
                self.assertIsInstance( result, int )
                self.assertEqual( result, duration )
            continue
        return

    def test_invalid_duration_values_fall_back_to_initial_value( self ):
        for stored_value in ( None, '', 'not-an-integer', '1.5', 'true' ):
            with self.subTest( stored_value = stored_value ):
                self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, stored_value )
                self.assertEqual( self.helper.get_auto_view_duration(), self.DEFAULT_AUTO_VIEW_DURATION )
            continue
        return

    def test_auto_view_settings_persist_after_manager_recreation( self ):
        self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, 'False' )
        self.manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, '120' )

        SettingsManager._instance = None
        ConsoleSettingsHelper._instance = None
        helper = ConsoleSettingsHelper()
        self.assertIs( helper.get_auto_view_enabled(), False )
        self.assertEqual( helper.get_auto_view_duration(), 120 )

        manager = helper.settings_manager()
        manager.set_setting_value( ConsoleSetting.AUTO_VIEW_ENABLED, 'True' )
        manager.set_setting_value( ConsoleSetting.AUTO_VIEW_DURATION, '60' )
        self.assertIs( helper.get_auto_view_enabled(), True )
        self.assertEqual( helper.get_auto_view_duration(), 60 )
        return

    def test_missing_auto_view_settings_fall_back_to_initial_values( self ):
        settings = ( ConsoleSetting.AUTO_VIEW_ENABLED, ConsoleSetting.AUTO_VIEW_DURATION )
        SubsystemAttribute.objects.filter( setting_key__in = [ setting.key for setting in settings ] ).delete()
        self.manager.reload()
        for setting in settings:
            self.assertIsNone( self.manager.get_setting_value( setting ) )
            continue

        self.assertIs( self.helper.get_auto_view_enabled(), self.DEFAULT_AUTO_VIEW_ENABLED )
        self.assertEqual( self.helper.get_auto_view_duration(), self.DEFAULT_AUTO_VIEW_DURATION )
        return

    def test_clean_install_uses_initial_values( self ):
        self.assertIs( self.helper.get_auto_view_enabled(), self.DEFAULT_AUTO_VIEW_ENABLED )
        self.assertEqual( self.helper.get_auto_view_duration(), self.DEFAULT_AUTO_VIEW_DURATION )
        return

    def test_stored_polling_seconds_become_milliseconds( self ):
        self.manager.set_setting_value( ConsoleSetting.STATUS_POLLING_INTERVAL, '5' )
        self.assertEqual( self.helper.get_status_polling_interval_ms(), 5000 )
        return

    def test_unusable_polling_value_falls_back_to_setting_default( self ):
        for stored_value in ( '', 'abc' ):
            with self.subTest( stored_value = stored_value ):
                self.manager.set_setting_value( ConsoleSetting.STATUS_POLLING_INTERVAL, stored_value )
                self.assertEqual( self.helper.get_status_polling_interval_ms(), self.DEFAULT_POLLING_INTERVAL_MS )
            continue
        return
