"""Tests for in-app viewing of external references: which references
``ExternalReferenceViewer`` reports as viewable and what it serves
for them, how ``ExternalReferenceContentView`` streams or rejects
them, and which open action the card renders."""
import logging
from unittest.mock import Mock, patch

from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from requests import ConnectionError as RequestsConnectionError
from requests import HTTPError

from hi.apps.common.file_viewer import FileViewerItem
from hi.apps.entity.enums import EntityType
from hi.apps.entity.models import Entity
from hi.constants import DIVID
from hi.integrations.exceptions import IntegrationAttributeError
from hi.integrations.models import EntityExternalReference
from hi.integrations.referencer.external_reference_viewer import (
    ExternalReferenceViewer,
    ViewableReference,
)
from hi.testing.view_test_base import ViewTestBase


logging.disable(logging.CRITICAL)

MANAGER_PATH = 'hi.integrations.referencer.external_reference_viewer.IntegrationManager'
VIEWABLE_PATH = 'hi.integrations.views.ExternalReferenceViewer.viewable'
CARD_VIEWER_ITEM_PATH = (
    'hi.integrations.templatetags.integration_tags.ExternalReferenceViewer.file_viewer_item'
)


def _make_entity_ref():
    entity = Entity.objects.create(
        name = 'Dishwasher',
        entity_type_str = str(EntityType.DISHWASHER),
    )
    return EntityExternalReference.objects.create(
        entity = entity,
        integration_id = 'ref',
        integration_name = 'doc-1',
        title = 'Manual',
        source_url = 'https://example.com/doc-1',
        mime_type = 'image/heic',
    )


def _integration_data(is_enabled = True, referencer = None):
    integration_data = Mock()
    integration_data.is_enabled = is_enabled
    integration_data.integration_gateway.get_external_referencer.return_value = referencer
    return integration_data


def _referencer(viewer_mime_type = 'image/jpeg'):
    referencer = Mock()
    referencer.viewer_mime_type.return_value = viewer_mime_type
    return referencer


class TestExternalReferenceViewer(TestCase):

    def setUp(self):
        self.reference = _make_entity_ref()

    @patch(MANAGER_PATH)
    def test_unknown_integration_is_not_viewable(self, mock_manager):
        mock_manager.return_value.get_integration_data.side_effect = KeyError('ref')
        self.assertIsNone(ExternalReferenceViewer.viewable(self.reference))

    @patch(MANAGER_PATH)
    def test_disabled_integration_is_not_viewable(self, mock_manager):
        mock_manager.return_value.get_integration_data.return_value = _integration_data(
            is_enabled = False, referencer = _referencer(),
        )
        self.assertIsNone(ExternalReferenceViewer.viewable(self.reference))

    @patch(MANAGER_PATH)
    def test_integration_without_referencer_is_not_viewable(self, mock_manager):
        mock_manager.return_value.get_integration_data.return_value = _integration_data(
            referencer = None,
        )
        self.assertIsNone(ExternalReferenceViewer.viewable(self.reference))

    @patch(MANAGER_PATH)
    def test_reference_without_rendition_is_not_viewable(self, mock_manager):
        mock_manager.return_value.get_integration_data.return_value = _integration_data(
            referencer = _referencer(viewer_mime_type = None),
        )
        self.assertIsNone(ExternalReferenceViewer.viewable(self.reference))
        self.assertIsNone(ExternalReferenceViewer.file_viewer_item(self.reference, 'entity'))

    @patch(MANAGER_PATH)
    def test_viewable_reference_item_uses_content_proxy_and_rendition_type(self, mock_manager):
        mock_manager.return_value.get_integration_data.return_value = _integration_data(
            referencer = _referencer(viewer_mime_type = 'image/jpeg'),
        )
        item = ExternalReferenceViewer.file_viewer_item(self.reference, 'entity')

        self.assertEqual(item.url, reverse(
            'external_reference_content',
            kwargs = {'owner_type': 'entity', 'reference_id': self.reference.id},
        ))
        # The rendition's type, not the stored original's (image/heic).
        self.assertEqual(item.mime_type, 'image/jpeg')
        self.assertEqual(item.title, 'Manual')


