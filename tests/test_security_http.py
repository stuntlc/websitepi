"""Tests for the LAN HTTP transport and request restrictions."""
import http.client
import http.server
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cgi-bin"))
sys.path.insert(0, str(ROOT / "piscripts"))
import security_http
import security_https


@unittest.skipIf(os.name == "nt", "CGI executable scripts require Linux")
class HttpCgiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        cgi = root / "cgi-bin"
        cgi.mkdir()
        script = cgi / "fixture.cgi"
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os\n"
            "print('Content-Type: application/json\\n')\n"
            "print(json.dumps({key: os.environ.get(key) for key in "
            "('WEBSITEPI_SEC_HTTP', 'WEBSITEPI_SEC_TLS', 'REMOTE_ADDR')}))\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        self.root_patch = mock.patch.object(security_https, "ROOT", str(root))
        self.root_patch.start()
        self.authorization = mock.patch.object(security_http, "authorized", return_value=True)
        self.authorization.start()
        self.peer = mock.patch.object(security_http, "peer_mac", return_value="02:11:22:33:44:55")
        self.peer.start()
        self.audit = mock.patch.object(security_http, "record")
        self.audit_mock = self.audit.start()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), security_http.Handler)
        self.server.media_directory = str(root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.audit.stop()
        self.peer.stop()
        self.authorization.stop()
        self.root_patch.stop()
        self.temporary.cleanup()

    def request(self, host, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request("GET", "/cgi-bin/fixture.cgi", headers={"Host": host, **(headers or {})})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_allowed_hosts_get_server_controlled_http_marker(self):
        for host in ("skunkworkx.be", "10.0.0.11"):
            status, body = self.request(host, {"Websitepi-Sec-Tls": "1"})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), {"WEBSITEPI_SEC_HTTP": "1", "WEBSITEPI_SEC_TLS": None,
                                                "REMOTE_ADDR": "127.0.0.1"})

    def test_untrusted_cross_origin_and_unknown_host_are_rejected(self):
        self.assertEqual(self.request("evil.example")[0], 403)
        self.assertEqual(self.request("skunkworkx.be", {"Origin": "http://evil.example"})[0], 403)
        with mock.patch.object(security_http, "authorized", return_value=False):
            self.assertEqual(self.request("10.0.0.11")[0], 403)
        self.assertEqual(self.audit_mock.call_args.args[:3], ("denied", "127.0.0.1", "02:11:22:33:44:55"))

    def test_audit_failure_blocks_request(self):
        self.audit_mock.side_effect = OSError("audit unavailable")
        self.assertEqual(self.request("10.0.0.11")[0], 503)


if __name__ == "__main__":
    unittest.main()
