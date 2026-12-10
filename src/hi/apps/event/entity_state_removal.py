"""
What happens to rules (EventDefinitions) when an EntityState they use
is deleted.

A state is deleted when its item is deleted, when an integration sync
finds its upstream state gone, or when an integration is removed. The
database would cascade the delete to the rule's clause on that state
only, silently turning the rule into one the user never wrote. This
module owns that decision instead. Deleting a clause in the rule
editor deletes no state and is not affected: that is an edit the user
made on purpose.
"""
import logging

from django.db.models.signals import pre_delete
from django.dispatch import receiver

from hi.apps.entity.models import EntityState

from .event_manager import EventManager
from .models import EventDefinition

logger = logging.getLogger(__name__)


class EventRuleStateRemoval:

    @classmethod
    def remove_rules_using_entity_state( cls, entity_state : EntityState ) -> int:
        """
        Delete every rule, whoever owns it, with a clause on this
        EntityState. Returns how many were deleted.

        A rule fires only when all its clauses match, so dropping one
        clause would always make it fire more broadly than written
        (e.g., "motion AND door open" becoming just "motion"). Should
        rules ever combine clauses with OR, dropping the clause would
        instead be the right outcome for such a rule, and this is the
        place to make that distinction.
        """
        event_definition_ids = list(
            EventDefinition.objects.filter(
                event_clauses__entity_state_id = entity_state.id,
            ).values_list( 'id', flat = True ).distinct()
        )
        if not event_definition_ids:
            return 0
        # Lookup-then-delete: ``queryset.delete()`` on a ``.distinct()``
        # queryset across a joined relation is not reliable.
        EventDefinition.objects.filter( id__in = event_definition_ids ).delete()
        logger.debug( f'Removed {len( event_definition_ids )} rules using deleted state {entity_state}' )
        EventManager().set_event_definition_reload_needed()
        return len( event_definition_ids )


@receiver( pre_delete, sender = EntityState )
def entity_state_pre_delete( sender, instance, **kwargs ):
    """Runs for every way a state is deleted, including the cascade
    from deleting its item; see the module docstring."""
    EventRuleStateRemoval.remove_rules_using_entity_state( instance )
    return
