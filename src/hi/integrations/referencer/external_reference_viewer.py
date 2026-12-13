"""
In-app viewing of attached external references.

A reference opens in the file viewer when its integration is enabled
and its referencer offers a viewable rendition for it
(``IntegrationExternalReferencer.viewer_mime_type``). The browser
fetches that rendition from HI's content proxy
(``ExternalReferenceContentView``), never from the upstream, which
needs the server-side credentials. The card render and the proxy
both go through this module so they agree on which references are
viewable and what is served for them.
"""
from dataclasses import dataclass
from typing import Optional

from django.urls import reverse

from hi.apps.common.file_viewer import FileViewerItem, FileViewerKind
from hi.integrations.integration_manager import IntegrationManager

from .integration_referencer import IntegrationExternalReferencer


@dataclass( frozen = True )
class ViewableReference:
    """A reference's viewable rendition: the referencer that serves
    it and the MIME type the referencer declares for it."""
    referencer  : IntegrationExternalReferencer
    mime_type   : str


class ExternalReferenceViewer:

    CONTENT_URL_NAME = 'external_reference_content'

    # Text is served as plain text whatever the upstream calls it, so
    # a browser opening it as a page (the viewer's "Open in new tab")
    # never renders upstream HTML or XML on HI's origin.
    TEXT_CONTENT_TYPE = 'text/plain'

    @classmethod
    def viewable( cls, reference ) -> Optional[ViewableReference]:
        """The reference's viewable rendition, or None when it cannot
        be viewed in the app (integration unknown, disabled, without
        a referencer, or no viewable rendition)."""
        try:
            integration_data = IntegrationManager().get_integration_data(
                integration_id = reference.integration_id,
            )
        except KeyError:
            return None
        if not integration_data.is_enabled:
            return None
        referencer = integration_data.integration_gateway.get_external_referencer()
        if referencer is None:
            return None
        mime_type = referencer.viewer_mime_type( reference )
        if mime_type is None:
            return None
        return ViewableReference( referencer = referencer, mime_type = mime_type )

    @classmethod
    def file_viewer_item( cls, reference, owner_type : str ) -> Optional[FileViewerItem]:
        """The reference's viewable rendition for the in-app file
        viewer, or None when it has none. ``owner_type`` is the
        content route's owner segment ('entity' or 'location')."""
        viewable = cls.viewable( reference )
        if viewable is None:
            return None
        return FileViewerItem(
            url = reverse(
                cls.CONTENT_URL_NAME,
                kwargs = {
                    'owner_type': owner_type,
                    'reference_id': reference.id,
                },
            ),
            mime_type = viewable.mime_type,
            title = reference.title,
        )

    @classmethod
    def served_content_type(
            cls,
            declared_mime_type : str,
            upstream_mime_type : Optional[str],
    ) -> Optional[str]:
        """The Content-Type to serve for upstream bytes, or None when
        the upstream sent a different kind of file than the referencer
        declared (e.g. paperless returning a document's original when
        it has no archived PDF). Serving only the declared kind keeps
        the viewer's presentation honest and keeps upstream content
        from choosing a type that a browser would run as a page."""
        declared_kind = FileViewerKind.from_mime_type( declared_mime_type )
        upstream_mime_type = upstream_mime_type or declared_mime_type
        if FileViewerKind.from_mime_type( upstream_mime_type ) != declared_kind:
            return None
        if declared_kind == FileViewerKind.TEXT:
            return cls.TEXT_CONTENT_TYPE
        return upstream_mime_type
