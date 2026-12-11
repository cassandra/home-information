"""Gateway-level + manager URL-helper tests for the Frigate integration.

These cover:
  * ``FrigateManager.get_camera_snapshot_url`` / ``get_event_snapshot_url``
    — the URL helpers HI uses to point at Frigate's still-image
    endpoints.
  * ``FrigateGateway.get_entity_video_snapshot`` — entry point the
    presentation layer uses to fetch a live snapshot for a camera
    entity.
  * ``FrigateManager._reload_implementation`` health-recording —
    keeps the aggregate health honest so the UI banner doesn't show
    a degraded state while the monitor is reporting Healthy.
"""
from datetime import datetime, timedelta, timezone
import logging
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase

import hi.apps.common.datetimeproxy as datetimeproxy
from hi.apps.entity.constants import VideoStreamMetadataKeys
from hi.apps.entity.enums import EntityType, VideoQuality
from hi.apps.entity.models import Entity
from hi.apps.system.enums import ApiHealthStatusType, HealthStatusType
from hi.integrations.models import Integration

from hi.apps.entity.enums import VideoStreamType
from hi.apps.sense.transient_models import SensorResponse
from hi.services.frigate.constants import FrigateApi, FrigateDetailKeys, FrigateTimeouts
from hi.services.frigate.enums import FrigateAttributeType
from hi.services.frigate.frigate_manager import FrigateManager
from hi.services.frigate.frigate_metadata import FrigateMetaData
from hi.services.frigate.frigate_connector import FrigateConnector
from hi.services.frigate.frigate_models import FrigateCamera
from hi.services.frigate.frigate_stream_role_attributes import FrigateStreamRoleAttributes
from hi.integrations.connector.sync_result import IntegrationSyncResult
from hi.integrations.models import IntegrationAttribute
from hi.integrations.transient_models import IntegrationKey

logging.disable( logging.CRITICAL )


class TestFrigateManagerSnapshotUrls( TestCase ):
    """Helpers that build the still-image URLs HI emits in <img>
    tags (camera snapshot) and on SensorResponses (event snapshot).
    Returning ``None`` when the client is unavailable lets callers
    treat "no client yet" the same as "no snapshot capability"."""

    def setUp(self):
        self.manager = FrigateManager()
        self.mock_client = Mock( base_url = 'http://frigate.example' )

    def test_camera_snapshot_url_uses_latest_jpg_path(self):
        with patch.object(
            type( self.manager ), 'frigate_client',
            new_callable = lambda: property( lambda _ : self.mock_client ),
        ):
            url = self.manager.get_camera_snapshot_url( camera_name = 'front_yard' )
        self.assertIsNotNone( url )
        self.assertTrue( url.startswith( 'http://frigate.example/api/front_yard/latest.jpg' ) )
        # Cache-bust param keeps re-rendered <img> tags from showing
        # the prior frame.
        self.assertIn( '_t=', url )

    def test_camera_snapshot_url_scales_only_reduced_quality(self):
        for video_quality, expected_height_param in [
                ( VideoQuality.FULL, None ),
                ( VideoQuality.REDUCED, [ str( FrigateApi.REDUCED_SNAPSHOT_HEIGHT ) ] ),
        ]:
            with self.subTest( video_quality = video_quality ):
                with patch.object(
                    type( self.manager ), 'frigate_client',
                    new_callable = lambda: property( lambda _ : self.mock_client ),
                ):
                    url = self.manager.get_camera_snapshot_url( camera_name = 'front_yard',
                                                                video_quality = video_quality )
                query = parse_qs( urlsplit( url ).query )
                self.assertIn( '_t', query )
                self.assertEqual( query.get( 'h' ), expected_height_param )
            continue

    def test_event_snapshot_url_uses_events_snapshot_jpg_path(self):
        with patch.object(
            type( self.manager ), 'frigate_client',
            new_callable = lambda: property( lambda _ : self.mock_client ),
        ):
            url = self.manager.get_event_snapshot_url( event_id = '42' )
        self.assertIsNotNone( url )
        self.assertTrue(
            url.startswith( 'http://frigate.example/api/events/42/snapshot.jpg' )
        )
        self.assertIn( '_t=', url )

    def test_snapshot_urls_return_none_when_client_unavailable(self):
        """Integration disabled / unconfigured ⇒ no client ⇒ no URL.
        Callers must treat ``None`` as "no snapshot capability"."""
        with patch.object(
            type( self.manager ), 'frigate_client',
            new_callable = lambda: property( lambda _ : None ),
        ):
            self.assertIsNone(
                self.manager.get_camera_snapshot_url( camera_name = 'front_yard' )
            )
            self.assertIsNone(
                self.manager.get_event_snapshot_url( event_id = '42' )
            )


