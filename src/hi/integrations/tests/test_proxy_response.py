from django.http import StreamingHttpResponse
from django.test import SimpleTestCase

from hi.integrations.proxy_response import (
    apply_proxied_file_csp,
    proxied_file_csp,
    proxied_file_response,
)


class TestProxiedFileResponse(SimpleTestCase):

    def test_html_is_sandboxed(self):
        response = proxied_file_response(b'<script>alert(1)</script>', 'text/html; charset=utf-8')
        self.assertEqual(response['Content-Type'], 'text/html; charset=utf-8')
        self.assertEqual(response['Content-Security-Policy'], 'sandbox')

    def test_svg_is_sandboxed(self):
        response = proxied_file_response(b'<svg/>', 'image/svg+xml')
        self.assertEqual(response['Content-Type'], 'image/svg+xml')
        self.assertEqual(response['Content-Security-Policy'], 'sandbox')

    def test_unknown_type_is_sandboxed(self):
        response = proxied_file_response(b'raw', 'application/octet-stream')
        self.assertEqual(response['Content-Type'], 'application/octet-stream')
        self.assertEqual(response['Content-Security-Policy'], 'sandbox')

    def test_pdf_uses_script_none_csp(self):
        for mime in ('application/pdf', 'Application/PDF; name="doc.pdf"'):
            with self.subTest(mime=mime):
                response = proxied_file_response(b'%PDF-1.4', mime)
                self.assertEqual(response['Content-Type'], mime)
                self.assertEqual(response['Content-Security-Policy'], "script-src 'none'")

    def test_video_uses_script_none_csp(self):
        for mime in ('video/mp4', 'Video/WebM; codecs="vp9"'):
            with self.subTest(mime=mime):
                response = proxied_file_response(b'\x00\x00\x00', mime)
                self.assertEqual(response['Content-Type'], mime)
                self.assertEqual(response['Content-Security-Policy'], "script-src 'none'")

    def test_missing_mime_defaults_to_octet_stream(self):
        for mime in (None, '', '   '):
            with self.subTest(mime=mime):
                response = proxied_file_response(b'raw', mime)
                self.assertEqual(response['Content-Type'], 'application/octet-stream')
                self.assertEqual(response['Content-Security-Policy'], 'sandbox')

    def test_apply_proxied_file_csp_works_on_streaming_response(self):
        image_resp = StreamingHttpResponse(iter([b'img']), content_type='image/webp')
        apply_proxied_file_csp(image_resp, 'image/webp')
        self.assertEqual(image_resp['Content-Security-Policy'], 'sandbox')

        pdf_resp = StreamingHttpResponse(iter([b'%PDF']), content_type='application/pdf')
        apply_proxied_file_csp(pdf_resp, 'application/pdf')
        self.assertEqual(pdf_resp['Content-Security-Policy'], "script-src 'none'")
        self.assertEqual(proxied_file_csp('application/pdf'), "script-src 'none'")
        self.assertEqual(proxied_file_csp('video/mp4'), "script-src 'none'")
