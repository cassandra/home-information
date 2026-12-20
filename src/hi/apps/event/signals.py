"""
Keep EventManager's cached rules in step with the database.

EventManager caches the enabled EventDefinitions with their clauses and
actions. Rules change in more places than the rule editor: integration
syncs delete the rules of items they detach or remove, and deleting an
EntityState deletes the rules that use it (entity_state_removal.py).
Marking the cache stale on every save or delete of a rule model covers
all of these without each caller having to remember to.

The flag is set only after the transaction commits, so a rule check
running in another thread cannot reload the old rows and clear the flag
before the change is visible.
"""
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .event_manager import EventManager
from .models import AlarmAction, ControlAction, EventClause, EventDefinition


def _set_event_definition_reload_needed():
    EventManager().set_event_definition_reload_needed()
    return


@receiver( post_save, sender = EventDefinition )
@receiver( post_save, sender = EventClause )
@receiver( post_save, sender = AlarmAction )
@receiver( post_save, sender = ControlAction )
@receiver( post_delete, sender = EventDefinition )
@receiver( post_delete, sender = EventClause )
@receiver( post_delete, sender = AlarmAction )
@receiver( post_delete, sender = ControlAction )
def event_rule_model_changed( sender, instance, **kwargs ):
    transaction.on_commit( _set_event_definition_reload_needed )
    return
