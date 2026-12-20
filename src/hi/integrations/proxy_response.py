"""Shared HTTP response helpers for integration file proxies."""
from typing import Optional

from django.http import HttpResponse, HttpResponseBase

DEFAULT_MIME_TYPE = 'application/octet-stream'
SANDBOX_CSP = 'sandbox'
SCRIPT_NONE_CSP = "script-src 'none'"


def proxied_file_csp( mime_type: Optional[str] = None ) -> str:
    """Return the Content-Security-Policy value for a proxied upstream file.

    Returns ``'sandbox'`` so active content (HTML, SVG) opened directly in a
    browser tab cannot execute scripts in the application's origin. Returns
    ``"script-src 'none'"`` for ``application/pdf`` and ``video/*`` because
    Chromium's built-in PDF viewer refuses sandboxed PDFs and its top-level
    video player fails Range fetches from a sandboxed opaque ``'null'`` origin
    under CORS.
    """
    base_mime = ( mime_type or '' ).split( ';', 1 )[0].strip().lower()
    if base_mime == 'application/pdf' or base_mime.startswith( 'video/' ):
        return SCRIPT_NONE_CSP
    return SANDBOX_CSP


def apply_proxied_file_csp(
    response: HttpResponseBase,
    mime_type: Optional[str] = None,
) -> HttpResponseBase:
    """Attach the shared proxied-file CSP header to a response."""
    response['Content-Security-Policy'] = proxied_file_csp( mime_type )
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
