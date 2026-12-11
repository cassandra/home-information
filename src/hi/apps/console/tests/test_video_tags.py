from django.test import SimpleTestCase

from hi.apps.console.templatetags import video_tags
from hi.apps.entity.enums import VideoQuality


class TestToVideoQuality( SimpleTestCase ):

    def test_passes_quality_through(self):
        for video_quality in VideoQuality:
            with self.subTest( video_quality = video_quality ):
                self.assertEqual( video_tags.to_video_quality( video_quality ), video_quality )
            continue

    def test_unset_is_full(self):
        """An omitted tag argument, or a template variable that is not set."""
        for video_quality in [ None, '' ]:
            with self.subTest( video_quality = video_quality ):
                self.assertEqual( video_tags.to_video_quality( video_quality ), VideoQuality.FULL )
            continue
