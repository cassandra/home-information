import json
import logging
from unittest.mock import AsyncMock, Mock

from asgiref.sync import async_to_sync
from django.test import TestCase

from hi.apps.control.models import Controller
from hi.apps.entity.enums import EntityStateType, EntityType
from hi.apps.entity.models import Entity
from hi.apps.event.enums import EventClauseOperator
from hi.apps.event.models import EventDefinition
from hi.apps.sense.models import Sensor

from hi.services.frigate.frigate_manager import FrigateManager
from hi.services.frigate.frigate_models import FrigateCamera
from hi.services.frigate.frigate_metadata import FrigateMetaData
from hi.services.frigate.frigate_connector import FrigateConnector
from hi.services.frigate.frigate_stream_role_attributes import FrigateStreamRoleAttributes

logging.disable( logging.CRITICAL )


class _FrigateSyncTestBase( TestCase ):

    def setUp(self):
        self.synchronizer = FrigateConnector()
        self.mock_manager = Mock( spec = FrigateManager )
        # Default: alarm-event auto-creation off so tests that don't
        # care about it don't silently exercise the event-creation
        # path. Tests that need it set this to True explicitly.
        self.mock_manager.should_add_alarm_events = False
        self.synchronizer._frigate_manager = self.mock_manager

    def _set_upstream_cameras( self,
                               cameras              : list,
                               go2rtc_stream_names  : list = None ) -> None:
        """Configure the mocked client to return the given camera list.

        ``cameras`` accepts either bare camera-name strings or
        ``(name, config_dict)`` tuples for tests that want to set
        per-camera config fields like ``friendly_name``. By default
        go2rtc restreams every camera."""
        self.mock_manager.frigate_client = Mock()
        normalized = []
        for entry in cameras:
            if isinstance( entry, tuple ):
                name, config = entry
            else:
                name, config = entry, { 'enabled': True }
            normalized.append( { 'name': name, 'config': config } )
        if go2rtc_stream_names is None:
            go2rtc_stream_names = [ camera[ 'name' ] for camera in normalized ]
        for camera in normalized:
            camera[ 'go2rtc_stream_names' ] = go2rtc_stream_names
        camera_map = {
            camera[ 'name' ]: FrigateCamera.from_api_dict( camera ) for camera in normalized
        }
        self.mock_manager.refresh_camera_map.return_value = camera_map
        self.mock_manager.refresh_camera_map_async = AsyncMock( return_value = camera_map )

    def _set_upstream_camera( self, streams : dict, go2rtc_stream_names : list = None ):
        """One camera, 'front', with the given live streams; go2rtc
        restreams all of them by default."""
        if go2rtc_stream_names is None:
            go2rtc_stream_names = list( streams.values() )
        self._set_upstream_cameras( [ ( 'front', { 'live': { 'streams': streams } } ) ],
                                    go2rtc_stream_names = go2rtc_stream_names )

    def _sync_camera( self, streams : dict, go2rtc_stream_names : list = None ):
        self._set_upstream_camera( streams, go2rtc_stream_names = go2rtc_stream_names )
        return self.synchronizer._sync_impl( is_initial_connect = False )

    def _entity( self ) -> Entity:
        return Entity.objects.get( integration_id = FrigateMetaData.integration_id )

    def _set_attribute( self, attribute_name : str, value : str ):
        attribute = self._entity().attributes.get( name = attribute_name )
        attribute.value = value
        attribute.save()