class _FrigateCameraMapTestBase( TestCase ):
    """Resets the singleton manager's camera map around each test and
    stubs Frigate at the client boundary."""

    API_CAMERAS = [
        {
            'name': 'front_yard',
            'config': { 'live': { 'streams': { 'Main': 'front_main', 'Sub': 'front_sub' } } },
            'go2rtc_stream_names': [ 'front_main', 'front_sub' ],
        },
        { 'config': {} },  # Malformed: no name.
    ]

    def setUp(self):
        self.manager = FrigateManager()
        self._reset_camera_map()
        self.addCleanup( self._reset_camera_map )

    def _reset_camera_map(self):
        self.manager._camera_map = {}
        self.manager._camera_map_refreshed_at = None
        self.manager._was_render_fetch_attempted = False
        datetimeproxy.reset()

    def _patch_client( self, client ):
        return patch.object(
            type( self.manager ), 'frigate_client',
            new_callable = lambda: property( lambda _ : client ),
        )

    def _live_stream_name( self, camera_name : str ) -> str:
        return self.manager.get_live_stream_name( camera_name = camera_name,
                                                  video_quality = VideoQuality.FULL )

    def _client_with_cameras( self, base_url = 'http://frigate.example' ):
        client = Mock( base_url = base_url )
        client.get_cameras.return_value = self.API_CAMERAS
        return client


