import logging

from django.db import transaction
from django.utils import timezone

from hi.apps.entity.models import Entity, EntityState
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.event_definition_operations import EventDefinitionOperations
from hi.integrations.transient_models import IntegrationKey
from hi.testing.base_test_case import BaseTestCase

from hi.apps.event.event_manager import EventManager
from hi.apps.event.models import EventClause, EventDefinition
from hi.apps.event.transient_models import EntityStateTransition

logging.disable(logging.CRITICAL)


class RuleTestMixin:

    def create_rule( self ):
        entity = Entity.objects.create( name = 'Door', entity_type_str = 'DOOR' )
        entity_state = EntityState.objects.create(
            entity = entity,
            entity_state_type_str = 'OPEN_CLOSE',
        )
        event_definition = EventDefinition.objects.create(
            name = 'Door opened',
            event_type_str = 'SECURITY',
            event_window_secs = 60,
            dedupe_window_secs = 300,
            integration_id = 'test_id',
            integration_name = 'test_integration',
        )
        EventClause.objects.create(
            event_definition = event_definition,
            entity_state = entity_state,
            value = 'open',
        )
        return event_definition, entity_state

    def add_transition( self, manager, entity_state, value ):
        sensor_response = SensorResponse(
            integration_key = IntegrationKey(
                integration_id = 'test_integration',
                integration_name = 'test_sensor',
            ),
            value = value,
            timestamp = timezone.now(),
            detail_attrs = {},
        )
        manager._recent_transitions.append( EntityStateTransition(
            entity_state = entity_state,
            latest_sensor_response = sensor_response,
            previous_value = 'closed',
        ))
        return


class TestRuleChangesMarkReloadNeeded( RuleTestMixin, BaseTestCase ):
    """Issue #487: rule changes made outside the rule editor views must
    mark the cached rules stale, and only after the change commits."""

    def setUp( self ):
        super().setUp()
        EventManager._instance = None
        self.manager = EventManager()
        self.manager._recent_transitions.clear()
        return

    def test_uncommitted_change_does_not_mark_reload_before_commit( self ):
        event_definition, _ = self.create_rule()
        self.manager.reload()
        self.assertFalse( self.manager._event_definition_reload_needed )

        with self.captureOnCommitCallbacks( execute = True ):
            with transaction.atomic():
                event_definition.enabled = False
                event_definition.save()
                # Before the outer commit runs, another thread must not see
                # the flag and cache uncommitted DB rows.
                self.assertFalse( self.manager._event_definition_reload_needed )

        self.assertTrue( self.manager._event_definition_reload_needed )
        return

    def test_integration_detach_removes_rule_from_cache( self ):
        """The path behind #487: an integration sync that detaches an item
        deletes its integration-owned rules without calling into the
        EventManager. The deleted rule must neither stay cached nor fire
        on an unrelated sensor change."""
        camera = Entity.objects.create(
            name = 'Camera',
            entity_type_str = 'CAMERA',
            integration_id = 'test_integration',
            integration_name = 'camera.1',
        )
        movement_state = EntityState.objects.create(
            entity = camera,
            entity_state_type_str = 'MOVEMENT',
        )
        camera_rule = EventDefinition.objects.create(
            name = 'Camera motion',
            event_type_str = 'SECURITY',
            event_window_secs = 60,
            dedupe_window_secs = 300,
            integration_id = 'test_integration',
            integration_name = 'camera.1.motion',
        )
        EventClause.objects.create(
            event_definition = camera_rule,
            entity_state = movement_state,
            value = 'active',
        )
        _, door_state = self.create_rule()
        self.manager.reload()

        with self.captureOnCommitCallbacks( execute = True ):
            with transaction.atomic():
                EventDefinitionOperations.delete_for_entity( camera )

        # Does not match the door rule, so nothing should fire.
        self.add_transition( self.manager, door_state, 'closed' )
        new_event_list = self.manager._get_new_events()

        self.assertEqual( [], new_event_list )
        self.assertNotIn( camera_rule.id,
                          [ ed.id for ed in self.manager._event_definitions ] )
        return


class TestStaleRuleDoesNotMatch( RuleTestMixin, BaseTestCase ):
    """Issue #487: a cached rule whose clauses are gone from the database
    must not match. Previously the prefetched clauses made exists() true
    while the fresh clause query returned nothing, so the all-clauses-match
    loop never ran and the rule fired on any check."""

    def setUp( self ):
        super().setUp()
        EventManager._instance = None
        self.manager = EventManager()
        self.manager._recent_transitions.clear()
        return

    def test_cached_rule_with_deleted_clauses_does_not_fire( self ):
        event_definition, entity_state = self.create_rule()
        self.manager.reload()
        cached_definition = self.manager._event_definitions[0]

        # Clauses vanish from the database (as when the rule is deleted)
        # while the cached, prefetched definition is still held.
        EventClause.objects.filter( event_definition = event_definition ).delete()
        self.add_transition( self.manager, entity_state, 'closed' )

        self.assertFalse( self.manager._create_event_if_detected( cached_definition ))
        return

    def test_live_rule_still_fires( self ):
        _, entity_state = self.create_rule()
        self.manager.reload()
        cached_definition = self.manager._event_definitions[0]
        self.add_transition( self.manager, entity_state, 'open' )

        event = self.manager._create_event_if_detected( cached_definition )

        self.assertTrue( event )
        self.assertEqual( 1, len( event.sensor_response_list ))
        return