class TestFrigateSyncImpl( _FrigateSyncTestBase ):

    def test_sync_returns_error_when_client_missing(self):
        self.mock_manager.frigate_client = None
        result = self.synchronizer._sync_impl( is_initial_connect = True )
        self.assertEqual( result.title, 'Connect Result' )
        self.assertEqual( len( result.error_list ), 1 )
        self.assertIn( 'integration disabled', result.error_list[0].lower() )
        self.assertEqual( Entity.objects.count(), 0 )

    def test_sync_creates_entity_with_object_presence_sensor(self):
        """Each Frigate camera becomes one HI CAMERA entity carrying
        a single OBJECT_PRESENCE sensor. Frigate couples motion to
        object detection (no motion-without-class signal on the events
        API), so OBJECT_PRESENCE subsumes the "is motion happening"
        signal and a separate MOVEMENT sensor would always mirror it."""
        self._set_upstream_cameras( [ 'front_yard' ] )
        result = self.synchronizer._sync_impl( is_initial_connect = True )

        entities = list( Entity.objects.filter(
            integration_id = FrigateMetaData.integration_id,
        ))
        self.assertEqual( len( entities ), 1 )
        entity = entities[0]
        self.assertEqual( entity.name, 'front_yard' )
        self.assertEqual( entity.entity_type_str, str( EntityType.CAMERA ) )
        self.assertEqual( entity.integration_name, 'camera.front_yard' )
        self.assertTrue( entity.has_video_stream )
        self.assertTrue( entity.has_video_snapshot )
        self.assertEqual(
            entity.video_snapshot_stream_fps,
            self.synchronizer.CAMERA_SNAPSHOT_STREAM_FPS,
        )

        sensors = list( Sensor.objects.filter(
            entity_state__entity = entity,
            entity_state__entity_state_type_str = str( EntityStateType.OBJECT_PRESENCE ),
        ))
        self.assertEqual( len( sensors ), 1 )
        sensor = sensors[0]
        self.assertEqual( sensor.integration_name, 'camera.object.front_yard' )
        # Frigate stores a clip + snapshot per event by default;
        # advertise both capabilities so the Video Browse / history
        # views offer the playback affordances.
        self.assertTrue( sensor.provides_event_video_clip )
        self.assertTrue( sensor.provides_event_video_snapshot )

        # v1 exposes no Controllers — Frigate's only HTTP-reachable
        # operator-toggle (cameras.<name>.detect.enabled) is a config
        # edit rather than transient state, so we don't surface it
        # as a HI control. See FrigateController docstring.
        controllers = list( Controller.objects.filter( entity_state__entity = entity ))
        self.assertEqual( controllers, [] )

        self.assertIn( 'front_yard', result.created_list )
        self.assertEqual( result.error_list, [] )

    def test_sync_is_idempotent_for_existing_cameras(self):
        self._set_upstream_cameras( [ 'front_yard' ] )
        first = self.synchronizer._sync_impl( is_initial_connect = True )
        self.assertEqual( len( first.created_list ), 1 )

        # Second sync against the same upstream — no new entities,
        # no new sensors, and no error rows.
        second = self.synchronizer._sync_impl( is_initial_connect = False )
        self.assertEqual( second.created_list, [] )
        self.assertEqual( second.error_list, [] )
        self.assertEqual(
            Entity.objects.filter(
                integration_id = FrigateMetaData.integration_id,
            ).count(),
            1,
        )
        object_presence_sensors = Sensor.objects.filter(
            entity_state__entity__integration_id = FrigateMetaData.integration_id,
            entity_state__entity_state_type_str = str( EntityStateType.OBJECT_PRESENCE ),
        )
        self.assertEqual( object_presence_sensors.count(), 1 )

    def test_sync_removes_entities_for_cameras_no_longer_present(self):
        self._set_upstream_cameras( [ 'front_yard', 'back_door' ] )
        self.synchronizer._sync_impl( is_initial_connect = True )
        self.assertEqual(
            Entity.objects.filter(
                integration_id = FrigateMetaData.integration_id,
            ).count(),
            2,
        )

        # Drop 'back_door' upstream. Refresh sync should remove it.
        self._set_upstream_cameras( [ 'front_yard' ] )
        result = self.synchronizer._sync_impl( is_initial_connect = False )

        remaining_names = list( Entity.objects.filter(
            integration_id = FrigateMetaData.integration_id,
        ).values_list( 'name', flat = True ))
        self.assertEqual( remaining_names, [ 'front_yard' ] )
        self.assertEqual( result.error_list, [] )

    def test_sync_preserves_user_edited_name_on_update(self):
        self._set_upstream_cameras( [ 'front_yard' ] )
        self.synchronizer._sync_impl( is_initial_connect = True )

        entity = Entity.objects.get(
            integration_id = FrigateMetaData.integration_id,
        )
        entity.name = 'Front Porch'
        # Toggle integration-owned flags away from the canonical
        # values so the update path has something to heal.
        entity.has_video_snapshot = False
        entity.video_snapshot_stream_fps = None
        entity.save()

        result = self.synchronizer._sync_impl( is_initial_connect = False )

        entity.refresh_from_db()
        self.assertEqual( entity.name, 'Front Porch' )
        self.assertEqual( result.updated_list, [ 'Front Porch' ] )
        self.assertTrue( entity.has_video_snapshot )
        self.assertEqual(
            entity.video_snapshot_stream_fps,
            self.synchronizer.CAMERA_SNAPSHOT_STREAM_FPS,
        )
        self.assertEqual( result.error_list, [] )

    def test_sync_follows_go2rtc_restreaming(self):
        """Live video only for a camera with a stream go2rtc
        restreams; a later sync applies changes either way and reports
        the camera as updated."""
        self._set_upstream_cameras( [ 'front_yard' ], go2rtc_stream_names = [] )
        result = self.synchronizer._sync_impl( is_initial_connect = True )
        entity = Entity.objects.get(
            integration_id = FrigateMetaData.integration_id,
        )
        self.assertFalse( entity.has_video_stream )
        self.assertTrue( entity.has_video_snapshot )
        self.assertEqual( len( result.warning_list ), 1 )

        self._set_upstream_cameras( [ 'front_yard' ] )
        result = self.synchronizer._sync_impl( is_initial_connect = False )
        entity.refresh_from_db()
        self.assertTrue( entity.has_video_stream )
        self.assertEqual( result.updated_list, [ 'front_yard' ] )
        self.assertEqual( result.warning_list, [] )

        self._set_upstream_cameras( [ 'front_yard' ], go2rtc_stream_names = [] )
        result = self.synchronizer._sync_impl( is_initial_connect = False )
        entity.refresh_from_db()
        self.assertFalse( entity.has_video_stream )
        self.assertEqual( result.updated_list, [ 'front_yard' ] )
        self.assertEqual( len( result.warning_list ), 1 )

    def test_sync_warns_while_live_stream_stays_unavailable(self):
        """The warning repeats on every sync, even with nothing to
        update, until the stream is restreamed."""
        self._set_upstream_cameras( [ 'front_yard' ], go2rtc_stream_names = [] )
        self.synchronizer._sync_impl( is_initial_connect = True )
        result = self.synchronizer._sync_impl( is_initial_connect = False )
        self.assertEqual( result.updated_list, [] )
        self.assertEqual( len( result.warning_list ), 1 )
        self.assertIn( 'front_yard', result.warning_list[ 0 ] )

    def test_sync_warns_when_full_size_stream_is_not_restreamed(self):
        config = { 'live': { 'streams': { 'Main': 'front_yard', 'Sub': 'front_yard_sub' } } }
        for go2rtc_stream_names, expected_warning_count in [
                ( [ 'front_yard', 'front_yard_sub' ], 0 ),
                ( [ 'front_yard_sub' ], 1 ),
        ]:
            with self.subTest( go2rtc_stream_names = go2rtc_stream_names ):
                self._set_upstream_cameras( [ ( 'front_yard', config ) ],
                                            go2rtc_stream_names = go2rtc_stream_names )
                result = self.synchronizer._sync_impl( is_initial_connect = False )
                self.assertEqual( len( result.warning_list ), expected_warning_count )
            continue

    def test_sync_uses_friendly_name_when_present(self):
        """Real Frigate carries a ``friendly_name`` on each camera's
        config for display; HI should prefer it over the snake_case
        camera key so the imported entity has a human-readable name."""
        self._set_upstream_cameras( [
            ( 'front_yard', { 'enabled': True, 'friendly_name': 'Front Yard' } ),
            ( 'back_door', { 'enabled': True } ),  # no friendly_name
        ])
        self.synchronizer._sync_impl( is_initial_connect = True )

        names_by_key = dict( Entity.objects.filter(
            integration_id = FrigateMetaData.integration_id,
        ).values_list( 'integration_name', 'name' ))
        self.assertEqual( names_by_key[ 'camera.front_yard' ], 'Front Yard' )
        # No friendly_name → falls back to the camera key.
        self.assertEqual( names_by_key[ 'camera.back_door' ], 'back_door' )

    def test_sync_creates_multiple_camera_entities(self):
        self._set_upstream_cameras( [ 'front_yard', 'back_door', 'driveway' ] )
        result = self.synchronizer._sync_impl( is_initial_connect = True )

        names = set( Entity.objects.filter(
            integration_id = FrigateMetaData.integration_id,
        ).values_list( 'name', flat = True ))
        self.assertEqual( names, { 'front_yard', 'back_door', 'driveway' } )
        self.assertEqual( set( result.created_list ), names )

        # Created entities flow through to the framework caller, which
        # builds placement_input via gateway.group_entities_for_placement.
        self.assertEqual( len( result.created_entities ), 3 )

    def test_sync_skips_event_definition_when_alarm_events_disabled(self):
        # Default in setUp is should_add_alarm_events=False.
        self._set_upstream_cameras( [ 'front_yard' ] )
        self.synchronizer._sync_impl( is_initial_connect = True )
        self.assertEqual(
            EventDefinition.objects.filter(
                integration_id = FrigateMetaData.integration_id,
            ).count(),
            0,
        )

    def test_sync_creates_event_definition_when_alarm_events_enabled(self):
        self.mock_manager.should_add_alarm_events = True
        self._set_upstream_cameras( [ 'front_yard' ] )
        self.synchronizer._sync_impl( is_initial_connect = True )

        event_definitions = list( EventDefinition.objects.filter(
            integration_id = FrigateMetaData.integration_id,
        ))
        self.assertEqual( len( event_definitions ), 1 )
        event_definition = event_definitions[0]
        self.assertEqual(
            event_definition.integration_name,
            'camera.object.event.front_yard',
        )
        # One clause on the OBJECT_PRESENCE sensor: person or car.
        clauses = list( event_definition.event_clauses.all() )
        self.assertEqual( len( clauses ), 1 )
        self.assertEqual( clauses[0].value_operator, EventClauseOperator.IN )
        self.assertEqual( clauses[0].in_value_members(), { 'object_person', 'object_car' } )
        self.assertEqual(
            clauses[0].entity_state.entity_state_type_str,
            str( EntityStateType.OBJECT_PRESENCE ),
        )

    def test_sync_is_idempotent_for_event_definitions(self):
        self.mock_manager.should_add_alarm_events = True
        self._set_upstream_cameras( [ 'front_yard' ] )
        self.synchronizer._sync_impl( is_initial_connect = True )
        self.synchronizer._sync_impl( is_initial_connect = False )
        # Second sync against the same upstream — no new event
        # definitions; existing entity's update path doesn't
        # re-create the definition.
        self.assertEqual(
            EventDefinition.objects.filter(
                integration_id = FrigateMetaData.integration_id,
            ).count(),
            1,
        )


