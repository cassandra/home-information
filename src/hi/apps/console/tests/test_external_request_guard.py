import datetime
import socket
from unittest.mock import patch

import requests

from django.test import SimpleTestCase, override_settings

from hi.apps.console.tests.devtools.external_request_guard import (
    ExternalRequestBlocked,
    ExternalRequestGuard,
)
from hi.apps.console.tests.devtools.virtual_clock import VirtualClock


def _getaddrinfo_result( *addresses ):
    return [ ( socket.AF_INET, socket.SOCK_STREAM, 0, '', ( address, 0 )) for address in addresses ]


class TestExternalRequestGuardAllowedUrl( SimpleTestCase ):

    def test_local_and_lan_addresses_allowed_public_blocked(self):
        cases = [
            ( 'http://localhost:8123/api', True ),
            ( 'http://127.0.0.1/', True ),
            ( 'http://192.168.1.20:5000/api/events', True ),
            ( 'http://10.0.0.5/zm/api', True ),
            ( 'https://8.8.8.8/', False ),
            ( 'not a url', False ),
        ]
        for url, expected in cases:
            with self.subTest( url ):
                self.assertEqual( ExternalRequestGuard.is_allowed_url( url ), expected )
            continue

    def test_hostnames_judged_by_all_resolved_addresses(self):
        cases = [
            ( 'lan only', _getaddrinfo_result( '192.168.1.20' ), True ),
            ( 'public', _getaddrinfo_result( '93.184.216.34' ), False ),
            ( 'mixed', _getaddrinfo_result( '192.168.1.20', '93.184.216.34' ), False ),
        ]
        for name, addrinfo, expected in cases:
            with self.subTest( name ):
                with patch( 'socket.getaddrinfo', return_value = addrinfo ):
                    self.assertEqual(
                        ExternalRequestGuard.is_allowed_url( 'https://some.host/api' ), expected )
            continue

    def test_unresolvable_host_blocked(self):
        with patch( 'socket.getaddrinfo', side_effect = socket.gaierror() ):
            self.assertFalse( ExternalRequestGuard.is_allowed_url( 'https://no.such.host/' ))

    @override_settings( VIRTUAL_CLOCK_ALLOWED_EXTERNAL_HOSTS = [ 'API.Example.com' ] )
    def test_allowed_hosts_setting_opts_out(self):
        with patch( 'socket.getaddrinfo', return_value = _getaddrinfo_result( '93.184.216.34' )):
            self.assertTrue( ExternalRequestGuard.is_allowed_url( 'https://api.example.com/v1' ))
            self.assertFalse( ExternalRequestGuard.is_allowed_url( 'https://other.example.com/v1' ))


@override_settings( DEBUG = True )
class TestExternalRequestGuardWithVirtualClock( SimpleTestCase ):

    def setUp( self ):
        super().setUp()
        self.addCleanup( VirtualClock().reset )
        return

    def test_virtual_clock_installs_and_reset_removes_the_guard(self):
        original_send = requests.Session.send
        VirtualClock().step( datetime.timedelta( hours = 1 ))
        self.assertTrue( ExternalRequestGuard.is_installed() )

        # Blocked before anything goes out on the network.
        with self.assertRaises( ExternalRequestBlocked ):
            requests.get( 'https://8.8.8.8/', timeout = 1 )

        VirtualClock().reset()
        self.assertFalse( ExternalRequestGuard.is_installed() )
        self.assertIs( requests.Session.send, original_send )
