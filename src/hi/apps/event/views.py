from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from hi.apps.common.pagination import compute_pagination_from_queryset
from hi.apps.config.enums import ConfigPageType
from hi.apps.config.views import ConfigPageView

from hi.hi_async_view import HiModalView

from .enums import EventHistoryFilter
from .models import EventDefinition, EventHistory
from .view_helpers import EventHistoryViewHelper


class EventDefinitionsView( ConfigPageView ):

    @property
    def config_page_type(self) -> ConfigPageType:
        return ConfigPageType.EVENTS
    
    def get_main_template_name( self ) -> str:
        return 'event/panes/event_definitions.html'

    def get_main_template_context( self, request, *args, **kwargs ):
        event_definition_list = list(
            EventDefinition.objects.prefetch_related(
                'event_clauses',
                'event_clauses__entity_state',
                'alarm_actions',
                'control_actions',
            ).all().order_by( Lower('name') )
        )
        return {
            'event_definition_list': event_definition_list,
        }


class EventHistoryView( HiModalView ):

    EVENT_HISTORY_PAGE_SIZE = 25

    def get_template_name( self ) -> str:
        return 'event/modals/event_history.html'
    
    def get( self, request, *args, **kwargs ):

        # A filter in the URL is a new selection; otherwise, use the one
        # remembered in the session.
        filter_name = kwargs.get( 'filter_name' )
        if filter_name is not None:
            request.view_parameters.event_history_filter = EventHistoryFilter.from_name_or_default(
                filter_name )
            request.view_parameters.to_session( request )
        event_history_filter = request.view_parameters.event_history_filter

        # Paging links use the unfiltered URL; the filter comes from the session.
        base_url = reverse( 'event_history' )

        queryset = EventHistory.objects.select_related(
            'event_definition'
        ).prefetch_related(
            'event_definition__event_clauses__entity_state__entity'
        ).all()
        if event_history_filter.event_type is not None:
            queryset = queryset.filter(
                event_definition__event_type_str = str(event_history_filter.event_type) )
        pagination = compute_pagination_from_queryset( request = request,
                                                       queryset = queryset,
                                                       base_url = base_url,
                                                       page_size = self.EVENT_HISTORY_PAGE_SIZE,
                                                       async_urls = True )
        event_history_list = list(queryset[pagination.start_offset:pagination.end_offset + 1])

        # Enhance event history objects with computed fields for display and video integration
        EventHistoryViewHelper.enhance_event_history_list(event_history_list)

        # Add timezone-aware date context for template
        now = timezone.now()
        today = now.date()
        yesterday = today - timezone.timedelta(days=1)

        context = {
            'event_history_list': event_history_list,
            'event_history_filter': event_history_filter,
            'event_history_filter_list': list( EventHistoryFilter ),
            'pagination': pagination,
            'today': today,
            'yesterday': yesterday,
        }
        return self.modal_response( request, context )
