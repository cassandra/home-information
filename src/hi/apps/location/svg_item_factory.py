from hi.apps.common.singleton import Singleton
from hi.apps.location.path_geometry import PathGeometry
from hi.apps.location.position_geometry import PositionGeometry
from hi.apps.common.svg_models import (
    SvgControlCue,
    SvgIconItem,
    SvgPathItem,
    SvgStatusStyle,
    SvgViewBox,
)
from hi.apps.collection.models import Collection
from hi.apps.entity.models import Entity

from hi.hi_styles import CollectionStyle, EntityStyle, ItemStyle

from .enums import SvgItemType
from .models import (
    LocationItemModelMixin,
    LocationItemPositionModel,
    LocationItemPathModel,
    LocationView,
)


class SvgItemFactory( Singleton ):

    NEW_PATH_RADIUS_PERCENT = 5.0  # Preferrable if this matches Javascript new path sizing.

    def __init_singleton__(self):
        return

    def get_display_only_svg_icon_item( self, entity : Entity ) -> SvgIconItem:
        template_name = EntityStyle.get_svg_icon_template_name( entity_type = entity.entity_type )
        svg_view_box = EntityStyle.get_svg_icon_viewbox( entity_type = entity.entity_type )
        
        return SvgIconItem(
            html_id = None,
            state_id = None,
            status_value = None,
            position_x = None,
            position_y = None,
            rotate = None,
            scale = None ,
            template_name = template_name,
            bounding_box = svg_view_box,
        )
    
    def create_svg_icon_item( self,
                              item              : LocationItemModelMixin,
                              position          : LocationItemPositionModel,
                              state_id          : int                        = None,
                              svg_status_style  : SvgStatusStyle              = None,
                              has_control       : bool                        = False ) -> SvgIconItem:
        """ ``has_control`` adds the control cue (plate and badge). """
        if not svg_status_style:
            svg_status_style = ItemStyle.get_default_svg_icon_status_style()

        if isinstance( item, Entity ):
            template_name = EntityStyle.get_svg_icon_template_name( entity_type = item.entity_type )
            viewbox = EntityStyle.get_svg_icon_viewbox( entity_type = item.entity_type )
        else:
            template_name = ItemStyle.get_default_svg_icon_template_name()
            viewbox = ItemStyle.get_default_svg_icon_viewbox()

        bounding_box = SvgViewBox( x = 0,
                                   y = 0,
                                   width = viewbox.width,
                                   height = viewbox.height )
        return SvgIconItem(
            html_id = item.html_id,
            state_id = state_id,
            status_value = svg_status_style.status_value,
            position_x = float( position.svg_x ),
            position_y = float( position.svg_y ),
            rotate = float( position.svg_rotate ),
            scale = float( position.svg_scale ),
            template_name = template_name,
            bounding_box = bounding_box,
            control_plate = SvgControlCue.plate_for_icon( bounding_box ) if has_control else None,
            control_badge = SvgControlCue.badge_for_icon( bounding_box ) if has_control else None,
        )

    def create_svg_path_item( self,
                              item              : LocationItemModelMixin,
                              path              : LocationItemPathModel,
                              state_id          : int                        = None,
                              svg_status_style  : SvgStatusStyle              = None,
                              control_icon_size : float                       = None ) -> SvgPathItem:
        """ A ``control_icon_size`` adds the control badge, sized to match
        the badge of an icon of that size. It starts at the path's
        approximate center; the client moves it to a point on the line
        or inside the area, which the server cannot compute. """
        if not svg_status_style:
            if isinstance( item, Entity ):
                svg_status_style = EntityStyle.get_svg_path_status_style( item.entity_type )
            elif isinstance( item, Collection ):
                svg_status_style = CollectionStyle.get_svg_path_status_style( item.collection_type )
            if not svg_status_style:
                svg_status_style = ItemStyle.get_default_svg_path_status_style()

        return SvgPathItem(
            html_id = item.html_id,
            state_id = state_id,
            svg_path = path.svg_path,
            stroke_color = svg_status_style.stroke_color,
            stroke_width = svg_status_style.stroke_width,
            stroke_dasharray = svg_status_style.stroke_dasharray,
            fill_color = svg_status_style.fill_color,
            fill_opacity = svg_status_style.fill_opacity,
            control_badge = self._get_path_control_badge(
                svg_path = path.svg_path,
                control_icon_size = control_icon_size,
            ),
        )

    def _get_path_control_badge( self, svg_path : str, control_icon_size : float ):
        if not control_icon_size:
            return None
        center_x, center_y = PositionGeometry.path_center( svg_path )
        if center_x is None:
            return None
        return SvgControlCue.badge_at(
            center_x = center_x,
            center_y = center_y,
            icon_size = control_icon_size,
        )

    def get_svg_item_type( self, obj ) -> SvgItemType:
        if isinstance( obj, Entity ):
            entity_type = obj.entity_type

            if entity_type.requires_open_path():
                return SvgItemType.OPEN_PATH

            if entity_type.requires_closed_path():
                return SvgItemType.CLOSED_PATH
                
            return SvgItemType.ICON
        
        elif isinstance( obj, Collection ):
            # Future colection types could leverage other SVG item types
            return SvgItemType.CLOSED_PATH
            
        else:
            return SvgItemType.ICON
        
    def get_default_entity_svg_path_str( self,
                                         entity         : Entity,
                                         location_view  : LocationView,
                                         is_path_closed : bool           ) -> str:
        return PathGeometry.create_default_path_string(
            view_box=location_view.svg_view_box,
            is_path_closed=is_path_closed,
            entity_type=entity.entity_type,
        )
    
    def get_default_collection_svg_path_str( self,
                                             collection      : Collection,
                                             location_view   : LocationView,
                                             is_path_closed  : bool           ) -> str:
        # Use unified PathGeometry approach for collections
        return PathGeometry.create_default_path_string(
            view_box=location_view.svg_view_box,
            is_path_closed=is_path_closed,
            collection_type=collection.collection_type,
        )

    