class TestFrigateManagerLiveStream( _FrigateCameraMapTestBase ):
    """go2rtc stream URLs and the camera cache they are resolved from."""

    def test_live_stream_url_follows_base_url(self):
        for base_url, expected in [
                ( 'http://frigate.example:5000',
                  'ws://frigate.example:5000/live/mse/api/ws?src=front_yard' ),
                ( 'https://nvr.example/frigate/',
                  'wss://nvr.example/frigate/live/mse/api/ws?src=front_yard' ),
                ( 'ftp://frigate.example', None ),
        ]:
            with self.subTest( base_url = base_url ):
                with self._patch_client( Mock( base_url = base_url )):
                    url = self.manager.get_live_stream_url( stream_name = 'front_yard' )
                self.assertEqual( url, expected )
            continue

    def test_live_stream_url_encodes_stream_name(self):
        with self._patch_client( Mock( base_url = 'http://frigate.example' )):
            url = self.manager.get_live_stream_url( stream_name = 'front yard&x' )
        self.assertEqual( url, 'ws://frigate.example/live/mse/api/ws?src=front+yard%26x' )

    def test_live_stream_url_none_without_client(self):
        with self._patch_client( None ):
            self.assertIsNone( self.manager.get_live_stream_url( stream_name = 'front_yard' ))

    def test_refresh_skips_malformed_and_caches_stream_names(self):
        client = self._client_with_cameras()
        with self._patch_client( client ):
            camera_map = self.manager.refresh_camera_map()
            stream_name = self._live_stream_name( 'front_yard' )
        self.assertEqual( list( camera_map ), [ 'front_yard' ] )
        self.assertEqual( stream_name, 'front_main' )
        self.assertEqual( client.get_cameras.call_count, 1, 'served from the cache' )

    def test_camera_map_is_reused_until_max_age(self):
        client = self._client_with_cameras()
        max_age_secs = FrigateTimeouts.CAMERA_MAP_MAX_AGE_SECS
        datetimeproxy.set( datetime( 2026, 12, 1, 12, 0, 0, tzinfo = timezone.utc ))
        with self._patch_client( client ):
            self.manager.get_camera_map()
            datetimeproxy.increment( seconds = max_age_secs - 1 )
            camera_map = self.manager.get_camera_map()
            self.assertEqual( client.get_cameras.call_count, 1, 'reused within max age' )
            self.assertEqual( list( camera_map ), [ 'front_yard' ] )
            datetimeproxy.increment( seconds = 1 )
            self.manager.get_camera_map()
            self.assertEqual( client.get_cameras.call_count, 2, 'refreshed at max age' )

    def test_refresh_always_fetches(self):
        client = self._client_with_cameras()
        with self._patch_client( client ):
            self.manager.refresh_camera_map()
            self.manager.refresh_camera_map()
        self.assertEqual( client.get_cameras.call_count, 2 )

    def test_camera_map_raises_when_refresh_fails(self):
        client = Mock( base_url = 'http://frigate.example' )
        client.get_cameras.side_effect = ConnectionError( 'down' )
        with self._patch_client( client ):
            with self.assertRaises( ConnectionError ):
                self.manager.get_camera_map()

    def test_stream_name_never_refreshes_a_stale_map(self):
        client = self._client_with_cameras()
        with self._patch_client( client ):
            self.manager.refresh_camera_map()
            datetimeproxy.increment( seconds = 10 * FrigateTimeouts.CAMERA_MAP_MAX_AGE_SECS )
            self.assertEqual( self._live_stream_name( 'front_yard' ), 'front_main' )
        self.assertEqual( client.get_cameras.call_count, 1 )

    def test_stream_name_defaults_when_nothing_restreamed(self):
        client = Mock( base_url = 'http://frigate.example' )
        client.get_cameras.return_value = [ {
            'name': 'front_yard',
            'config': { 'live': { 'streams': { 'Main': 'front_main' } } },
            'go2rtc_stream_names': [],
        } ]
        with self._patch_client( client ):
            self.manager.refresh_camera_map()
            self.assertEqual( self._live_stream_name( 'front_yard' ), 'front_yard' )

    def test_failed_render_fetch_leaves_the_poll_to_refresh(self):
        """The render path's one failed attempt must not count as a
        refresh, or polls would use an empty map until it aged out."""
        client = self._client_with_cameras()
        client.get_cameras.side_effect = [ ConnectionError( 'down' ), self.API_CAMERAS ]
        with self._patch_client( client ):
            self._live_stream_name( 'front_yard' )
            camera_map = self.manager.get_camera_map()
        self.assertEqual( list( camera_map ), [ 'front_yard' ] )

    def test_stream_name_before_any_refresh_fetches_once(self):
        client = self._client_with_cameras()
        with self._patch_client( client ):
            self.assertEqual( self._live_stream_name( 'front_yard' ), 'front_main' )
            self._live_stream_name( 'unknown' )
        self.assertEqual( client.get_cameras.call_count, 1 )

    def test_stream_name_defaults_when_fetch_fails_without_retrying(self):
        client = Mock( base_url = 'http://frigate.example' )
        client.get_cameras.side_effect = ConnectionError( 'down' )
        with self._patch_client( client ):
            for _ in range( 2 ):
                self.assertEqual( self._live_stream_name( 'front_yard' ), 'front_yard' )
                continue
        self.assertEqual( client.get_cameras.call_count, 1 )