class TestServedContentType(TestCase):

    def test_served_content_type_by_declared_and_upstream_type(self):
        cases = [
            # (declared, upstream, served)
            ('image/jpeg', 'image/webp', 'image/webp'),
            ('application/pdf', 'application/pdf', 'application/pdf'),
            ('image/jpeg', None, 'image/jpeg'),
            # Upstream sent another kind of file than declared.
            ('application/pdf',
             'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
             None),
            ('image/png', 'text/html', None),
            # Text is always served as plain text.
            ('text/plain', 'text/plain; charset=utf-8', 'text/plain'),
            ('text/html', 'text/html', 'text/plain'),
            ('application/xml', 'application/xml', 'text/plain'),
            # Video formats: browser-playable video types pass through;
            # untranscoded formats like QuickTime do not match declared kind.
            ('video/mp4', 'video/mp4', 'video/mp4'),
            ('video/mp4', 'video/webm', 'video/webm'),
            ('video/mp4', 'video/mp4; codecs="avc1.42E01E"', 'video/mp4; codecs="avc1.42E01E"'),
            ('video/mp4', 'video/quicktime', None),
            ('video/mp4', 'text/html', None),
        ]
        for declared, upstream, served in cases:
            with self.subTest(declared = declared, upstream = upstream):
                self.assertEqual(
                    ExternalReferenceViewer.served_content_type(
                        declared_mime_type = declared,
                        upstream_mime_type = upstream,
                    ),
                    served,
                )


