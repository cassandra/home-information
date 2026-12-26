from typing import Dict
import urllib.parse

from django.core.exceptions import BadRequest
from django.http import Http404, HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.urls import reverse

import hi.apps.common.antinode as antinode
from hi.apps.control.transient_models import SimpleControl
from hi.apps.entity.models import Entity
from hi.apps.location.location_manager import LocationManager
from hi.apps.location.models import Location, LocationView
from hi.apps.monitor.display_data import EntityStateDisplayData
from hi.apps.monitor.status_display_manager import StatusDisplayManager
from hi.hi_async_view import HiSideView


class LocationViewMixin:

    LOCATION_VIEW_TEMPLATE_NAME = 'location/panes/location_view.html'

    # Query params that override a LocationView's stored geometry with the
    # pan/zoom the user explored (see LocationViewView).
    SVG_VIEW_BOX_PARAM_NAME = 'svg_view_box'
    SVG_ROTATE_PARAM_NAME = 'svg_rotate'

    def url_without_geometry_override( self, url : str ) -> str:
        """ The given URL's path and query, minus the geometry override
        params, so loading it shows the stored geometry. """
        parsed_url = urllib.parse.urlparse( url )
        query_params = urllib.parse.parse_qs( parsed_url.query, keep_blank_values = True )
        query_params.pop( self.SVG_VIEW_BOX_PARAM_NAME, None )
        query_params.pop( self.SVG_ROTATE_PARAM_NAME, None )
        return urllib.parse.urlunparse((
            '',
            '',
            parsed_url.path,
            parsed_url.params,
            urllib.parse.urlencode( query_params, doseq = True ),
            parsed_url.fragment,
        ))

    def get_location( self, request, *args, **kwargs ) -> Location:
        """ Assumes there is a required location_id in kwargs """
        try:
            location_id = int( kwargs.get( 'location_id' ))
        except (TypeError, ValueError):
            raise BadRequest( 'Invalid location id.' )
        try:
            return LocationManager().get_location(
                request = request,
                location_id = location_id,
            )
        except Location.DoesNotExist:
            raise Http404( request )
 
    def get_location_view( self, request, *args, **kwargs ) -> LocationView:
        """ Assumes there is a required location_view_id in kwargs """
        try:
            location_view_id = int( kwargs.get( 'location_view_id' ))
        except (TypeError, ValueError):
            raise BadRequest( 'Invalid location_view id.' )
        try:
            return LocationManager().get_location_view(
                request = request,
                location_view_id = location_view_id,
            )
        except LocationView.DoesNotExist:
            raise Http404( request )

    def redirect_to_location_edit_side_view( self, location : Location ) -> HttpResponse:
        """ Redirect to home with the location edit sidebar loaded alongside. """
        side_url = reverse( 'location_edit_mode', kwargs={ 'location_id': location.id } )
        redirect_url = (
            reverse( 'home' )
            + '?' + urllib.parse.urlencode({ HiSideView.SIDE_URL_PARAM_NAME: side_url })
        )
        return antinode.redirect_response( redirect_url )

    def get_entity_svg_update_response( self, entity : Entity ) -> HttpResponse:
        """ For updating a single entity in the location view via antinode response """
        return antinode.response(
            set_attributes_map = self.get_entity_svg_set_attributes_map( entity = entity ),
        )

    ENTITY_CONTROL_POPOVER_ID = 'hi-entity-control-popover'

    def entity_control_popover_response( self,
                                         request             : HttpRequest,
                                         entity              : Entity,
                                         simple_control      : SimpleControl,
                                         is_done             : bool                            = False,
                                         error_message       : str                             = None,
                                         set_attributes_map  : Dict[ str, Dict[ str, str ]]    = None,
                                         ) -> HttpResponse:
        """ Shows the entity's control popover beside its item in the
        location view: offering the action, confirming it was done
        (``is_done``), or reporting why it failed (``error_message``).
        Any ``set_attributes_map`` updates the page in the same response. """
        popover_html = render_to_string(
            'location/panes/entity_control_popover.html',
            {
                'entity': entity,
                'simple_control': simple_control,
                'is_done': is_done,
                'error_message': error_message,
                'popover_id': self.ENTITY_CONTROL_POPOVER_ID,
            },
            request = request,
        )
        return antinode.response(
            insert_map = { self.ENTITY_CONTROL_POPOVER_ID: popover_html },
            set_attributes_map = set_attributes_map,
        )

    def get_entity_svg_set_attributes_map( self, entity : Entity ) -> Dict[ str, Dict[ str, str ]]:
        """ Attribute updates that show an entity's current status on its
        location view items, for an antinode ``set_attributes_map``. """
        entity_status_data = StatusDisplayManager().get_entity_status_data(
            entity = entity,
        )
        set_attributes_map = dict()
        for entity_state_status_data in entity_status_data.entity_state_status_data_list:
            status_display_data = EntityStateDisplayData(
                entity_state_status_data = entity_state_status_data,
            )
            attribute_dict = status_display_data.attribute_dict
            if not attribute_dict:
                continue
            state_id = status_display_data.entity_state.id
            # Mirror the polling-refresh dispatch contract documented
            # in ``entity_state_status.js``: elements opt into the
            # ``data-status`` hint (icon wrappers; see
            # ``location/panes/svg_icon_item.html``) for status-only
            # updates, or ``data-svg-style`` (path elements; see
            # ``location/panes/svg_path_item_*.html``) for the full
            # presentation attribute set. Icon wrappers get only the
            # ``status`` attribute so the parent <g>'s ``fill`` /
            # ``fill-opacity`` / ``stroke`` don't cascade into child
            # paths that depend on browser-default ``fill: black`` or
            # on full opacity. Path elements live on the element
            # being styled, so the full attribute set is the right
            # payload there.
            icon_selector = f'[data-state-id="{state_id}"][data-status]'
            path_selector = f'[data-state-id="{state_id}"][data-svg-style]'
            if 'status' in attribute_dict:
                set_attributes_map[ icon_selector ] = {
                    'status': attribute_dict[ 'status' ],
                }
            set_attributes_map[ path_selector ] = attribute_dict
            continue
        return set_attributes_map
        