class TestFrigateGatewayEntityLiveStream( _FrigateCameraMapTestBase ):

    def setUp(self):
        super().setUp()
        self.gateway = FrigateConnector()

    def _make_camera_entity( self,
                             has_video_stream  : bool = True,
                             integration_id    : str  = None,
                             integration_name  : str  = 'camera.front_yard' ) -> Entity:
        return Entity.objects.create(
            name = 'Front Yard',
            entity_type_str = str( EntityType.CAMERA ),
            integration_id = integration_id or FrigateMetaData.integration_id,
            integration_name = integration_name,
            has_video_snapshot = True,
            has_video_stream = has_video_stream,
        )

    def test_returns_go2rtc_stream_for_video_quality(self):
        """Before any sync the entity has no role attributes, so the roles
        are recognized from the config."""
        entity = self._make_camera_entity()
        for video_quality, expected_url in [
                ( VideoQuality.FULL, 'ws://frigate.example/live/mse/api/ws?src=front_main' ),
                ( VideoQuality.REDUCED, 'ws://frigate.example/live/mse/api/ws?src=front_sub' ),
        ]:
            with self.subTest( video_quality = video_quality ):
                with self._patch_client( self._client_with_cameras() ):
                    video_stream = self.gateway.get_entity_video_stream( entity = entity,
                                                                         video_quality = video_quality )
                self.assertEqual( video_stream.stream_type, VideoStreamType.GO2RTC )
                self.assertEqual( video_stream.source_url, expected_url )
            continue

    def test_plays_the_streams_the_attributes_hold(self):
        entity = self._make_camera_entity()
        FrigateStreamRoleAttributes.sync(
            entity = entity,
            camera = FrigateCamera.from_api_dict( self.API_CAMERAS[ 0 ] ),
            result = IntegrationSyncResult( title = 'test' ),
        )
        for attribute_name, stream_name in [ ( 'Full-size stream', 'front_sub' ),
                                             ( 'Preview stream', 'front_main' ) ]:
            attribute = entity.attributes.get( name = attribute_name )
            attribute.value = stream_name
            attribute.save()
            continue
        for video_quality, expected_src in [ ( VideoQuality.FULL, 'front_sub' ),
                                             ( VideoQuality.REDUCED, 'front_main' ) ]:
            with self.subTest( video_quality = video_quality ):
                with self._patch_client( self._client_with_cameras() ):
                    video_stream = self.gateway.get_entity_video_stream( entity = entity,
                                                                         video_quality = video_quality )
                self.assertTrue( video_stream.source_url.endswith( f'src={expected_src}' ))
            continue

    def test_returns_none_when_unavailable(self):
        client = self._client_with_cameras()
        for has_video_stream, integration_id, integration_name, active_client in [
                ( False, None, 'camera.front_yard', client ),
                ( True, 'some.other.integration', 'camera.front_yard', client ),
                ( True, None, 'system', client ),
                ( True, None, 'camera.front_yard', None ),
        ]:
            with self.subTest( has_video_stream = has_video_stream, integration_id = integration_id,
                               integration_name = integration_name, has_client = bool( active_client )):
                entity = self._make_camera_entity( has_video_stream = has_video_stream,
                                                   integration_id = integration_id,
                                                   integration_name = integration_name )
                with self._patch_client( active_client ):
                    self.assertIsNone( self.gateway.get_entity_video_stream( entity = entity ))
                entity.delete()
            continue


class TestFrigateGatewayVideoSnapshot( TestCase ):
    """``FrigateGateway.get_entity_video_snapshot`` — the presentation
    layer's entry point for a live still frame on a Frigate camera
    entity. Should return ``None`` for non-Frigate entities, entities
    that have opted out (``has_video_snapshot=False``), or when no
    client is available; otherwise a ``VideoSnapshot`` pointing at
    the live JPEG URL."""

    def setUp(self):
        self.gateway = FrigateConnector()

    def _make_camera_entity( self,
                             integration_name      : str  = 'camera.front_yard',
                             has_video_snapshot   : bool = True,
                             integration_id        : str  = None ) -> Entity:
        return Entity.objects.create(
            name = 'Front Yard',
            entity_type_str = str( EntityType.CAMERA ),
            integration_id = integration_id or FrigateMetaData.integration_id,
            integration_name = integration_name,
            has_video_snapshot = has_video_snapshot,
            has_video_stream = True,
        )

    def test_returns_snapshot_for_frigate_camera_entity(self):
        entity = self._make_camera_entity()
        with patch.object(
            FrigateManager, 'get_camera_snapshot_url',
            return_value = 'http://frigate.example/api/front_yard/latest.jpg?_t=1',
        ):
            snapshot = self.gateway.get_entity_video_snapshot( entity = entity )
        self.assertIsNotNone( snapshot )
        self.assertEqual(
            snapshot.source_url,
            'http://frigate.example/api/front_yard/latest.jpg?_t=1',
        )
        self.assertEqual( snapshot.metadata, { 'camera_name': 'front_yard' } )

    def test_returns_none_when_entity_opts_out_of_snapshots(self):
        entity = self._make_camera_entity( has_video_snapshot = False )
        self.assertIsNone( self.gateway.get_entity_video_snapshot( entity = entity ))

    def test_returns_none_for_non_frigate_entity(self):
        entity = self._make_camera_entity( integration_id = 'some.other.integration' )
        self.assertIsNone( self.gateway.get_entity_video_snapshot( entity = entity ))

    def test_returns_none_when_integration_name_lacks_camera_prefix(self):
        """Defensive: integration_name should always start with
        ``camera.`` for a Frigate camera entity, but a stray
        non-camera Frigate row shouldn't crash the snapshot path."""
        entity = self._make_camera_entity( integration_name = 'system' )
        self.assertIsNone( self.gateway.get_entity_video_snapshot( entity = entity ))

    def test_returns_none_when_manager_has_no_client(self):
        """When the client isn't built yet (integration disabled),
        ``get_camera_snapshot_url`` returns ``None`` — the gateway
        propagates that as "no snapshot capability"."""
        entity = self._make_camera_entity()
        with patch.object(
            FrigateManager, 'get_camera_snapshot_url', return_value = None,
        ):
            self.assertIsNone( self.gateway.get_entity_video_snapshot( entity = entity ))