class TestFrigateStreamRoleAttributeSync( _FrigateSyncTestBase ):
    """The sync records each camera's full-size and preview streams in
    its attributes, keeps them while their streams exist, and warns only
    when it writes a guess."""

    def _stream_names( self ):
        stream_roles = FrigateStreamRoleAttributes.read_stream_roles( entity = self._entity(), camera_name = 'front' )
        self.assertIsNotNone( stream_roles )
        return ( stream_roles.full_size_stream_name, stream_roles.preview_stream_name )

    def test_new_camera_gets_its_roles_and_warns_only_on_a_guess(self):
        for streams, expected_stream_names, expected_warning_names in [
                ( { 'Main': 'front_1', 'Sub': 'front_2' }, ( 'front_1', 'front_2' ), [] ),
                ( { 'Sub': 'front_2', 'Main': 'front_1' }, ( 'front_1', 'front_2' ), [] ),
                ( { 'B': 'front_b', 'A': 'front_a' }, ( 'front_b', 'front_a' ), [ 'front_b', 'front_a' ] ),
                ( { 'A': 'front_a' }, ( 'front_a', 'front_a' ), [] ),
        ]:
            with self.subTest( streams = streams ):
                Entity.objects.all().delete()
                result = self._sync_camera( streams )
                self.assertEqual( self._stream_names(), expected_stream_names )
                self.assertEqual( len( result.warning_list ), 1 if expected_warning_names else 0 )
                for stream_name in expected_warning_names:
                    self.assertIn( f"'{stream_name}'", result.warning_list[ 0 ] )
                    continue
            continue

    def test_guess_warns_only_when_written(self):
        streams = { 'B': 'front_b', 'A': 'front_a' }
        self._sync_camera( streams )
        result = self._sync_camera( streams )
        self.assertEqual( result.warning_list, [] )

    def test_user_choice_survives_resync_without_warning(self):
        streams = { 'Main': 'front', 'Sub': 'front_sub' }
        self._sync_camera( streams )
        self._set_attribute( 'Full-size stream', 'front_sub' )
        self._set_attribute( 'Preview stream', 'front' )
        result = self._sync_camera( streams )
        self.assertEqual( self._stream_names(), ( 'front_sub', 'front' ))
        self.assertEqual( result.warning_list, [] )

    def test_stream_gone_from_config_is_rechosen_with_warning(self):
        self._sync_camera( { 'Main': 'front', 'Sub': 'front_sub' } )
        result = self._sync_camera( { 'Main': 'front', 'Sub': 'front_low' } )
        self.assertEqual( self._stream_names(), ( 'front', 'front_low' ))
        self.assertEqual( len( result.warning_list ), 1 )
        self.assertIn( "'front_sub'", result.warning_list[ 0 ] )

    def test_rechosen_role_avoids_the_stream_the_other_role_kept(self):
        """A user's swap survives a rename: the rechosen role takes the
        new stream rather than duplicating the kept one, and a kept
        value is never reported as a guess."""
        for streams, renamed_streams, expected_stream_names in [
                ( { 'Main': 'front', 'Sub': 'front_sub' },
                  { 'Main': 'front', 'Sub': 'front_low' }, ( 'front_low', 'front' )),
                ( { 'A': 'front_a', 'B': 'front_b' },
                  { 'A': 'front_a', 'C': 'front_c' }, ( 'front_c', 'front_a' )),
        ]:
            with self.subTest( streams = streams ):
                Entity.objects.all().delete()
                stream_names = list( streams.values() )
                self._sync_camera( streams )
                self._set_attribute( 'Full-size stream', stream_names[ 1 ] )
                self._set_attribute( 'Preview stream', stream_names[ 0 ] )
                result = self._sync_camera( renamed_streams )
                self.assertEqual( self._stream_names(), expected_stream_names )
                self.assertEqual( len( result.warning_list ), 1, 'only the "no longer" warning' )
            continue

    def test_camera_gaining_a_stream_chooses_again(self):
        """A one-stream camera's values were no choice, so a second stream
        moves previews to it."""
        self._sync_camera( { 'Main': 'front' } )
        result = self._sync_camera( { 'Main': 'front', 'Sub': 'front_sub' } )
        self.assertEqual( self._stream_names(), ( 'front', 'front_sub' ))
        self.assertEqual( result.warning_list, [] )

    def test_blank_value_is_chosen_again_without_a_stale_warning(self):
        self._sync_camera( { 'Main': 'front', 'Sub': 'front_sub' } )
        self._set_attribute( 'Preview stream', '' )
        result = self._sync_camera( { 'Main': 'front', 'Sub': 'front_sub' } )
        self.assertEqual( self._stream_names(), ( 'front', 'front_sub' ))
        self.assertEqual( result.warning_list, [] )

    def test_restreaming_warning_follows_the_attributes(self):
        streams = { 'Main': 'front', 'Sub': 'front_sub' }
        self._sync_camera( streams )
        self._set_attribute( 'Full-size stream', 'front_sub' )
        self._set_attribute( 'Preview stream', 'front' )
        for go2rtc_stream_names, expected_warning_count in [
                ( [ 'front' ], 1 ),
                ( [ 'front_sub' ], 0 ),
        ]:
            with self.subTest( go2rtc_stream_names = go2rtc_stream_names ):
                result = self._sync_camera( streams, go2rtc_stream_names = go2rtc_stream_names )
                self.assertEqual( len( result.warning_list ), expected_warning_count )
                if expected_warning_count:
                    self.assertIn( "'front_sub', chosen for full-size views", result.warning_list[ 0 ] )
            continue

    def test_choices_follow_the_config(self):
        self._sync_camera( { 'Main': 'front', 'Sub': 'front_sub' } )
        self._sync_camera( { 'Main': 'front', 'Sub': 'front_sub', 'Wide': 'front_wide' } )
        attribute = self._entity().attributes.get( name = 'Preview stream' )
        self.assertEqual( json.loads( attribute.value_range_str ), [ 'front', 'front_sub', 'front_wide' ] )
        self.assertEqual( attribute.value, 'front_sub' )


