from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional
                
from django.core.exceptions import ValidationError
from django.db import models


@dataclass
class SvgRadius:
    x       : float
    y       : float


@dataclass
class SvgViewBox:
    x       : float
    y       : float
    width   : float
    height  : float
    
    def __post_init__(self):
        self._max_x = self.x + self.width
        self._max_y = self.y + self.height
        return
        
    def __str__(self):
        return f'{self.x} {self.y} {self.width} {self.height}'
    
    @property
    def min_x(self):
        return self.x
    
    @property
    def min_y(self):
        return self.y
    
    @property
    def max_x(self):
        return self._max_x
    
    @property
    def max_y(self):
        return self._max_y
    
    @property
    def center_x(self):
        return self.x + ( self.width / 2.0 )
    
    @property
    def center_y(self):
        return self.y + ( self.height / 2.0 )
    
    @staticmethod
    def from_attribute_value( value : str ):
        components = value.split(' ')
        if len(components) != 4:
            raise ValueError( f'Invalid viewBox value "{value}".' )
        return SvgViewBox(
            x = float(components[0]),
            y = float(components[1]),
            width = float(components[2]),
            height = float(components[3]),
        )

    def to_dict(self):
        return {
            'x': self.x,
            'y': self.y,
            'width': self.width,
            'height': self.height,
        }


@dataclass
class SvgControlPlate:
    """Raised plate drawn behind an icon that offers a control, in the
    icon's own (pre-transform) coordinates."""
    x              : float
    y              : float
    width          : float
    height         : float
    corner_radius  : float


@dataclass
class SvgControlBadge:
    """Badge marking an item that offers a control. Drawn as a square
    ``<use>`` of the shared badge symbol, so it has a position and a size
    rather than its own shapes."""
    center_x  : float
    center_y  : float
    radius    : float

    @property
    def x(self):
        return self.center_x - self.radius

    @property
    def y(self):
        return self.center_y - self.radius

    @property
    def size(self):
        return 2.0 * self.radius


class SvgControlCue:
    """Proportions of the control cue (plate and badge), relative to an
    icon's size: the larger of its width and height. Keeping every
    dimension proportional makes the plate and badge scale with the icon,
    and gives an area's badge the same size as a given icon's."""

    PLATE_PADDING_FRACTION        = 0.13
    PLATE_CORNER_RADIUS_FRACTION  = 0.14
    BADGE_RADIUS_FRACTION         = 0.17
    BADGE_OFFSET_FRACTION         = 0.08  # Beyond the icon's corner, toward the plate's

    @classmethod
    def icon_size( cls, bounding_box : SvgViewBox ) -> float:
        return max( bounding_box.width, bounding_box.height )

    @classmethod
    def plate_for_icon( cls, bounding_box : SvgViewBox ) -> SvgControlPlate:
        size = cls.icon_size( bounding_box )
        padding = size * cls.PLATE_PADDING_FRACTION
        return SvgControlPlate(
            x = bounding_box.x - padding,
            y = bounding_box.y - padding,
            width = bounding_box.width + ( 2.0 * padding ),
            height = bounding_box.height + ( 2.0 * padding ),
            corner_radius = size * cls.PLATE_CORNER_RADIUS_FRACTION,
        )

    @classmethod
    def badge_for_icon( cls, bounding_box : SvgViewBox ) -> SvgControlBadge:
        """At the plate's lower-right corner."""
        size = cls.icon_size( bounding_box )
        offset = size * cls.BADGE_OFFSET_FRACTION
        return cls.badge_at(
            center_x = bounding_box.max_x + offset,
            center_y = bounding_box.max_y + offset,
            icon_size = size,
        )

    @classmethod
    def badge_at( cls, center_x : float, center_y : float, icon_size : float ) -> SvgControlBadge:
        """A badge the size of one on an icon of ``icon_size``."""
        return SvgControlBadge(
            center_x = center_x,
            center_y = center_y,
            radius = icon_size * cls.BADGE_RADIUS_FRACTION,
        )