class TestExternalReferenceContentView(ViewTestBase):

    def setUp(self):
        super().setUp()
        self.reference = _make_entity_ref()
        self.referencer = Mock()

    def _url(self, owner_type = 'entity', reference_id = None):
        return reverse(
            'external_reference_content',
            kwargs = {
                'owner_type': owner_type,
                'reference_id': reference_id or self.reference.id,
            },
        )

    def _viewable(self, mime_type = 'image/jpeg'):
        return ViewableReference(referencer = self.referencer, mime_type = mime_type)

    @staticmethod
    def _upstream(chunks = (b'ab', b'cd'), headers = None, status_code = 200):
        upstream = Mock()
        upstream.status_code = status_code
        upstream.headers = headers if headers is not None else {
            'Content-Type': 'image/webp',
            'Content-Length': '4',
        }
        upstream.iter_content.return_value = iter(chunks)
        return upstream

    @staticmethod
    def _http_error(status, headers = None):
        response = Mock()
        response.status_code = status
        response.headers = headers or {}
        return HTTPError(str(status), response = response)

    def test_unknown_owner_type_returns_404(self):
        response = self.client.get(self._url(owner_type = 'bogus'))
        self.assertEqual(response.status_code, 404)

    def test_missing_reference_returns_404(self):
        response = self.client.get(self._url(reference_id = 999999))
        self.assertEqual(response.status_code, 404)

    def test_head_is_not_allowed(self):
        response = self.client.head(self._url())
        self.assertEqual(response.status_code, 405)

    @patch(VIEWABLE_PATH, return_value = None)
    def test_not_viewable_returns_404(self, _mock_viewable):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @patch(VIEWABLE_PATH)
    def test_streams_upstream_body_with_headers_and_script_blocking_policy(self, mock_viewable):
        mock_viewable.return_value = self._viewable()
        upstream = self._upstream()
        self.referencer.open_viewer_content.return_value = upstream

        response = self.client.get(self._url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'abcd')
        self.assertEqual(response['Content-Type'], 'image/webp')
        self.assertEqual(response['Content-Length'], '4')
        self.assertEqual(response['Content-Security-Policy'], "script-src 'none'")

    @patch(VIEWABLE_PATH)
    def test_closing_response_before_reading_releases_upstream(self, mock_viewable):
        mock_viewable.return_value = self._viewable()
        upstream = self._upstream()
        self.referencer.open_viewer_content.return_value = upstream

        response = self.client.get(self._url())
        response.close()

        upstream.close.assert_called_once()

    @patch(VIEWABLE_PATH)
    def test_missing_upstream_headers_fall_back_to_declared_type(self, mock_viewable):
        mock_viewable.return_value = self._viewable(mime_type = 'image/jpeg')
        self.referencer.open_viewer_content.return_value = self._upstream(headers = {})

        response = self.client.get(self._url())

        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertFalse(response.has_header('Content-Length'))

    @patch(VIEWABLE_PATH)
    def test_upstream_kind_mismatch_returns_502_and_releases_upstream(self, mock_viewable):
        mock_viewable.return_value = self._viewable(mime_type = 'application/pdf')
        upstream = self._upstream(headers = {'Content-Type': 'application/msword'})
        self.referencer.open_viewer_content.return_value = upstream

        response = self.client.get(self._url())

        self.assertEqual(response.status_code, 502)
        upstream.close.assert_called_once()

    @patch(VIEWABLE_PATH)
    def test_unconfigured_integration_returns_404(self, mock_viewable):
        mock_viewable.return_value = self._viewable()
        self.referencer.open_viewer_content.side_effect = IntegrationAttributeError('missing key')
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @patch(VIEWABLE_PATH)
    def test_upstream_404_returns_404(self, mock_viewable):
        mock_viewable.return_value = self._viewable()
        self.referencer.open_viewer_content.side_effect = self._http_error(404)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @patch(VIEWABLE_PATH)
    def test_upstream_http_error_returns_502(self, mock_viewable):
        mock_viewable.return_value = self._viewable()
        self.referencer.open_viewer_content.side_effect = self._http_error(401)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 502)

    @patch(VIEWABLE_PATH)
    def test_upstream_unreachable_returns_502(self, mock_viewable):
        mock_viewable.return_value = self._viewable()
        self.referencer.open_viewer_content.side_effect = RequestsConnectionError('refused')
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 502)

    @patch(VIEWABLE_PATH)
    def test_forwards_range_header_and_streams_partial_content(self, mock_viewable):
        mock_viewable.return_value = self._viewable(mime_type = 'video/mp4')
        upstream = self._upstream(
            chunks = (b'ab',),
            headers = {
                'Content-Type': 'video/mp4',
                'Content-Length': '2',
                'Content-Range': 'bytes 0-1/4',
                'Accept-Ranges': 'bytes',
            },
            status_code = 206,
        )
        self.referencer.open_viewer_content.return_value = upstream

        response = self.client.get(self._url(), HTTP_RANGE = 'bytes=0-1')

        self.referencer.open_viewer_content.assert_called_once_with(
            self.reference,
            range_header = 'bytes=0-1',
        )
        self.assertEqual(response.status_code, 206)
        self.assertEqual(b''.join(response.streaming_content), b'ab')
        self.assertEqual(response['Content-Type'], 'video/mp4')
        self.assertEqual(response['Content-Length'], '2')
        self.assertEqual(response['Content-Range'], 'bytes 0-1/4')
        self.assertEqual(response['Accept-Ranges'], 'bytes')
        self.assertEqual(response['Content-Security-Policy'], "script-src 'none'")

    @patch(VIEWABLE_PATH)
    def test_200_passes_accept_ranges_and_none_range_header(self, mock_viewable):
        mock_viewable.return_value = self._viewable(mime_type = 'video/mp4')
        upstream = self._upstream(
            headers = {
                'Content-Type': 'video/mp4',
                'Content-Length': '4',
                'Accept-Ranges': 'bytes',
            },
            status_code = 200,
        )
        self.referencer.open_viewer_content.return_value = upstream

        response = self.client.get(self._url())

        self.referencer.open_viewer_content.assert_called_once_with(
            self.reference,
            range_header = None,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Accept-Ranges'], 'bytes')
        self.assertFalse(response.has_header('Content-Range'))

    @patch(VIEWABLE_PATH)
    def test_upstream_416_returns_416_with_content_range(self, mock_viewable):
        mock_viewable.return_value = self._viewable(mime_type = 'video/mp4')
        self.referencer.open_viewer_content.side_effect = self._http_error(
            416,
            headers = {'Content-Range': 'bytes */100'},
        )

        response = self.client.get(self._url(), HTTP_RANGE = 'bytes=200-300')

        self.assertEqual(response.status_code, 416)
        self.assertEqual(response['Content-Range'], 'bytes */100')
        self.assertEqual(response['Content-Security-Policy'], "script-src 'none'")


class TestExternalReferenceCardOpenAction(TestCase):
    """The thumbnail opens the in-app viewer (on any device) when the
    reference is viewable; otherwise it opens the upstream page, which
    needs browser navigation."""

    def setUp(self):
        self.reference = _make_entity_ref()

    def _render_thumbnail(self):
        # The thumbnail precedes the info block; the logo deep link in
        # the info block always needs browser navigation.
        html = render_to_string(
            'integrations/panes/external_reference_card.html',
            {'reference': self.reference, 'owner_type': 'entity', 'DIVID': DIVID},
        )
        return html.split('attr-v2-file-info', 1)[0]

    @patch(CARD_VIEWER_ITEM_PATH)
    def test_viewable_reference_opens_viewer_without_browser_nav(self, mock_item):
        mock_item.return_value = FileViewerItem(url = '/content/1/', mime_type = 'image/jpeg')
        html = self._render_thumbnail()

        self.assertIn(f'{DIVID["FILE_VIEWER_URL_ATTR"]}="/content/1/"', html)
        self.assertNotIn(DIVID['EXT_REF_SOURCE_URL_ATTR'], html)
        self.assertNotIn(DIVID['DEVICE_REQUIRES_ATTR'], html)

    @patch(CARD_VIEWER_ITEM_PATH, return_value = None)
    def test_unviewable_reference_opens_upstream_with_browser_nav(self, _mock_item):
        html = self._render_thumbnail()

        self.assertNotIn(DIVID['FILE_VIEWER_URL_ATTR'], html)
        self.assertIn(
            f'{DIVID["EXT_REF_SOURCE_URL_ATTR"]}="{self.reference.source_url}"', html,
        )
        self.assertIn(f'{DIVID["DEVICE_REQUIRES_ATTR"]}="browser_nav"', html)
