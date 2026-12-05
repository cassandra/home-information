from django.http import Http404
from django.views.generic import View

import hi.apps.common.antinode as antinode
from hi.apps.common.id_replace import ID_REPLACE_HASH_ATTR, id_replace_hash

from hi.constants import DIVID
from hi.hi_async_view import HiModalView

from .alert_display import AlertDisplayBuilder
from .alert_mixins import AlertMixin


class AlertAcknowledgeView( View, AlertMixin ):

    def post( self, request, *args, **kwargs ):
        alert_id = kwargs.get( 'alert_id' )
        alert_manager = self.alert_manager()
        try:
            alert_manager.acknowledge_alert( alert_id = alert_id )
        except KeyError:
            raise Http404( 'Unknown alert.' )

        # Same content and hash the status poll would deliver, so the
        # next poll leaves the banner alone.
        banner_id = DIVID['ALERT_BANNER_CONTENT']
        banner_html_str = alert_manager.get_status_id_replace_map( request = request )[banner_id]
        return antinode.response(
            replace_map = {
                banner_id: banner_html_str,
            },
            set_attributes_map = {
                banner_id: { ID_REPLACE_HASH_ATTR: id_replace_hash( banner_html_str ) },
            },
        )


class AlertDetailsView( HiModalView, AlertMixin ):

    def get_template_name( self ) -> str:
        return 'alert/modals/alert_details.html'

    def get( self, request, *args, **kwargs ):
        alert_id = kwargs.get( 'alert_id' )
        alert_manager = self.alert_manager()
        try:
            alert = alert_manager.get_alert( alert_id = alert_id )
        except KeyError:
            raise Http404( 'Unknown alert.' )

        context = {
            'alert': alert,
            'alert_display': AlertDisplayBuilder( alert = alert ).build(),
        }
        return self.modal_response( request, context )
        

