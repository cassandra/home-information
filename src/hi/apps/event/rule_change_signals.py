"""
Keep EventManager's cached rules in step with the database.

EventManager caches enabled EventDefinitions (with their clauses and
actions). Rule editor views call reload() themselves, while any other path
(Django admin, shell, management commands, direct edits to EventClause,
AlarmAction, or ControlAction) previously left the cache stale.

To work safely with concurrent request threads and across separate processes
(e.g., management commands or multi-worker deployments), invalidation is
deferred until ``transaction.on_commit`` and updates both the in-process
reload flag (under ``_event_definitions_lock``) and a shared Redis version
token via ``SafeCacheClient``.
"""
from django.db import transaction
from django.db.models.signals import post_delete, post_save

from .event_manager import EventManager
from .models import AlarmAction, ControlAction, EventClause, EventDefinition

RULE_MODELS = ( EventDefinition, EventClause, AlarmAction, ControlAction )


def _invalidate_event_definition_cache():
    EventManager.bump_event_definition_cache_version()
    EventManager().set_event_definition_reload_needed()
    return


def rule_changed( sender, **kwargs ):
    transaction.on_commit( _invalidate_event_definition_cache )
    return


for rule_model in RULE_MODELS:
    post_save.connect( rule_changed, sender = rule_model,
                       dispatch_uid = f'event_rule_saved_{rule_model.__name__}' )
    post_delete.connect( rule_changed, sender = rule_model,
                         dispatch_uid = f'event_rule_deleted_{rule_model.__name__}' )
