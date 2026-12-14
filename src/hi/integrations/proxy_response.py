"""Shared HTTP response helpers for integration file proxies."""
from typing import Optional

from django.http import HttpResponse, HttpResponseBase

DEFAULT_MIME_TYPE = 'application/octet-stream'
SANDBOX_CSP = 'sandbox'


def proxied_file_csp( mime_type: Optional[str] = None ) -> Optional[str]:
    """Return the Content-Security-Policy value for a proxied upstream file.

    Returns ``'sandbox'`` so active content (HTML, SVG) opened directly in a
    browser tab cannot execute scripts in the application's origin. Returns
    ``None`` for ``application/pdf`` because Chromium's built-in PDF viewer
    refuses to render sandboxed responses.
    """
    base_mime = ( mime_type or '' ).split( ';', 1 )[0].strip().lower()
    if base_mime == 'application/pdf':
        return None
    return SANDBOX_CSP


def apply_proxied_file_csp(
    response: HttpResponseBase,
    mime_type: Optional[str] = None,
) -> HttpResponseBase:
    """Attach the shared proxied-file CSP header to a response when applicable."""
    csp = proxied_file_csp( mime_type )
    if csp is not None:
        response['Content-Security-Policy'] = csp
    return response


def proxied_file_response(
    content: bytes,
    mime_type: Optional[str] = None,
) -> HttpResponse:
    """Build an HttpResponse for buffered upstream files with shared CSP rules.

    Django's SecurityMiddleware already adds ``X-Content-Type-Options: nosniff``
    to every app response, so this helper only applies Content-Security-Policy.
    """
    effective_mime = ( mime_type or '' ).strip() or DEFAULT_MIME_TYPE
    response = HttpResponse( content = content, content_type = effective_mime )
    apply_proxied_file_csp( response, effective_mime )
    return response
