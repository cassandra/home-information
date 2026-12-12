import logging
import threading

from django.db import transaction
from django.utils import timezone

from hi.apps.alert.enums import AlarmLevel
from hi.apps.entity.models import Entity, EntityState
from hi.apps.security.enums import SecurityLevel
from hi.apps.sense.transient_models import SensorResponse
from hi.integrations.transient_models import IntegrationKey
from hi.testing.base_test_case import BaseTestCase

from hi.apps.event.event_manager import EventManager
from hi.apps.event.models import AlarmAction, EventClause, EventDefinition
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
    """Issue #487: rule changes made outside the rule editor views (admin,
    shell, direct model edits) must mark the cached rules stale after commit
    both in-process and across processes via the shared cache version."""

    def setUp( self ):
        super().setUp()
        EventManager._instance = None
        self.manager = EventManager()
        return

    def assert_marks_reload_needed( self, change ):
        with self.manager._event_definitions_lock:
            self.manager._event_definition_reload_needed = False
        with self.captureOnCommitCallbacks( execute = True ):
            change()
        self.assertTrue( self.manager._event_definition_reload_needed )
        return

    def test_event_definition_save_and_delete( self ):
        event_definition, _ = self.create_rule()

        def disable():
            event_definition.enabled = False
            event_definition.save()

        self.assert_marks_reload_needed( disable )
        self.assert_marks_reload_needed( event_definition.delete )
        return

    def test_event_clause_save_and_delete( self ):
        event_definition, _ = self.create_rule()
        event_clause = event_definition.event_clauses.first()

        def change_value():
            event_clause.value = 'closed'
            event_clause.save()

        self.assert_marks_reload_needed( change_value )
        self.assert_marks_reload_needed( event_clause.delete )
        return

    def test_alarm_action_save_and_delete( self ):
        event_definition, _ = self.create_rule()

        holder = {}

        def create_action():
            holder['action'] = AlarmAction.objects.create(
                event_definition = event_definition,
                security_level_str = str( SecurityLevel.HIGH ),
                alarm_level_str = str( AlarmLevel.WARNING ),
                alarm_lifetime_secs = 600,
            )

        self.assert_marks_reload_needed( create_action )
        self.assert_marks_reload_needed( lambda: holder['action'].delete() )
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

    def test_deleted_rule_is_gone_after_next_check( self ):
        event_definition, _ = self.create_rule()
        self.manager.reload()
        self.assertIn( event_definition.id,
                       [ ed.id for ed in self.manager._event_definitions ] )

        with self.captureOnCommitCallbacks( execute = True ):
            event_definition.delete()
        self.manager._get_new_events()

        self.assertEqual( [], self.manager._event_definitions )
        return

    def test_external_cache_version_bump_triggers_reload( self ):
        event_definition, _ = self.create_rule()
        self.manager.reload()
        self.assertIn( event_definition.id,
                       [ ed.id for ed in self.manager._event_definitions ] )

        # Simulate another process (e.g. manage.py shell or another worker)
        # updating the DB and bumping the shared Redis version without running
        # this process's post_save/post_delete flag.
        EventDefinition.objects.filter( id = event_definition.id ).update( enabled = False )
        EventManager.bump_event_definition_cache_version()
        self.assertFalse( self.manager._event_definition_reload_needed )

        self.manager._get_new_events()

        self.assertEqual( [], self.manager._event_definitions )
        return

    def test_concurrent_reload_and_invalidation_across_threads( self ):
        self.create_rule()
        self.manager.reload()
        errors = []

        # Only the test thread holds the in-memory SQLite write transaction,
        # so the background thread invalidates via lock + Redis while the main
        # thread runs _get_new_events() concurrently.
        def invalidate_loop():
            try:
                for _ in range( 25 ):
                    EventManager.bump_event_definition_cache_version()
                    self.manager.set_event_definition_reload_needed()
            except Exception as exc:  # pragma: no cover
                errors.append( exc )

        t = threading.Thread( target = invalidate_loop )
        t.start()
        for _ in range( 25 ):
            self.manager._get_new_events()
        t.join( timeout = 5 )

        self.assertEqual( [], errors )
        # A final invalidation after the background thread finishes must reload.
        self.manager.set_event_definition_reload_needed()
        self.assertTrue( self.manager._event_definition_reload_needed )
        self.manager._get_new_events()
        self.assertFalse( self.manager._event_definition_reload_needed )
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
