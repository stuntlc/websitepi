import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("route_status", ROOT / "piscripts" / "internet-route-status.py")
route_status = importlib.util.module_from_spec(spec)
try:
    import telnetlib
except ModuleNotFoundError:
    telnetlib = types.SimpleNamespace(Telnet=mock.Mock())
with mock.patch.dict(sys.modules, {"telnetlib": telnetlib}):
    spec.loader.exec_module(route_status)


class RouteStatusTests(unittest.TestCase):
    def test_cgi_has_a_unix_shebang(self):
        script = ROOT / "cgi-bin" / "internet-status.cgi"
        self.assertEqual(script.read_bytes().split(b"\n", 1)[0], b"#!/usr/bin/env python3")

    def test_selects_lowest_metric_and_handles_missing_route(self):
        routes = ("default via 192.168.0.1 dev wlan0 metric 600\n"
                  "default via 10.0.0.11 dev eth0 metric 100\n")
        self.assertEqual(route_status.parse_route(routes),
                         {"state": "route", "gateway": "10.0.0.11", "interface": "eth0"})
        self.assertEqual(route_status.parse_route("10.0.0.0/24 dev eth0\n")["state"], "no-default")

    def test_ambiguous_routes_are_not_reported_as_a_single_route(self):
        with self.assertRaises(ValueError):
            route_status.parse_route("default via 10.0.0.11 dev eth0\n"
                                     "default via 192.168.0.1 dev eth0\n")

    def test_phone_route_lookup_and_invalid_response(self):
        result = route_status.parse_phone_route(
            "1.1.1.1 via 10.0.0.2 dev ccmni1 table ccmni1 src 10.0.0.3 uid 0\n"
            "    cache mtu 1500\n"
        )
        self.assertEqual(result, {"state": "route", "gateway": "10.0.0.2", "interface": "ccmni1"})
        with self.assertRaises(ValueError):
            route_status.parse_phone_route("RTNETLINK answers: Network is unreachable")

    def test_one_unavailable_device_does_not_hide_other_routes(self):
        def fake_command(args):
            if args[0].endswith("ssh"):
                raise OSError("Pi 5 unreachable")
            if args[0].endswith("adb"):
                return "1.1.1.1 via 10.0.0.2 dev ccmni1 table ccmni1\n"
            return "default via 192.168.28.244 dev usb0 metric 100\n"

        with mock.patch.object(route_status, "modem_routes", return_value="default via 10.0.0.11 dev eth0\n"), \
                mock.patch.object(route_status, "command", side_effect=fake_command), \
                mock.patch.object(route_status, "google_ping", return_value={"state": "success"}), \
                mock.patch.object(route_status, "cached_ping", return_value={"state": "success"}), \
                mock.patch.object(route_status, "ethernet_link", return_value={"state": "up"}), \
                mock.patch.object(route_status, "phone_usb", return_value={"state": "up"}), \
                mock.patch.object(route_status, "monitor_status", return_value={"state": "active"}):
            result = route_status.status()
        devices = result["devices"]
        self.assertEqual(devices["modem"]["gateway"], "10.0.0.11")
        self.assertEqual(devices["pi2"]["interface"], "usb0")
        self.assertEqual(devices["pi5"]["state"], "unavailable")
        self.assertEqual(devices["phone"]["interface"], "ccmni1")
        self.assertEqual(result["ping"]["state"], "success")
        self.assertEqual(result["pings"]["pi5"]["state"], "success")
        self.assertEqual(result["lan"]["pc"]["state"], "success")
        self.assertEqual(result["monitor"]["state"], "active")

    def test_google_ping_is_shared_and_retries_only_after_one_minute(self):
        response = subprocess.CompletedProcess([], 0, stdout="one reply", stderr="")
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(route_status, "PING_DIR", Path(directory)), \
                mock.patch.object(route_status.time, "monotonic", side_effect=[100, 159.99, 160]), \
                mock.patch.object(route_status.time, "time", return_value=1234), \
                mock.patch.object(route_status.subprocess, "run", return_value=response) as run:
            first = route_status.google_ping()
            second = route_status.google_ping()
            third = route_status.google_ping()
        self.assertEqual(first["state"], "success")
        self.assertEqual(first, second)
        self.assertEqual(third["output"], "one reply")
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0],
                         ["/usr/bin/ping", "-4", "-n", "-c", "1", "-W", "3", "-w", "5", "google.com"])

    def test_simultaneous_requests_share_one_failed_ping(self):
        response = subprocess.CompletedProcess([], 1, stdout="1 packets transmitted, 0 received", stderr="")
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(route_status, "PING_DIR", Path(directory)), \
                mock.patch.object(route_status.subprocess, "run", return_value=response) as run:
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(lambda _: route_status.google_ping(), range(2)))
        self.assertEqual(run.call_count, 1)
        self.assertEqual([item["state"] for item in results], ["no-reply", "no-reply"])

    def test_unfinished_ping_is_not_retried_within_the_minute(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(route_status, "PING_DIR", Path(directory)), \
                mock.patch.object(route_status.subprocess, "run",
                                  side_effect=SystemExit("interrupted")) as run:
            with self.assertRaises(SystemExit):
                route_status.google_ping()
            result = route_status.google_ping()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(result["state"], "error")
        self.assertIn("did not complete", result["output"])

    def test_device_connection_error_is_not_claimed_as_no_reply(self):
        response = subprocess.CompletedProcess([], 1, stdout="", stderr="adb: device offline")
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(route_status, "PING_DIR", Path(directory)):
            result = route_status.cached_ping("phone-internet", lambda: response)
        self.assertEqual(result["state"], "error")
        self.assertIn("device offline", result["output"])

    def test_different_targets_have_independent_rate_limits(self):
        response = subprocess.CompletedProcess([], 0, stdout="reply", stderr="")
        run = mock.Mock(return_value=response)
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(route_status, "PING_DIR", Path(directory)):
            route_status.cached_ping("modem-lan", run)
            route_status.cached_ping("pc-lan", run)
            route_status.cached_ping("modem-lan", run)
        self.assertEqual(run.call_count, 2)

    def test_modem_ping_extracts_real_output_and_exit_status(self):
        connection = mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.read_until.side_effect = [
            b"/dev # ", b"echoed command\r\n_PB\r\n64 bytes time=20 ms\r\n_PR0\r\n_PE\r\n"
        ]
        with mock.patch.object(route_status.telnetlib, "Telnet", return_value=connection):
            result = route_status.modem_ping()
        self.assertEqual(result.returncode, 0)
        self.assertIn("64 bytes time=20 ms", result.stdout)
        self.assertIn(b"8.8.8.8", connection.write.call_args.args[0])

    def test_phone_ping_uses_the_supported_android_options(self):
        with mock.patch.object(route_status, "run_ping") as run:
            route_status.phone_ping()
        self.assertEqual(run.call_args.args[0], [
            "/usr/bin/adb", "shell", "timeout", "10",
            "ping", "-n", "-c", "1", "-W", "3", "-w", "5", "google.com",
        ])

    def test_incomplete_modem_response_is_not_reported_as_a_route(self):
        connection = mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.read_until.side_effect = [b"/dev # ", b"partial output"]
        with mock.patch.object(route_status.telnetlib, "Telnet", return_value=connection), \
                self.assertRaises(RuntimeError):
            route_status.modem_routes()

    def test_cgi_denies_untrusted_clients_and_non_get_requests(self):
        access = types.SimpleNamespace(authorized=lambda: False, same_origin=lambda: True)
        with mock.patch.dict(sys.modules, {"security_access": access}):
            module = runpy.run_path(str(ROOT / "cgi-bin" / "internet-status.cgi"))
        main = module["main"]
        for allowed, method, expected in ((False, "GET", "403 Forbidden"),
                                          (True, "POST", "405 Method Not Allowed")):
            output = io.StringIO()
            with mock.patch.dict(os.environ, {"REQUEST_METHOD": method}, clear=True), \
                    mock.patch.dict(main.__globals__, {"authorized": lambda: allowed,
                                                       "read_status": mock.Mock()}), \
                    mock.patch("sys.stdout", output):
                main()
                main.__globals__["read_status"].assert_not_called()
            self.assertIn(expected, output.getvalue())
            self.assertFalse(json.loads(output.getvalue().split("\n\n", 1)[1])["ok"])


if __name__ == "__main__":
    unittest.main()