class TestFrigateManagerRecordingClipUrl( TestCase ):

    def _get_url( self, client ):
        start_datetime = datetime.fromtimestamp( 1796156781, tz = timezone.utc )
        manager = FrigateManager()
        with patch.object(
            type( manager ), 'frigate_client',
            new_callable = lambda: property( lambda _ : client ),
        ):
            return manager.get_recording_clip_url(
                camera_name = 'drive',
                start_datetime = start_datetime,
                end_datetime = start_datetime + timedelta( seconds = 20.5 ),
            )

    def test_url_names_camera_and_time_range(self):
        url = self._get_url( Mock( base_url = 'http://frigate.example' ))
        self.assertTrue( url.startswith(
            'http://frigate.example/api/drive/start/1796156781.0/end/1796156801.5/clip.mp4'
        ))

    def test_returns_none_when_client_unavailable(self):
        self.assertIsNone( self._get_url( None ))


class TestFrigateGatewayEventSnapshotUrl( TestCase ):
    """``FrigateGateway.get_sensor_response_event_snapshot_url``
    builds the snapshot URL fresh from the Frigate event id in the
    response's details each call so the URL always reflects current manager state."""

    def setUp(self):
        self.gateway = FrigateConnector()

    def _make_response( self, has_snapshot = True, event_id = 'evt-1' ):
        return SensorResponse(
            integration_key = IntegrationKey(
                integration_id = FrigateMetaData.integration_id,
                integration_name = 'camera.object.front_yard',
            ),
            value = 'object_person',
            timestamp = datetime.now(),
            correlation_id = 'activity-1',
            detail_attrs = { FrigateDetailKeys.EVENT_ID: event_id } if event_id else None,
            has_event_video_snapshot = has_snapshot,
        )

    def test_url_is_that_of_the_frigate_event_in_the_details(self):
        response = self._make_response()
        with patch.object(
            FrigateManager, 'frigate_client',
            new_callable = lambda: property( lambda _ : Mock( base_url = 'http://frigate.example' )),
        ):
            url = self.gateway.get_sensor_response_event_snapshot_url(
                sensor_response = response,
            )
        self.assertTrue( url.startswith( 'http://frigate.example/api/events/evt-1/snapshot.jpg' ))

    def test_returns_none_when_response_has_no_snapshot(self):
        response = self._make_response( has_snapshot = False )
        self.assertIsNone(
            self.gateway.get_sensor_response_event_snapshot_url(
                sensor_response = response,
            )
        )

    def test_returns_none_when_response_names_no_frigate_event(self):
        response = self._make_response( event_id = None )
        self.assertIsNone(
            self.gateway.get_sensor_response_event_snapshot_url(
                sensor_response = response,
            )
        )


