from django.urls import reverse

from hi.apps.console.view_url_utils import ViewUrlUtils
from hi.testing.base_test_case import BaseTestCase


class TestViewUrlUtils( BaseTestCase ):

    def test_one_entity_uses_single_stream_view( self ):
        self.assertEqual( ViewUrlUtils.get_live_view_url( [ 7 ] ),
                          reverse( 'console_entity_video', kwargs = { 'entity_id': 7 } ) )

    def test_two_entities_use_multi_stream_view( self ):
        self.assertEqual( ViewUrlUtils.get_live_view_url( [ 7, 3 ] ),
                          reverse( 'console_entity_video_multi', kwargs = { 'entity_ids': [ 7, 3 ] } ) )

    def test_no_entities_is_an_error( self ):
        with self.assertRaises( ValueError ):
            ViewUrlUtils.get_live_view_url( [] )
