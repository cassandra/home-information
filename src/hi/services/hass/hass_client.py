import json
import logging
from requests import get, post
from typing import Dict, List, Optional, Tuple

from .hass_converter import HassConverter
from .hass_models import HassDeviceInfo, HassEntityRegistry, HassState

logger = logging.getLogger(__name__)


class HassClient:

    # Docs: https://developers.home-assistant.io/docs/api/rest/

    API_BASE_URL = 'api_base_url'
    API_TOKEN = 'api_token'

    DEFAULT_TIMEOUT = 25.0

    TRACE = False  # For debugging

    # Renders ``{"devices": [[entity_id, device_id, device_name], ...],
    # "wrappers": [entity_id, ...]}``: the device of every entity that
    # belongs to one, and the entities HA's switch_as_x helper creates
    # to re-present a switch. ``/api/states`` exposes neither; the
    # template API is the REST-only way to read HA's registries.
    ENTITY_REGISTRY_TEMPLATE = (
        "{%- set ns = namespace(rows=[]) -%}"
        "{%- for s in states -%}"
        "{%- set d = device_id(s.entity_id) -%}"
        "{%- if d -%}"
        "{%- set ns.rows = ns.rows + [[s.entity_id, d,"
        " device_attr(d, 'name_by_user') or device_attr(d, 'name')]] -%}"
        "{%- endif -%}"
        "{%- endfor -%}"
        "{{ {'devices': ns.rows, 'wrappers': integration_entities('switch_as_x')} | tojson }}"
    )

    def __init__( self, api_options : Dict[ str, str ], timeout_secs : Optional[float] = None ):

        self._api_base_url = api_options.get( self.API_BASE_URL )
        assert self._api_base_url is not None
        if self._api_base_url[-1] == '/':
            self._api_base_url = self._api_base_url[0:-1]

        token = api_options.get( self.API_TOKEN )
        assert token is not None

        self._headers = {
            'Authorization': f'Bearer {token}',
            'content-type':'application/json',
        }

        # Per-instance timeout. Defaults to DEFAULT_TIMEOUT; the
        # connection-test path passes a tighter bound for save-time
        # interactive validation.
        self._timeout_secs = timeout_secs if timeout_secs is not None else self.DEFAULT_TIMEOUT
        return

    @property
    def api_base_url(self) -> str:
        return self._api_base_url

    def states(self) -> List[ HassState ]:

        url = f'{self._api_base_url}/api/states'
        response = get( url, headers = self._headers, timeout = self._timeout_secs )
        if response.status_code not in (200, 201):
            raise ValueError(
                f'HASS states fetch failed: {response.status_code} {response.text}'
            )
        content_type = response.headers.get('content-type', '')
        if 'json' not in content_type.lower():
            raise ValueError(
                f'HASS API URL may be incorrect. Expected JSON response but '
                f'received {content_type or "unknown content type"}. '
                f'Ensure the URL points at the HASS API root.'
            )
        try:
            data = json.loads(response.text)
        except json.JSONDecodeError as e:
            raise ValueError(
                f'HASS states response was not valid JSON: {e}'
            ) from e
        if self.TRACE:
            logger.debug( f'HAss Response = {response.text}' )
        return [ HassConverter.create_hass_state(x) for x in data ]

    def entity_registry(self) -> HassEntityRegistry:
        """
        Read each HA entity's device, and which entities are switch
        wrappers, from HA's registries. Raises on any failure: request
        errors as ``requests`` raises them, ``ValueError`` for an
        error status (e.g., HA too old for the template functions,
        token not allowed to render templates) or a malformed
        response. Callers decide how to fall back.

        The template API answers in ``text/plain`` (the rendered
        template), so the JSON content-type check used by the other
        calls does not apply; the body itself must parse as JSON.
        """
        url = f'{self._api_base_url}/api/template'
        response = post(
            url,
            json = { 'template': self.ENTITY_REGISTRY_TEMPLATE },
            headers = self._headers,
            timeout = self._timeout_secs,
        )
        if response.status_code != 200:
            raise ValueError(
                f'HASS template render failed: {response.status_code} {response.text}'
            )
        try:
            data = json.loads( response.text )
        except json.JSONDecodeError as e:
            raise ValueError( f'HASS entity registry response was not valid JSON: {e}' ) from e
        if not isinstance( data, dict ):
            raise ValueError( 'HASS entity registry response was not an object.' )
        row_list = data.get( 'devices' )
        wrapper_list = data.get( 'wrappers' )
        if not isinstance( row_list, list ) or not isinstance( wrapper_list, list ):
            raise ValueError( 'HASS entity registry response is missing its devices or wrappers list.' )
        if not all( isinstance( x, str ) and x for x in wrapper_list ):
            raise ValueError( f'HASS entity registry response has a malformed wrapper id: {wrapper_list}' )

        entity_id_to_device = dict()
        for row in row_list:
            entity_id, device_info = self._parse_entity_device_row( row )
            entity_id_to_device[ entity_id ] = device_info
            continue
        return HassEntityRegistry(
            is_available = True,
            entity_id_to_device = entity_id_to_device,
            wrapper_entity_ids = frozenset( wrapper_list ),
        )

    @staticmethod
    def _parse_entity_device_row( row ) -> Tuple[ str, HassDeviceInfo ]:
        """One ``[entity_id, device_id, device_name]`` row; the name
        may be null for a device HA has no name for."""
        if not isinstance( row, list ) or len( row ) != 3:
            raise ValueError( f'HASS entity registry device row is not a 3-item list: {row}' )
        entity_id, ha_device_id, name = row
        for value in ( entity_id, ha_device_id ):
            if not isinstance( value, str ) or not value:
                raise ValueError( f'HASS entity registry device row has a missing id: {row}' )
        if name is not None and not isinstance( name, str ):
            raise ValueError( f'HASS entity registry device row has a non-text name: {row}' )
        return entity_id, HassDeviceInfo( ha_device_id = ha_device_id, name = name or None )

    def ping(self) -> None:
        """
        Lightweight reachability probe. Hits the HASS root API endpoint
        which authenticates the bearer token and confirms the service is
        responding without fetching the full states payload.

        Also validates that the response body is JSON-shaped. A 200 with
        an HTML body means we are talking to something that is not the
        HASS API (misconfigured proxy, captive portal, wrong base URL),
        and we want validate_access to fail at save time rather than
        letting the runtime sync path JSONDecodeError later.
        """
        url = f'{self._api_base_url}/api/'
        response = get( url, headers = self._headers, timeout = self._timeout_secs )
        if response.status_code not in (200, 201):
            raise ValueError(
                f'HASS ping failed: {response.status_code} {response.text}'
            )
        content_type = response.headers.get('content-type', '')
        if 'json' not in content_type.lower():
            raise ValueError(
                f'HASS API URL may be incorrect. Expected JSON response but '
                f'received {content_type or "unknown content type"}. '
                f'Ensure the URL points at the HASS API root.'
            )
        return

    def set_state( self, entity_id: str, state: str, attributes: dict = None ) -> dict:

        url = f'{self._api_base_url}/api/states/{entity_id}'
        data = {
            'state': state,
        }
        if attributes:
            data["attributes"] = attributes
        response = post( url, json = data, headers = self._headers, timeout = self._timeout_secs )
        if response.status_code != 200:
            raise ValueError( f"Failed to set state: {response.status_code} {response.text}" )

        # Guard against the wrong-base-URL / misconfigured-proxy case
        # where the upstream returns 200 with non-JSON. Without this,
        # response.json() would raise an opaque JSONDecodeError.
        content_type = response.headers.get('content-type', '')
        if 'json' not in content_type.lower():
            raise ValueError(
                f'HASS API URL may be incorrect. Expected JSON response but '
                f'received {content_type or "unknown content type"}. '
                f'Ensure the URL points at the HASS API root.'
            )
        return response.json()

    def call_service( self, domain: str, service: str, hass_entity_id: str, service_data: dict = None ):
        """
        Call a Home Assistant service for a specific HA entity.

        Args:
            domain: The domain (e.g., 'light', 'switch')
            service: The service name (e.g., 'turn_on', 'turn_off')
            hass_entity_id: The HA entity_id (e.g., 'light.switch_name')
            service_data: Additional service data (optional)

        Returns:
            Response object
        """
        url = f'{self._api_base_url}/api/services/{domain}/{service}'
        data = {
            'entity_id': hass_entity_id,
        }
        if service_data:
            data.update(service_data)
            
        response = post( url, json = data, headers = self._headers, timeout = self._timeout_secs )
        if response.status_code not in [200, 201]:
            raise ValueError( f"Failed to call service: {response.status_code} {response.text}" )

        # Guard against the wrong-base-URL / misconfigured-proxy case
        # where the upstream returns a 2xx with non-JSON. Callers that
        # parse the response (e.g., HassController) would otherwise hit
        # an opaque JSONDecodeError downstream.
        content_type = response.headers.get('content-type', '') if response.headers else ''
        if 'json' not in content_type.lower():
            raise ValueError(
                f'HASS API URL may be incorrect. Expected JSON response but '
                f'received {content_type or "unknown content type"}. '
                f'Ensure the URL points at the HASS API root.'
            )

        logger.debug( f'HAss call_service: {domain}.{service} for {hass_entity_id}, response={response.status_code}' )
        return response

    
