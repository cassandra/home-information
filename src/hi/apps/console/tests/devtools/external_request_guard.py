import ipaddress
import logging
import socket
from threading import Lock
from typing import Iterable
from urllib.parse import urlparse

import requests

from django.conf import settings

logger = logging.getLogger(__name__)


class ExternalRequestBlocked( requests.exceptions.ConnectionError ):
    """
    A ConnectionError so callers' existing network-error handling (and API
    health tracking) treats it like any other unreachable service.
    """
    pass


class ExternalRequestGuard:
    """
    While the virtual clock is active, refuses outbound HTTP requests to
    public internet hosts. A moved clock can make time-gated code (e.g.,
    weather polling and its rate limits) call third-party APIs in bursts.
    Local and LAN services (Home Assistant, ZoneMinder, Frigate, simulators)
    stay reachable, as do hosts listed in the DEBUG-only setting
    VIRTUAL_CLOCK_ALLOWED_EXTERNAL_HOSTS (for calls that are neither
    time-driven nor rate-limited).

    All outbound HTTP in this codebase goes through `requests`, which sends
    every request through Session.send, so that is the one place guarded.
    """

    ALLOWED_HOSTS_SETTING = 'VIRTUAL_CLOCK_ALLOWED_EXTERNAL_HOSTS'

    _original_send = None
    _lock = Lock()

    @classmethod
    def install( cls ):
        with cls._lock:
            if cls._original_send is not None:
                return
            original_send = requests.Session.send

            def guarded_send( session, request, **kwargs ):
                if not cls.is_allowed_url( request.url ):
                    message = f'Blocked while the virtual clock is active: {request.method} {request.url}'
                    logger.warning( message )
                    raise ExternalRequestBlocked( message, request = request )
                return original_send( session, request, **kwargs )

            cls._original_send = original_send
            requests.Session.send = guarded_send
        return

    @classmethod
    def uninstall( cls ):
        with cls._lock:
            if cls._original_send is None:
                return
            requests.Session.send = cls._original_send
            cls._original_send = None
        return

    @classmethod
    def is_installed( cls ) -> bool:
        return bool( cls._original_send is not None )

    @classmethod
    def is_allowed_url( cls, url : str ) -> bool:
        hostname = ( urlparse( url ).hostname or '' ).lower()
        if not hostname:
            return False
        allowed_hosts = { host.lower() for host in getattr( settings, cls.ALLOWED_HOSTS_SETTING, [] ) }
        if hostname in allowed_hosts:
            return True
        return cls._are_all_local( cls._resolve_addresses( hostname ))

    @classmethod
    def _resolve_addresses( cls, hostname : str ) -> Iterable[ str ]:
        try:
            return { info[4][0] for info in socket.getaddrinfo( hostname, None ) }
        except OSError:
            # Unresolvable: the request would fail anyway; block to be safe.
            return []

    @classmethod
    def _are_all_local( cls, addresses : Iterable[ str ] ) -> bool:
        address_list = list( addresses )
        if not address_list:
            return False
        for address in address_list:
            ip_address = ipaddress.ip_address( address.split( '%' )[0] )
            if not ( ip_address.is_private or ip_address.is_loopback or ip_address.is_link_local ):
                return False
            continue
        return True
