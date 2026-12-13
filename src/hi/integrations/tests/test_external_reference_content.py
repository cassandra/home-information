"""Tests for in-app viewing of external references: which references
``ExternalReferenceViewer`` reports as viewable, and how
``ExternalReferenceContentView`` streams or rejects them."""
import logging
from unittest.mock import Mock, patch

from django.test import TestCase
from django.urls import reverse
from requests import ConnectionError as RequestsConnectionError
from requests import HTTPError

from hi.apps.entity.enums import EntityType
from hi.apps.entity.models import Entity
from hi.integrations.exceptions import IntegrationAttributeError
from hi.integrations.models import EntityExternalReference
from hi.integrations.referencer.external_reference_viewer import ExternalReferenceViewer
from hi.testing.view_test_base import ViewTestBase


logging.disable(logging.CRITICAL)

MANAGER_PATH = 'hi.integrations.referencer.external_reference_viewer.IntegrationManager'
VIEWABLE_REFERENCER_PATH = (
    'hi.integrations.views.ExternalReferenceViewer.viewable_referencer'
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
        self.assertIsNone(ExternalReferenceViewer.viewable_referencer(self.reference))

    @patch(MANAGER_PATH)
    def test_disabled_integration_is_not_viewable(self, mock_manager):
        mock_manager.return_value.get_integration_data.return_value = _integration_data(
            is_enabled = False, referencer = _referencer(),
        )
        self.assertIsNone(ExternalReferenceViewer.viewable_referencer(self.reference))

    @patch(MANAGER_PATH)
    def test_integration_without_referencer_is_not_viewable(self, mock_manager):
        mock_manager.return_value.get_integration_data.return_value = _integration_data(
            referencer = None,
        )
        self.assertIsNone(ExternalReferenceViewer.viewable_referencer(self.reference))

    @patch(MANAGER_PATH)
    def test_reference_without_rendition_is_not_viewable(self, mock_manager):
        mock_manager.return_value.get_integration_data.return_value = _integration_data(
            referencer = _referencer(viewer_mime_type = None),
        )
        self.assertIsNone(ExternalReferenceViewer.viewable_referencer(self.reference))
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


class TestExternalReferenceContentView(ViewTestBase):

    def setUp(self):
        super().setUp()
        self.reference = _make_entity_ref()

    def _url(self, owner_type = 'entity', reference_id = None):
        return reverse(
            'external_reference_content',
            kwargs = {
                'owner_type': owner_type,
                'reference_id': reference_id or self.reference.id,
            },
        )

    @staticmethod
    def _upstream(chunks = (b'ab', b'cd'), headers = None):
        upstream = Mock()
        upstream.headers = headers if headers is not None else {
            'Content-Type': 'image/webp',
            'Content-Length': '4',
        }
        upstream.iter_content.return_value = iter(chunks)
        return upstream

    @staticmethod
    def _http_error(status):
        response = Mock()
        response.status_code = status
        return HTTPError(str(status), response = response)

    def test_unknown_owner_type_returns_404(self):
        response = self.client.get(self._url(owner_type = 'bogus'))
        self.assertEqual(response.status_code, 404)

    def test_missing_reference_returns_404(self):
        response = self.client.get(self._url(reference_id = 999999))
        self.assertEqual(response.status_code, 404)

    @patch(VIEWABLE_REFERENCER_PATH, return_value = None)
    def test_not_viewable_returns_404(self, _mock_viewable):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @patch(VIEWABLE_REFERENCER_PATH)
    def test_streams_upstream_body_and_headers_then_closes(self, mock_viewable):
        upstream = self._upstream()
        mock_viewable.return_value.open_viewer_content.return_value = upstream

        response = self.client.get(self._url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'abcd')
        self.assertEqual(response['Content-Type'], 'image/webp')
        self.assertEqual(response['Content-Length'], '4')
        upstream.close.assert_called_once()

    @patch(VIEWABLE_REFERENCER_PATH)
    def test_missing_upstream_content_type_falls_back_to_rendition_type(self, mock_viewable):
        referencer = mock_viewable.return_value
        referencer.open_viewer_content.return_value = self._upstream(headers = {})
        referencer.viewer_mime_type.return_value = 'image/jpeg'

        response = self.client.get(self._url())

        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertFalse(response.has_header('Content-Length'))

    @patch(VIEWABLE_REFERENCER_PATH)
    def test_unconfigured_integration_returns_404(self, mock_viewable):
        mock_viewable.return_value.open_viewer_content.side_effect = (
            IntegrationAttributeError('missing key')
        )
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @patch(VIEWABLE_REFERENCER_PATH)
    def test_upstream_404_returns_404(self, mock_viewable):
        mock_viewable.return_value.open_viewer_content.side_effect = self._http_error(404)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 404)

    @patch(VIEWABLE_REFERENCER_PATH)
    def test_upstream_http_error_returns_502(self, mock_viewable):
        mock_viewable.return_value.open_viewer_content.side_effect = self._http_error(401)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 502)

    @patch(VIEWABLE_REFERENCER_PATH)
    def test_upstream_unreachable_returns_502(self, mock_viewable):
        mock_viewable.return_value.open_viewer_content.side_effect = (
            RequestsConnectionError('refused')
        )
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 502)