class TestFrigateGatewayVideoStream( TestCase ):

    START = datetime( 2026, 5, 20, 12, 0, 0, tzinfo = timezone.utc )
    DURATION_SECS = 10
    CLIP_END = START + timedelta( seconds = DURATION_SECS + FrigateTimeouts.CLIP_PADDING_SECS )
    READY = CLIP_END + timedelta( seconds = FrigateTimeouts.CLIP_READY_DELAY_SECS )

    def _get_stream( self,
                     has_clip      = True,
                     detail_attrs  = None,
                     now           = READY,
                     url           = 'http://frigate.example/clip.mp4' ):
        if detail_attrs is None:
            detail_attrs = {
                FrigateDetailKeys.START_TIME: self.START.isoformat(),
                FrigateDetailKeys.DURATION_SECS: str( self.DURATION_SECS ),
            }
        response = SensorResponse(
            integration_key = IntegrationKey(
                integration_id = FrigateMetaData.integration_id,
                integration_name = 'camera.object.front_yard',
            ),
            value = 'object_none',
            timestamp = self.CLIP_END,
            has_event_video_clip = has_clip,
            detail_attrs = detail_attrs,
        )
        with ( patch.object( FrigateManager, 'get_recording_clip_url', return_value = url )
               as self.mock_get_url,
               patch( 'hi.services.frigate.frigate_connector.datetimeproxy.now',
                      return_value = now ) ):
            return FrigateConnector().get_sensor_response_video_stream(
                sensor_response = response,
            )

    def test_clip_covers_the_activity_with_padding(self):
        stream = self._get_stream()
        self.assertEqual( stream.stream_type, VideoStreamType.MP4 )
        self.assertEqual( stream.source_url, 'http://frigate.example/clip.mp4' )
        self.assertEqual( stream.metadata[ VideoStreamMetadataKeys.DURATION_SECS ], 20 )
        self.mock_get_url.assert_called_once_with(
            camera_name = 'front_yard',
            start_datetime = self.START - timedelta( seconds = FrigateTimeouts.CLIP_PADDING_SECS ),
            end_datetime = self.CLIP_END,
        )

    def test_none_until_frigate_has_had_time_to_write_it(self):
        self.assertIsNone( self._get_stream( now = self.READY - timedelta( seconds = 1 )))

    def test_none_when_response_has_no_clip(self):
        self.assertIsNone( self._get_stream( has_clip = False ))

    def test_none_when_details_lack_a_time_range(self):
        start = { FrigateDetailKeys.START_TIME: self.START.isoformat() }
        for detail_attrs in [
                {},
                start,
                { **start, FrigateDetailKeys.DURATION_SECS: 'bad' },
                { FrigateDetailKeys.DURATION_SECS: '10' },
        ]:
            with self.subTest( detail_attrs = detail_attrs ):
                self.assertIsNone( self._get_stream( detail_attrs = detail_attrs ))
            continue

    def test_none_when_manager_has_no_client(self):
        self.assertIsNone( self._get_stream( url = None ))


class TestFrigateManagerHealthRecording( TestCase ):
    """``FrigateManager._reload_implementation`` records the manager's
    own health based on what reload actually does (DB read + client
    construction). The api_health_status slot is reserved for actual
    API-call outcomes set by ``api_call_context`` wrappers; reload
    never touches it because reload doesn't call the API."""

    def setUp(self):
        # FrigateManager is a singleton — health state from prior tests
        # leaks otherwise. Force a fresh provider setup on both slots.
        self.manager = FrigateManager()
        self.manager._health_status = self.manager.initial_health_status
        if hasattr( self.manager, '_api_health_status' ):
            del self.manager._api_health_status

    def test_no_integration_row_records_disabled(self):
        Integration.objects.filter(
            integration_id = FrigateMetaData.integration_id,
        ).delete()
        self.manager._reload_implementation()
        self.assertEqual(
            self.manager.health_status._base_status,
            HealthStatusType.DISABLED,
        )
        self.assertEqual(
            self.manager.api_health_status.status,
            ApiHealthStatusType.UNKNOWN,
        )
        self.assertIsNone( self.manager._frigate_client )

    def test_disabled_integration_records_disabled(self):
        integration, _ = Integration.objects.get_or_create(
            integration_id = FrigateMetaData.integration_id,
            defaults = { 'is_enabled': False },
        )
        integration.is_enabled = False
        integration.save()
        self.manager._reload_implementation()
        self.assertEqual(
            self.manager.health_status._base_status,
            HealthStatusType.DISABLED,
        )
        self.assertEqual(
            self.manager.api_health_status.status,
            ApiHealthStatusType.UNKNOWN,
        )
        self.assertIsNone( self.manager._frigate_client )

    def test_successful_reload_records_manager_healthy_and_leaves_api_unknown(self):
        integration, _ = Integration.objects.get_or_create(
            integration_id = FrigateMetaData.integration_id,
            defaults = { 'is_enabled': True },
        )
        integration.is_enabled = True
        integration.save()
        with patch(
            'hi.services.frigate.frigate_manager.FrigateClientFactory.create_client',
            return_value = Mock( base_url = 'http://frigate.example' ),
        ):
            self.manager._reload_implementation()
        self.assertEqual(
            self.manager.health_status._base_status,
            HealthStatusType.HEALTHY,
        )
        self.assertEqual(
            self.manager.api_health_status.status,
            ApiHealthStatusType.UNKNOWN,
        )
        self.assertIsNotNone( self.manager._frigate_client )

    def test_client_build_failure_records_manager_error_and_leaves_api_unknown(self):
        integration, _ = Integration.objects.get_or_create(
            integration_id = FrigateMetaData.integration_id,
            defaults = { 'is_enabled': True },
        )
        integration.is_enabled = True
        integration.save()
        with patch(
            'hi.services.frigate.frigate_manager.FrigateClientFactory.create_client',
            side_effect = ValueError( 'Base URL is required.' ),
        ):
            self.manager._reload_implementation()
        self.assertEqual(
            self.manager.health_status._base_status,
            HealthStatusType.ERROR,
        )
        self.assertEqual(
            self.manager.api_health_status.status,
            ApiHealthStatusType.UNKNOWN,
        )
        self.assertIsNone( self.manager._frigate_client )


