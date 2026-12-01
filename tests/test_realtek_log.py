"""Tests for Realtek Wi-Fi connection log extraction."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock


CGI = Path(__file__).resolve().parents[1] / "cgi-bin"
sys.path.insert(0, str(CGI))
import realtek_log

loader = importlib.machinery.SourceFileLoader("realtek_log_cgi", str(CGI / "realtek-log.cgi"))
spec = importlib.util.spec_from_loader(loader.name, loader)
cgi = importlib.util.module_from_spec(spec)
loader.exec_module(cgi)


class RealtekLogTests(unittest.TestCase):
    def test_extracts_connection_details_and_ignores_unrelated_log_lines(self):
        page = """<html><textarea name="msg">
Mar 12 01:12:00 kernel: boot complete
Mar 12 02:22:12 wlan1: STA - 6c:c4:d5:57:83:9d is associated to TEST &amp; WIFI. Authentication successful. Network type: B mode, PHY rate =11Mbps, rssi:-80dBm
Mar 12 02:24:17 wlan1: A wireless client is deauthenticated - 6C:C4:D5:57:83:9D
</textarea></html>"""
        events = realtek_log.parse_log(page)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["time"], "Mar 12 02:24:17")
        self.assertEqual(events[1]["mac"], "6C:C4:D5:57:83:9D")
        self.assertEqual(events[1]["radio"], "wlan1")
        self.assertIn("TEST & WIFI", events[1]["message"])
        self.assertIn("rssi:-80dBm", events[1]["message"])

    def test_missing_or_incomplete_log_is_an_error(self):
        for page in ("<html>login required</html>", '<textarea name="msg">partial'):
            with self.assertRaises(ValueError):
                realtek_log.parse_log(page)

    def test_events_are_limited_to_the_most_recent(self):
        lines = ["Mar 12 02:22:12 wlan1: STA - 02:11:22:33:44:55 is associated %d" % n
                 for n in range(120)]
        events = realtek_log.parse_log('<textarea name="msg">' + "\n".join(lines) + "</textarea>")
        self.assertEqual(len(events), 100)
        self.assertTrue(events[0]["message"].endswith("119"))
        self.assertTrue(events[-1]["message"].endswith("20"))

    def test_router_http_errors_and_oversized_responses_are_reported(self):
        response = mock.Mock(status=500)
        connection = mock.Mock()
        connection.getresponse.return_value = response
        with mock.patch.object(realtek_log.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaisesRegex(RuntimeError, "HTTP 500"):
                realtek_log.read_events()
            connection.close.assert_called_once()

        response.status = 200
        response.read.return_value = b"x" * (realtek_log.MAX_BYTES + 1)
        with mock.patch.object(realtek_log.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaisesRegex(ValueError, "too large"):
                realtek_log.read_events()

    def test_endpoint_denies_untrusted_and_reports_router_failure(self):
        with mock.patch.object(cgi, "same_origin", return_value=True), \
                mock.patch.object(cgi, "authorized", return_value=False), \
                mock.patch.object(cgi, "read_events") as read, \
                mock.patch.dict(os.environ, {"REQUEST_METHOD": "GET"}, clear=True):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cgi.main()
            self.assertIn("403 Forbidden", output.getvalue())
            read.assert_not_called()
        with mock.patch.object(cgi, "same_origin", return_value=True), \
                mock.patch.object(cgi, "authorized", return_value=True), \
                mock.patch.object(cgi, "read_events", side_effect=OSError("router offline")), \
                mock.patch.dict(os.environ, {"REQUEST_METHOD": "GET"}, clear=True):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cgi.main()
            self.assertIn("503 Service Unavailable", output.getvalue())
            self.assertIn("router offline", json.loads(output.getvalue().split("\n\n", 1)[1])["error"])

    def test_endpoint_returns_events_and_rejects_non_get(self):
        with mock.patch.object(cgi, "same_origin", return_value=True), \
                mock.patch.object(cgi, "authorized", return_value=True), \
                mock.patch.object(cgi, "read_events", return_value=[{"mac": "02:11:22:33:44:55"}]) as read, \
                mock.patch.dict(os.environ, {"REQUEST_METHOD": "GET"}, clear=True):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cgi.main()
            self.assertEqual(json.loads(output.getvalue().split("\n\n", 1)[1])["events"][0]["mac"],
                             "02:11:22:33:44:55")
            os.environ["REQUEST_METHOD"] = "POST"
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cgi.main()
            self.assertIn("405 Method Not Allowed", output.getvalue())
            read.assert_called_once()


if __name__ == "__main__":
    unittest.main()
