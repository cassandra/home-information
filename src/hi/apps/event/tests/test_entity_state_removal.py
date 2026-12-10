import logging

from django.test import TestCase

from hi.apps.entity.models import Entity, EntityState
from hi.apps.event.models import EventClause, EventDefinition

logging.disable(logging.CRITICAL)


class TestEventRuleStateRemoval(TestCase):
    """A rule that uses a deleted state is deleted whole, instead of
    silently losing that clause and firing more broadly than written."""

    def _make_state(self, entity, name):
        return EntityState.objects.create(entity=entity, entity_state_type_str='MOVEMENT', name=name)

    def _make_rule(self, name, *entity_states):
        event_definition = EventDefinition.objects.create(
            name=name,
            event_type_str='SECURITY',
            event_window_secs=60,
            dedupe_window_secs=300,
        )
        for entity_state in entity_states:
            EventClause.objects.create(event_definition=event_definition, entity_state=entity_state, value='active')
            continue
        return event_definition

    def _make_fixture(self):
        hall = Entity.objects.create(name='Hall', entity_type_str='MOTION_SENSOR')
        motion = self._make_state(hall, 'Hall Motion')
        door = self._make_state(Entity.objects.create(name='Door', entity_type_str='OPEN_CLOSE_SENSOR'), 'Door Open')
        both_rule = self._make_rule('motion and door', motion, door)
        door_rule = self._make_rule('door only', door)
        return hall, motion, door, both_rule, door_rule

    def _exists(self, event_definition):
        return EventDefinition.objects.filter(id=event_definition.id).exists()

    def test_deleting_a_state_deletes_rules_using_it(self):
        for label, delete in (
                ('one state', lambda hall, motion: motion.delete()),
                ('state queryset', lambda hall, motion: EntityState.objects.filter(id=motion.id).delete()),
                ('its item', lambda hall, motion: hall.delete()),
        ):
            with self.subTest(label):
                hall, motion, door, both_rule, door_rule = self._make_fixture()
                delete(hall, motion)
                self.assertFalse(self._exists(both_rule))
                self.assertTrue(self._exists(door_rule))
            continue

    def test_deleting_a_clause_keeps_the_rule(self):
        hall, motion, door, both_rule, door_rule = self._make_fixture()

        EventClause.objects.filter(event_definition=both_rule, entity_state=motion).delete()

        self.assertTrue(self._exists(both_rule))
        self.assertEqual(list(both_rule.event_clauses.values_list('entity_state_id', flat=True)), [door.id])