class TestFrigateManagerShouldAddAlarmEvents( TestCase ):
    """``FrigateManager.should_add_alarm_events`` reads the boolean
    ``ADD_ALARM_EVENTS`` integration attribute. Default off so a
    freshly-imported install isn't unexpectedly noisy with alarms."""

    def setUp(self):
        self.manager = FrigateManager()
        # Bypass ensure_initialized so the test fixture's
        # _attribute_map isn't clobbered by a reload triggered on
        # first property read.
        self.manager._was_initialized = True
        self.manager._attribute_map = {}

    def _make_attribute( self, value : str ) -> IntegrationAttribute:
        return IntegrationAttribute(
            integration_key = IntegrationKey(
                integration_id = FrigateMetaData.integration_id,
                integration_name = str( FrigateAttributeType.ADD_ALARM_EVENTS ),
            ),
            value = value,
        )

    def test_default_when_attribute_absent_is_false(self):
        self.assertFalse( self.manager.should_add_alarm_events )

    def test_attribute_true_value_returns_true(self):
        self.manager._attribute_map = {
            FrigateAttributeType.ADD_ALARM_EVENTS: self._make_attribute( 'True' ),
        }
        self.assertTrue( self.manager.should_add_alarm_events )

    def test_attribute_false_value_returns_false(self):
        self.manager._attribute_map = {
            FrigateAttributeType.ADD_ALARM_EVENTS: self._make_attribute( 'False' ),
        }
        self.assertFalse( self.manager.should_add_alarm_events )


class TestFrigateManagerValidateAccess( TestCase ):

    def _validate( self, version = '0.18.2', **client_kwargs ):
        client = Mock()
        client.get_version.return_value = version
        client.configure_mock( **client_kwargs )
        with patch(
            'hi.services.frigate.frigate_manager.FrigateClientFactory.create_client',
            return_value = client,
        ):
            return FrigateManager().validate_access(
                integration_attributes = [],
                timeout_secs = 5.0,
            )

    def test_supported_version_succeeds(self):
        self.assertTrue( self._validate().is_success )

    def test_both_requests_together_stay_within_the_timeout(self):
        with patch(
            'hi.services.frigate.frigate_manager.FrigateClientFactory.create_client',
            return_value = Mock( **{ 'get_version.return_value': '0.18.2' }),
        ) as create_client:
            FrigateManager().validate_access( integration_attributes = [], timeout_secs = 5.0 )
        self.assertEqual( create_client.call_args.kwargs[ 'timeout_secs' ], 2.5 )

    def test_unsupported_version_fails_naming_both_versions(self):
        result = self._validate( version = '0.14.1-f4f3cfa' )
        self.assertFalse( result.is_success )
        self.assertIn( '0.14.1', result.message )
        self.assertIn( '0.15', result.message )

    def test_unrecognized_version_succeeds(self):
        self.assertTrue( self._validate( version = 'dev' ).is_success )

    def test_version_fetch_failure_fails(self):
        result = self._validate( **{ 'get_version.side_effect': ValueError( 'no version' ) } )
        self.assertFalse( result.is_success )


class TestFrigateManagerEventRequests( TestCase ):

    def test_event_filters_reach_the_client(self):
        client = Mock( **{ 'get_events.return_value': [] } )
        manager = FrigateManager()
        with patch.object(
            type( manager ), 'frigate_client',
            new_callable = lambda: property( lambda _ : client ),
        ):
            manager.get_events( after = 12.5, in_progress = False )
        client.get_events.assert_called_once_with( after = 12.5, in_progress = False )