@dataclass
class SvgIconItem:
    """
    Encapsulates an iten to be inserted in a base SVG file as an icon.  The
    icon is defined as a sequence of drawing commands stored in a template
    file.  The shape that the icon drawing commands define can be
    transformed to scale, roate and change its position as provided.

    The template contains SVG drawing commands for the icon.  It should not
    contain the <svg> tag as this template will be inserted as part of
    the base location SVG. This file can be one or more SVG drawing
    commands.  A <g> tag will be automatically provided to wrap the
    content os this since that <g> wrapper also need to define the SVG
    transformations needed to properly position, scale and rotate the
    icon. For entities with states, this should also use the "hi-state"
    attribute in order to adjust its appearance (via CSS) based on its 
    state.

    The bounding box or extents of the SVG drawing commands, is needed
    in order to properly position, rotate and scale the icon.  We need to
    be able to compute the center, since the adjustable icon location is
    defining the center point of the icon.

    The SVG Transformations needed to move, scale and rotate SVG
    fragments are tricky and inconsistent.
    
      - Scaling changes the coordinate system.
      - Translation does not dirrectly move the item, but insteadmodifies
        the coordinate systems zero point.
      - Scaling has to be accounted for in the translation cooridinates.
      - Translation does not affect the rotate center point.
      - Scaling does not affect the rotate center point
      - Thus, though the transformation order matters, things that
        come before can impact things that come after.
      - Scaling does not always have to be taken into account.
    """
    
    html_id        : str
    state_id       : Optional[ int ]
    status_value   : str
    template_name  : str
    bounding_box   : SvgViewBox
    position_x     : float
    position_y     : float
    rotate         : float
    scale          : float
    control_plate  : Optional[ SvgControlPlate ]  = None
    control_badge  : Optional[ SvgControlBadge ]  = None

    @property
    def has_control(self):
        return bool( self.control_badge )

    @property
    def transform_str(self):
        return f'scale( {self.scale} ) translate( {self.translate_x} {self.translate_y} ) rotate( {self.rotate} {self.bounds_center_x} {self.bounds_center_y} )'
    
    @property
    def bounds_center_x(self):
        return self.bounding_box.x + ( self.bounding_box.width / 2.0 )

    @property
    def bounds_center_y(self):
        return self.bounding_box.y + ( self.bounding_box.height / 2.0 )

    @property
    def translate_x(self):
        """ Translation needed to put the item's center at the SVG position x. """
        if self.scale < 0.000001:
            return 0
        return ( self.position_x / self.scale ) - self.bounds_center_x

    @property
    def translate_y(self):
        """ Translation needed to put the item's center at the SVG posiiton y. """
        if self.scale < 0.000001:
            return 0
        return ( self.position_y / self.scale ) - self.bounds_center_y


@dataclass
class SvgPathItem:
    """
    Encapsulates an item to be inserted in a base SVG file as a path.  A
    path item is a sequence of drawing commands defined in 'svg_path'.
    """

    html_id           : str
    state_id          : Optional[ int ]
    svg_path          : str
    stroke_color      : str
    stroke_width      : float
    stroke_dasharray  : List[ int ]
    fill_color        : str
    fill_opacity      : float
    control_badge     : Optional[ SvgControlBadge ]  = None

    @property
    def has_control(self):
        return bool( self.control_badge )

    @property
    def is_closed(self):
        return bool( self.svg_path and ( self.svg_path[-1].lower() == 'z' ))

    @property
    def stroke_dasharray_value(self):
        return ",".join([ str(x) for x in self.stroke_dasharray ])
    
    
class SvgDecimalField( models.DecimalField ):
    """
    Custom model field for SVG-related decimal values to fix precision and
    round higher precision values.
    """

    def __init__( self, *args, **kwargs ):
        # Set default precision values for SVG fields (can be customized)
        kwargs['max_digits'] = 11
        kwargs['decimal_places'] = 6
        super().__init__( *args, **kwargs )

    def to_python(self, value):
        return self._round_value( value )

    def get_prep_value( self, value ):
        value = super().get_prep_value(value)
        return self._round_value( value )

    def _round_value( self, value ):
        if value is None:
            return value
        try:
            value = Decimal( value )
        except ( TypeError, ValueError ):
            raise ValidationError( f'Invalid decimal value: {value}.')
        
        precision_str = f'1.{"0" * self.decimal_places}'
        precision = Decimal( precision_str )
        return value.quantize( precision, rounding = ROUND_HALF_UP )

    
@dataclass
class SvgStatusStyle:
    
    status_value      : str
    stroke_color      : str
    stroke_width      : float
    stroke_dasharray  : List[ int ]
    fill_color        : str
    fill_opacity      : float
    
    def to_dict(self):
        result = {
            'status': self.status_value,
            'stroke': self.stroke_color,
            'stroke-width': self.stroke_width,
            'fill': self.fill_color,
            'fill-opacity': self.fill_opacity,
        }
        if self.stroke_dasharray:
            result['stroke-dasharray'] = ','.join([ str(x) for x in self.stroke_dasharray ])
        return result


@dataclass
class SvgItemPositionBounds:

    # Canonical scale clamps for auto-placed/edited SVG items. These are
    # placement policy, not per-Location data - both Location.svg_position_bounds
    # and the placement scale heuristic reference them so the values stay in
    # one place.
    DEFAULT_MIN_SCALE = 0.1
    DEFAULT_MAX_SCALE = 25.0

    min_x      : float
    min_y      : float
    max_x      : float
    max_y      : float
    min_scale  : float
    max_scale  : float

    
    
