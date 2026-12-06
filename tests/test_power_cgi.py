"""Tests for authorization of power-menu requests."""
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cgi-bin"))
loader = importlib.machinery.SourceFileLoader("power_cgi", str(ROOT / "cgi-bin" / "power.cgi"))
spec = importlib.util.spec_from_loader(loader.name, loader)
power_cgi = importlib.util.module_from_spec(spec)
loader.exec_module(power_cgi)


class PowerCgiTests(unittest.TestCase):
    def request(self, environ, authorized=True):
        output = io.StringIO()
        with mock.patch.dict(os.environ, environ, clear=True), \
                mock.patch.object(power_cgi, "authorized", return_value=authorized), \
                mock.patch.object(power_cgi, "same_origin", return_value=True), \
                mock.patch("sys.stdin", io.StringIO("action=global-off")), \
                mock.patch("sys.stdout", output), \
                mock.patch.object(power_cgi, "request_action", return_value={"ok": True}) as request:
            power_cgi.main()
        return output.getvalue(), request

    def test_untrusted_device_cannot_request_power_action(self):
        output, request = self.request({"REQUEST_METHOD": "POST"}, authorized=False)
        self.assertIn("403 Forbidden", output)
        request.assert_not_called()

    def test_post_requires_origin(self):
        output, request = self.request({"REQUEST_METHOD": "POST"})
        self.assertIn("403 Forbidden", output)
        request.assert_not_called()

    def test_authorized_post_starts_only_requested_action(self):
        output, request = self.request({
            "REQUEST_METHOD": "POST", "HTTP_ORIGIN": "http://10.0.0.11",
            "CONTENT_TYPE": "application/x-www-form-urlencoded", "CONTENT_LENGTH": "17",
        })
        self.assertIn("200 OK", output)
        self.assertTrue(json.loads(output.split("\n\n", 1)[1])["ok"])
        request.assert_called_once_with("global-off")

    def test_status_includes_server_time_for_countdown(self):
        output = io.StringIO()
        with mock.patch.dict(os.environ, {"REQUEST_METHOD": "GET"}, clear=True), \
                mock.patch.object(power_cgi, "authorized", return_value=True), \
                mock.patch.object(power_cgi, "same_origin", return_value=True), \
                mock.patch.object(power_cgi, "read_status", return_value={"running": True}), \
                mock.patch.object(power_cgi.time, "time", return_value=1234), \
                mock.patch("sys.stdout", output):
            power_cgi.main()
        result = json.loads(output.getvalue().split("\n\n", 1)[1])
        self.assertEqual(result["server_time"], 1234)
        self.assertTrue(result["status"]["running"])


if __name__ == "__main__":
    unittest.main()
