import base64
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portal_gateway


class GatewayTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        secret = Path(folder, "secret.txt")
        secret.write_text("a" * 64, encoding="ascii")
        self.enterContext(patch.dict(os.environ, {
            "IIS_PUBLIC_ORIGIN": "http://portal.example.invalid",
            "IIS_PROXY_SECRET_FILE": str(secret),
        }))
        self.connect = self.enterContext(patch.object(portal_gateway.http.client, "HTTPConnection"))
        self.upstream = self.connect.return_value.getresponse.return_value
        self.upstream.status = 206
        self.upstream.reason = "Partial Content"
        self.upstream.getheaders.return_value = [
            ("Content-Range", "bytes 0-1/3"),
            ("Content-Disposition", "attachment; filename=demo.txt"),
            ("Content-Length", "2"),
            ("Connection", "close"),
        ]
        self.upstream.read.side_effect = [b"ok", b""]

    def run_gateway(self, **values):
        start = Mock()
        result = portal_gateway.application({
            "REQUEST_METHOD": "GET",
            "AUTH_TYPE": "Negotiate",
            "LOGON_USER": r"DOMAIN\reader",
            "HTTP_HOST": "portal.example.invalid",
            "UNENCODED_URL": "/api/test",
            "QUERY_STRING": "",
            **values,
        }, start)
        try:
            content = b"".join(result)
        finally:
            if hasattr(result, "close"):
                result.close()
        status, headers = start.call_args.args
        return status, {key.lower(): value for key, value in headers}, content

    def test_gateway_forwards_multipart_and_preserves_download_headers(self):
        body = io.BytesIO(b"multipart content")
        status, headers, content = self.run_gateway(
            REQUEST_METHOD="PATCH",
            HTTP_ORIGIN="http://portal.example.invalid",
            CONTENT_TYPE="multipart/form-data; boundary=test",
            CONTENT_LENGTH="17",
            QUERY_STRING="title=%D7%90&download=true",
            HTTP_RANGE="bytes=0-1",
            HTTP_X_PORTAL_GATEWAY_KEY="forged",
            HTTP_X_PORTAL_WINDOWS_ACCOUNT="forged",
            **{"wsgi.input": body},
        )
        self.connect.assert_called_once_with("127.0.0.1", 8000, timeout=60)
        args, options = self.connect.return_value.request.call_args
        self.assertEqual(args, ("PATCH", "/api/test?title=%D7%90&download=true"))
        self.assertIs(options["body"], body)
        sent = options["headers"]
        self.assertEqual(sent["Range"], "bytes=0-1")
        self.assertEqual(sent["Content-Type"], "multipart/form-data; boundary=test")
        self.assertEqual(sent["X-Portal-Gateway-Key"], "a" * 64)
        self.assertEqual(base64.b64decode(sent["X-Portal-Windows-Account"]), b"DOMAIN\\reader")
        self.assertEqual(status, "206 Partial Content")
        self.assertEqual(content, b"ok")
        self.assertEqual(headers["content-range"], "bytes 0-1/3")
        self.assertIn("filename=demo.txt", headers["content-disposition"])
        self.assertEqual(headers["cache-control"], "private, no-store")
        self.assertNotIn("connection", headers)
        self.connect.return_value.close.assert_called_once()

    def test_rejects_requests_without_verified_windows_identity(self):
        status, _, _ = self.run_gateway(LOGON_USER="", HTTP_REMOTE_USER=r"DOMAIN\reader")
        self.assertEqual(status, "403 Forbidden")
        self.connect.assert_not_called()

    def test_rejects_cross_site_writes(self):
        status, _, _ = self.run_gateway(REQUEST_METHOD="POST", HTTP_ORIGIN="https://other.example.invalid")
        self.assertEqual(status, "403 Forbidden")
        self.connect.assert_not_called()

    def test_rejects_unexpected_host(self):
        status, _, _ = self.run_gateway(HTTP_HOST="other.example.invalid")
        self.assertEqual(status, "400 Bad Request")
        self.connect.assert_not_called()

    def test_rejects_client_override_of_fastcgi_path(self):
        status, _, _ = self.run_gateway(HTTP_X_ORIGINAL_URL="/alternate")
        self.assertEqual(status, "400 Bad Request")
        self.connect.assert_not_called()

    def test_rejects_upload_over_the_iis_limit(self):
        status, _, _ = self.run_gateway(
            REQUEST_METHOD="POST",
            HTTP_ORIGIN="http://portal.example.invalid",
            CONTENT_LENGTH=str(portal_gateway.MAX_BODY + 1),
        )
        self.assertEqual(status, "413 Content Too Large")
        self.connect.assert_not_called()

    def test_reports_unavailable_backend(self):
        self.connect.return_value.request.side_effect = ConnectionRefusedError
        status, _, _ = self.run_gateway()
        self.assertEqual(status, "502 Bad Gateway")
        self.connect.return_value.close.assert_called_once()

    def test_preserves_encoded_static_paths(self):
        url = "/img/%D7%90.png"
        self.run_gateway(UNENCODED_URL=url)
        self.assertEqual(self.connect.return_value.request.call_args.args[1], url)


if __name__ == "__main__":
    unittest.main()
