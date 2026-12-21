import logging

from hi.apps.common.svg_models import SvgControlCue, SvgViewBox
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestSvgControlCue(BaseTestCase):
    """The plate and badge are proportional to the icon, so they scale
    with it, and an area's badge matches an icon's of the same size."""

    def test_plate_surrounds_icon_with_padding_on_every_side(self):
        icon_box = SvgViewBox( x = 0, y = 0, width = 64, height = 32 )
        plate = SvgControlCue.plate_for_icon( icon_box )

        padding = 64 * SvgControlCue.PLATE_PADDING_FRACTION
        self.assertAlmostEqual( plate.x, -padding )
        self.assertAlmostEqual( plate.y, -padding )
        self.assertAlmostEqual( plate.width, 64 + 2 * padding )
        self.assertAlmostEqual( plate.height, 32 + 2 * padding )

    def test_icon_badge_sits_beyond_lower_right_corner(self):
        icon_box = SvgViewBox( x = 0, y = 0, width = 64, height = 64 )
        badge = SvgControlCue.badge_for_icon( icon_box )

        self.assertGreater( badge.center_x, icon_box.max_x )
        self.assertGreater( badge.center_y, icon_box.max_y )
        self.assertAlmostEqual( badge.x, badge.center_x - badge.radius )
        self.assertAlmostEqual( badge.size, 2 * badge.radius )

    def test_cue_scales_with_icon_size(self):
        small = SvgViewBox( x = 0, y = 0, width = 32, height = 32 )
        large = SvgViewBox( x = 0, y = 0, width = 64, height = 64 )

        self.assertAlmostEqual( SvgControlCue.badge_for_icon( large ).radius,
                                2 * SvgControlCue.badge_for_icon( small ).radius )
        self.assertAlmostEqual( SvgControlCue.plate_for_icon( large ).corner_radius,
                                2 * SvgControlCue.plate_for_icon( small ).corner_radius )

    def test_badge_at_matches_icon_badge_of_same_size(self):
        icon_box = SvgViewBox( x = 0, y = 0, width = 48, height = 48 )
        icon_badge = SvgControlCue.badge_for_icon( icon_box )
        area_badge = SvgControlCue.badge_at( center_x = 5, center_y = 7, icon_size = 48 )

        self.assertAlmostEqual( area_badge.radius, icon_badge.radius )
        self.assertEqual(( area_badge.center_x, area_badge.center_y ), ( 5, 7 ))
