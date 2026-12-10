import logging

from django.middleware.csrf import get_token
from django.template import Context, Template

from hi.apps.common.id_replace import id_replace_hash
from hi.testing.base_test_case import BaseTestCase

logging.disable(logging.CRITICAL)


class TestIdReplaceHash(BaseTestCase):

    FORM_TEMPLATE = Template(
        '<form method="post">{% csrf_token %}<button>{{ label }}</button></form>'
    )

    def _render_form( self, request, label : str ) -> str:
        return self.FORM_TEMPLATE.render( Context({
            'csrf_token': get_token( request ),
            'label': label,
        }))

    def test_ignores_csrf_token_masking(self):
        request = self.create_hi_request()
        first_html_str = self._render_form( request, 'Acknowledge' )
        second_html_str = self._render_form( request, 'Acknowledge' )

        # Django masks the token differently on every render.
        self.assertNotEqual( first_html_str, second_html_str )
        self.assertEqual( id_replace_hash( first_html_str ), id_replace_hash( second_html_str ))
        return

    def test_detects_content_changes_around_csrf_token(self):
        request = self.create_hi_request()
        self.assertNotEqual(
            id_replace_hash( self._render_form( request, 'Acknowledge' )),
            id_replace_hash( self._render_form( request, 'View' )),
        )
        return