class TestFrigateCheckNeedsSync( _FrigateSyncTestBase ):
    """An existing camera counts as changed exactly when a sync would
    update it; the sync then lists it as updated and leaves nothing
    changed."""

    MAIN_SUB = { 'Main': 'front', 'Sub': 'front_sub' }

    def _check( self ):
        return async_to_sync( self.synchronizer.check_needs_sync )()

    def _swap_roles( self ):
        self._set_attribute( 'Full-size stream', 'front_sub' )
        self._set_attribute( 'Preview stream', 'front' )

    def _clear_preview_value( self ):
        self._set_attribute( 'Preview stream', '' )

    def _delete_preview_attribute( self ):
        self._entity().attributes.get( name = 'Preview stream' ).delete()

    def test_camera_changed_when_a_sync_would_update_it(self):
        # The last two cases also change the choices, so they do not
        # isolate a branch of the check; they show the check and the
        # sync agree after a role is chosen again.
        for label, synced_streams, edit_hi, streams, go2rtc_stream_names, expected_changed in [
                ( 'in sync', self.MAIN_SUB, None, self.MAIN_SUB, None, False ),
                ( 'user choice kept', self.MAIN_SUB, self._swap_roles, self.MAIN_SUB, None, False ),
                ( 'restreaming change, live video still on',
                  self.MAIN_SUB, None, self.MAIN_SUB, [ 'front_sub' ], False ),
                ( 'live video turned off', self.MAIN_SUB, None, self.MAIN_SUB, [], True ),
                ( 'attribute missing', self.MAIN_SUB, self._delete_preview_attribute, self.MAIN_SUB, None, True ),
                ( 'value only: blank', self.MAIN_SUB, self._clear_preview_value, self.MAIN_SUB, None, True ),
                ( 'choices only', self.MAIN_SUB, None, dict( self.MAIN_SUB, Wide = 'front_wide' ), None, True ),
                ( 'agreement: chosen stream gone',
                  self.MAIN_SUB, None, { 'Main': 'front', 'Sub': 'front_low' }, None, True ),
                ( 'agreement: one stream became two', { 'Main': 'front' }, None, self.MAIN_SUB, None, True ),
        ]:
            with self.subTest( label ):
                Entity.objects.all().delete()
                self._sync_camera( synced_streams )
                if edit_hi:
                    edit_hi()
                self._set_upstream_camera( streams, go2rtc_stream_names = go2rtc_stream_names )

                delta = self._check()
                self.assertEqual( delta.needs_sync, expected_changed )
                self.assertEqual( len( delta.changed ), 1 if expected_changed else 0 )

                result = self.synchronizer._sync_impl( is_initial_connect = False )
                self.assertEqual( result.updated_list, [ 'front' ] if expected_changed else [] )
                self.assertFalse( self._check().needs_sync, 'nothing left after a sync' )
            continue

    def test_added_and_removed_cameras_are_not_changed(self):
        self._set_upstream_cameras( [ 'front', 'back' ] )
        self.synchronizer._sync_impl( is_initial_connect = False )
        self._set_upstream_cameras( [ 'front', 'side' ], go2rtc_stream_names = [] )

        delta = self._check()
        self.assertEqual( delta.added_count, 1 )
        self.assertEqual( delta.removed_count, 1 )
        self.assertEqual( delta.changed_count, 1, 'front only: its live video turned off' )
