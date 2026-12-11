from unittest.mock import patch

from django.test import SimpleTestCase

from hi.apps.console.templatetags import video_tags
from hi.apps.entity.enums import VideoQuality


class TestToVideoQuality( SimpleTestCase ):

    def test_known_names(self):
        for video_quality_name, expected in [
                ( 'full', VideoQuality.FULL ),
                ( 'reduced', VideoQuality.REDUCED ),
        ]:
            with self.subTest( video_quality_name = video_quality_name ):
                self.assertEqual( video_tags.to_video_quality( video_quality_name ), expected )
            continue

    def test_no_name_is_full_without_warning(self):
        """An omitted tag argument or an unset template variable."""
        for video_quality_name in [ None, '' ]:
            with self.subTest( video_quality_name = video_quality_name ):
                with patch.object( video_tags.logger, 'warning' ) as mock_warning:
                    self.assertEqual( video_tags.to_video_quality( video_quality_name ),
                                      VideoQuality.FULL )
                mock_warning.assert_not_called()
            continue

    def test_unknown_name_is_full_with_warning(self):
        for video_quality_name in [ 'Reduced', 'low' ]:
            with self.subTest( video_quality_name = video_quality_name ):
                with patch.object( video_tags.logger, 'warning' ) as mock_warning:
                    self.assertEqual( video_tags.to_video_quality( video_quality_name ),
                                      VideoQuality.FULL )
                mock_warning.assert_called_once()
            continue
