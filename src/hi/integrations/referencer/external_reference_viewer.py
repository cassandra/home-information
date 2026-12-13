"""
In-app viewing of attached external references.

A reference opens in the file viewer when its integration is enabled
and its referencer offers a viewable rendition for it
(``IntegrationExternalReferencer.viewer_mime_type``). The browser
fetches that rendition from HI's content proxy
(``ExternalReferenceContentView``), never from the upstream, which
needs the server-side credentials. The card render and the proxy
both go through this module so they agree on which references are
viewable.
"""
from typing import Optional

from django.urls import reverse

from hi.apps.common.file_viewer import FileViewerItem
from hi.integrations.integration_manager import IntegrationManager

from .integration_referencer import IntegrationExternalReferencer


class ExternalReferenceViewer:

    CONTENT_URL_NAME = 'external_reference_content'

    @classmethod
    def viewable_referencer( cls, reference ) -> Optional[IntegrationExternalReferencer]:
        """The referencer that serves the reference's viewable
        rendition, or None when the reference cannot be viewed in
        the app (integration unknown, disabled, without a referencer,
        or no viewable rendition)."""
        try:
            integration_data = IntegrationManager().get_integration_data(
                integration_id = reference.integration_id,
            )
        except KeyError:
            return None
        if not integration_data.is_enabled:
            return None
        referencer = integration_data.integration_gateway.get_external_referencer()
        if referencer is None or referencer.viewer_mime_type( reference ) is None:
            return None
        return referencer

    @classmethod
    def file_viewer_item( cls, reference, owner_type : str ) -> Optional[FileViewerItem]:
        """The reference's viewable rendition for the in-app file
        viewer, or None when it has none. ``owner_type`` is the
        content route's owner segment ('entity' or 'location')."""
        referencer = cls.viewable_referencer( reference )
        if referencer is None:
            return None
        return FileViewerItem(
            url = reverse(
                cls.CONTENT_URL_NAME,
                kwargs = {
                    'owner_type': owner_type,
                    'reference_id': reference.id,
                },
            ),
            mime_type = referencer.viewer_mime_type( reference ),
            title = reference.title,
        )
