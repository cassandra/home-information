from hi.apps.common.enums import LabeledEnum


class LocationViewType(LabeledEnum):
    """View-level intent for a LocationView. Drives what an entity tap
    offers: INFORMATION routes to the EntityEdit modal (entity
    details/config) even when the entity has states. In all other
    types, an entity with a simple control offers it in a popover, and
    other entities route to the EntityStatus modal. A long-press always
    routes to the EntityStatus modal. Per-entity state selection (visual
    primary, control target) is handled by the role-based orderings in
    ``hi.apps.entity.entity_state_role_order``."""

    DEFAULT     = ( 'Default'    , '' )
    SECURITY    = ( 'Security'   , '' )
    AUTOMATION  = ( 'Automation' , '' )
    INFORMATION = ( 'Information', '' )

    @property
    def offers_entity_control(self) -> bool:
        """Whether a tap on an entity with a simple control offers that
        control (and so whether such entities show the control cue).
        INFORMATION views reserve the tap for entity details."""
        return bool( self != LocationViewType.INFORMATION )


class SvgItemType(LabeledEnum):

    ICON         = ( 'Icon', '' )
    OPEN_PATH    = ( 'Open Path ', '' )
    CLOSED_PATH  = ( 'Closed Path ', '' )

    @property
    def is_icon(self):
        return bool( self == SvgItemType.ICON )

    @property
    def is_path(self):
        return bool( self in [ SvgItemType.OPEN_PATH, SvgItemType.CLOSED_PATH ] )

    @property
    def is_path_closed(self):
        return bool( self == SvgItemType.CLOSED_PATH )

    
class SvgStyleName(LabeledEnum):

    COLOR      = ( 'Color', '' )
    GREYSCALE  = ( 'Grey Scale ', '' )

    @property
    def svg_defs_template_name(self):
        return f'location/panes/svg_fill_patterns_{self}.html'

    @property
    def css_static_file_name(self):
        return f'css/svg-location-{self}.css'
