import json
import logging
from typing import Any, Dict, List, Optional

from django.http import Http404
from requests import get

from .constants import FrigateApi, FrigateCameraDictKeys, FrigateTimeouts

logger = logging.getLogger(__name__)


class FrigateClient:
    """Encapsulated HTTP client for Frigate's REST API.

    Modeled on ``HassClient``: per-instance base URL and headers,
    explicit per-method endpoint wrappers, status-code / content-type
    checks at the boundary. Frigate's v1 auth model is "behind a
    reverse proxy" with an optional verbatim ``Authorization`` header
    the operator pastes in (no JWT login flow in v1).

    Methods raise ``ValueError`` with a descriptive message at the
    boundary so the monitor / connection-test paths can record a
    meaningful error rather than letting opaque JSON / decode errors
    bubble up to operators.
    """

    BASE_URL = 'base_url'
    AUTH_HEADER = 'auth_header'

    DEFAULT_TIMEOUT_SECS = FrigateTimeouts.API_TIMEOUT_SECS

    def __init__( self,
                  api_options    : Dict[ str, str ],
                  timeout_secs   : Optional[ float ] = None ):
        base_url = api_options.get( self.BASE_URL )
        if not base_url:
            raise ValueError( 'FrigateClient requires a base_url.' )
        self._base_url = base_url.rstrip( '/' )

        self._headers : Dict[ str, str ] = {
            'Accept': 'application/json',
        }
        auth_value = api_options.get( self.AUTH_HEADER )
        if auth_value:
            self._headers[ 'Authorization' ] = auth_value

        self._timeout_secs = (
            timeout_secs if timeout_secs is not None else self.DEFAULT_TIMEOUT_SECS
        )
        return

    @property
    def base_url(self) -> str:
        return self._base_url

    # ---- Reachability probe (used by validate_access) ------------------

    def ping(self) -> None:
        """Lightweight reachability probe against ``/api/config``.

        Confirms the base URL points at a Frigate instance (or whatever
        is fronting it) and that the response is JSON-shaped — a 200
        with HTML usually means the URL is fronting the Frigate web UI
        rather than the API, and we want ``validate_access`` to fail
        at save time instead of letting the polling path JSONDecode
        later. Returns ``None`` on success; raises ``ValueError`` with
        a diagnostic message on failure. Network errors propagate."""
        self._get_config()
        return

    # ---- Inbound (query) endpoints -------------------------------------

    def get_cameras( self ) -> List[ Dict ]:
        """Camera list, derived from the ``cameras`` map in
        ``/api/config``. Frigate exposes its camera set through the
        live config rather than a dedicated endpoint. Each returned
        dict carries the camera name, its config, and the go2rtc
        streams its live view can play (``FrigateCameraDictKeys``)."""
        config_data = self._get_config()
        cameras_map = config_data.get( 'cameras' )
        if not isinstance( cameras_map, dict ):
            raise ValueError(
                f'Frigate /api/config response missing or malformed "cameras"'
                f' field: got {type(cameras_map).__name__}'
            )
        go2rtc_config = config_data.get( FrigateApi.GO2RTC_FIELD )
        go2rtc_streams = go2rtc_config.get( FrigateApi.STREAMS_FIELD ) if isinstance( go2rtc_config, dict ) else None
        go2rtc_stream_names = list( go2rtc_streams ) if isinstance( go2rtc_streams, dict ) else []
        return [
            {
                FrigateCameraDictKeys.NAME: camera_name,
                FrigateCameraDictKeys.CONFIG: camera_config,
                FrigateCameraDictKeys.GO2RTC_STREAM_NAMES: go2rtc_stream_names,
            }
            for camera_name, camera_config in cameras_map.items()
        ]

    def get_events( self,
                    after        : Optional[ float ] = None,
                    in_progress  : Optional[ bool ]  = None,
                    limit        : int               = FrigateApi.EVENTS_LIMIT ) -> List[ Dict ]:
        """``GET /api/events`` - list events, newest first by start_time.

        ``after`` (epoch seconds) keeps only events whose start_time is
        strictly later. ``in_progress`` keeps only open (True) or only
        closed (False) events, whatever their start_time. Thumbnails are
        never requested: they are large and HI does not use them."""
        params : Dict[ str, Any ] = {
            FrigateApi.INCLUDE_THUMBNAILS_PARAM: 0,
            FrigateApi.LIMIT_PARAM: limit,
        }
        if after is not None:
            params[ FrigateApi.AFTER_PARAM ] = after
        if in_progress is not None:
            params[ FrigateApi.IN_PROGRESS_PARAM ] = int( in_progress )
        data = self._get_json(
            path = FrigateApi.EVENTS_PATH,
            params = params,
        )
        if not isinstance( data, list ):
            raise ValueError(
                f'Frigate /api/events response was not a list:'
                f' got {type(data).__name__}'
            )
        return data

    def get_event( self, event_id : str ) -> Dict:
        """``GET /api/events/<id>`` — single event detail."""
        path = f'{FrigateApi.EVENTS_PATH}/{event_id}'
        data = self._get_json( path = path )
        if not isinstance( data, dict ):
            raise ValueError(
                f'Frigate /api/events/{event_id} response was not a JSON object:'
                f' got {type(data).__name__}'
            )
        return data

    def get_timeline( self, event_id : str ) -> List[ Dict ]:
        """``GET /api/timeline`` - one tracked object's timeline entries,
        oldest first. Empty for an unknown object."""
        data = self._get_json(
            path = FrigateApi.TIMELINE_PATH,
            params = {
                FrigateApi.SOURCE_ID_PARAM: event_id,
                FrigateApi.LIMIT_PARAM: FrigateApi.TIMELINE_LIMIT,
            },
        )
        if not isinstance( data, list ):
            raise ValueError(
                f'Frigate /api/timeline response was not a list:'
                f' got {type(data).__name__}'
            )
        return data

    def get_version( self ) -> str:
        """Frigate's version string, from ``/api/stats``."""
        data = self._get_json( path = FrigateApi.STATS_PATH )
        service = data.get( FrigateApi.SERVICE_FIELD ) if isinstance( data, dict ) else None
        version = service.get( FrigateApi.VERSION_FIELD ) if isinstance( service, dict ) else None
        if not version:
            raise ValueError( 'Frigate /api/stats response has no service version.' )
        return str( version )

    # ---- Internal: shared request + validation -------------------------

    def _get_config(self) -> Dict:
        """Fetch ``/api/config`` and validate the response is a dict.
        Shared by ``ping()`` and ``get_cameras()``."""
        data = self._get_json( path = FrigateApi.CONFIG_PATH )
        if not isinstance( data, dict ):
            raise ValueError(
                f'Frigate /api/config response was not a JSON object:'
                f' got {type(data).__name__}'
            )
        return data

    def _get_json(
            self,
            path    : str,
            params  : Optional[ Dict[ str, Any ] ] = None,
    ) -> Any:
        """GET ``path`` against the configured base URL and return
        parsed JSON. Status code, content-type, and JSON-parse errors
        all raise ``ValueError`` with diagnostic messages that include
        the path so monitor / validate_access paths can record what
        failed."""
        url = f'{self._base_url}{path}'
        response = get(
            url,
            headers = self._headers,
            timeout = self._timeout_secs,
            params = params,
        )
        if response.status_code == 404:
            raise Http404( f'Frigate {path}: {response.text}' )
        if response.status_code not in (200, 201):
            raise ValueError(
                f'Frigate {path} request failed:'
                f' {response.status_code} {response.text}'
            )
        content_type = ( response.headers or {} ).get( 'content-type', '' )
        if 'json' not in content_type.lower():
            raise ValueError(
                f'Frigate API URL may be incorrect. Expected JSON response'
                f' from {path} but received'
                f' {content_type or "unknown content type"}.'
                f' Ensure the URL points at the Frigate API root.'
            )
        try:
            return json.loads( response.text )
        except json.JSONDecodeError as e:
            raise ValueError(
                f'Frigate {path} response was not valid JSON: {e}'
            ) from e

