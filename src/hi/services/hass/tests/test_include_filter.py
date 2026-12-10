import logging
from unittest.mock import Mock

from django.test import SimpleTestCase

from hi.services.hass.hass_device_grouper import HassStateFilter

logging.disable( logging.CRITICAL )


class TestParseIncludeFilter( SimpleTestCase ):

    def test_parse_domain_only_rules( self ):
        allowlist = 'light\nswitch\nsensor'
        domains, domain_classes = HassStateFilter.parse_include_filter( allowlist )

        self.assertEqual( domains, { 'light', 'switch', 'sensor' } )
        self.assertEqual( domain_classes, set() )
        return

    def test_parse_domain_class_rules( self ):
        allowlist = 'sensor:temperature\nbinary_sensor:motion'
        domains, domain_classes = HassStateFilter.parse_include_filter( allowlist )

        self.assertEqual( domains, set() )
        self.assertEqual( domain_classes, {
            ( 'sensor', 'temperature' ),
            ( 'binary_sensor', 'motion' ),
        } )
        return

    def test_parse_mixed_rules( self ):
        allowlist = 'light\nsensor:temperature\nswitch\nbinary_sensor:door'
        domains, domain_classes = HassStateFilter.parse_include_filter( allowlist )

        self.assertEqual( domains, { 'light', 'switch' } )
        self.assertEqual( domain_classes, {
            ( 'sensor', 'temperature' ),
            ( 'binary_sensor', 'door' ),
        } )
        return

    def test_parse_ignores_blank_lines( self ):
        allowlist = 'light\n\n\nswitch\n  \n'
        domains, domain_classes = HassStateFilter.parse_include_filter( allowlist )

        self.assertEqual( domains, { 'light', 'switch' } )
        return

    def test_parse_strips_whitespace( self ):
        allowlist = '  light  \n  sensor:temperature  '
        domains, domain_classes = HassStateFilter.parse_include_filter( allowlist )

        self.assertEqual( domains, { 'light' } )
        self.assertEqual( domain_classes, { ( 'sensor', 'temperature' ) } )
        return


class TestHassStateFilterIsAllowed( SimpleTestCase ):

    def _mock_state( self, domain, device_class = None ):
        state = Mock()
        state.domain = domain
        state.device_class = device_class
        return state

    def test_domain_match_allows_state( self ):
        state_filter = HassStateFilter( include_filter = 'light\nswitch' )
        self.assertTrue( state_filter.is_allowed( self._mock_state( 'light' )))
        return

    def test_domain_not_in_allowlist_rejects_state( self ):
        state_filter = HassStateFilter( include_filter = 'light\nswitch' )
        self.assertFalse( state_filter.is_allowed( self._mock_state( 'automation' )))
        return

    def test_domain_class_match_allows_state( self ):
        state_filter = HassStateFilter( include_filter = 'sensor:temperature' )
        self.assertTrue( state_filter.is_allowed( self._mock_state( 'sensor', device_class = 'temperature' )))
        return

    def test_domain_class_mismatch_rejects_state( self ):
        state_filter = HassStateFilter( include_filter = 'sensor:temperature' )
        self.assertFalse( state_filter.is_allowed( self._mock_state( 'sensor', device_class = 'diagnostic' )))
        return

    def test_full_domain_allows_any_class( self ):
        state_filter = HassStateFilter( include_filter = 'sensor' )
        self.assertTrue( state_filter.is_allowed( self._mock_state( 'sensor', device_class = 'anything' )))
        return

    def test_no_device_class_with_domain_class_rule_rejects( self ):
        state_filter = HassStateFilter( include_filter = 'sensor:temperature' )
        self.assertFalse( state_filter.is_allowed( self._mock_state( 'sensor', device_class = None )))
        return

    def test_allowlist_overrides_ignored_domains( self ):
        state_filter = HassStateFilter( include_filter = 'automation' )
        self.assertTrue( state_filter.is_allowed( self._mock_state( 'automation' )))
        return

    def test_without_include_filter_only_ignored_domains_are_rejected( self ):
        state_filter = HassStateFilter( include_filter = None )
        self.assertTrue( state_filter.is_allowed( self._mock_state( 'light' )))
        self.assertFalse( state_filter.is_allowed( self._mock_state( 'automation' )))
        return

    def test_wrapper_entities_are_rejected_even_when_allowed( self ):
        state = self._mock_state( 'light' )
        state.entity_id = 'light.switchlinc_relay_18_36_41'
        for include_filter in ( None, 'light' ):
            with self.subTest( include_filter = include_filter ):
                state_filter = HassStateFilter(
                    include_filter = include_filter,
                    wrapper_entity_ids = frozenset({ 'light.switchlinc_relay_18_36_41' }),
                )
                self.assertFalse( state_filter.is_allowed( state ))
        return
