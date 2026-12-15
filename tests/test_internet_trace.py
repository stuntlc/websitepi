import fcntl
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cgi-bin"))
SCRIPT = ROOT / "cgi-bin" / "internet-trace.cgi"
loader = importlib.machinery.SourceFileLoader("internet_trace", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
trace = importlib.util.module_from_spec(spec)
loader.exec_module(trace)


class InternetTraceTests(unittest.TestCase):
    def test_cgi_has_a_unix_shebang(self):
        self.assertEqual(SCRIPT.read_bytes().split(b"\n", 1)[0], b"#!/usr/bin/env python3")

    def test_trace_is_bounded_and_failures_are_reported(self):
        success = subprocess.CompletedProcess([], 0, stdout="1  192.0.2.1  1 ms", stderr="")
        failure = subprocess.CompletedProcess([], 2, stdout="", stderr="DNS failed")
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(trace, "log_directory", return_value=directory), \
                mock.patch.object(trace.subprocess, "run", side_effect=[success, failure]) as run:
            self.assertIn("192.0.2.1", trace.traceroute())
            with self.assertRaisesRegex(RuntimeError, "DNS failed"):
                trace.traceroute()
        self.assertEqual(run.call_args.args[0],
                         ["/usr/bin/traceroute", "-4", "-n", "-m", "15", "-q", "1", "-w", "1", "google.com"])
        self.assertEqual(run.call_args.kwargs["timeout"], 23)

    def test_trace_does_not_start_when_another_is_running(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(trace, "log_directory", return_value=directory), \
                mock.patch.object(trace.subprocess, "run") as run:
            with (Path(directory) / "internet-trace.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaisesRegex(RuntimeError, "already running"):
                    trace.traceroute()
            run.assert_not_called()

    def test_only_authorized_same_origin_post_can_run_trace(self):
        for allowed, origin, method, expected in (
            (False, "http://example.test", "POST", "403 Forbidden"),
            (True, "", "POST", "403 Forbidden"),
            (True, "http://example.test", "GET", "405 Method Not Allowed"),
            (True, "http://example.test", "POST", "200 OK"),
        ):
            output = io.StringIO()
            environ = {"REQUEST_METHOD": method, "HTTP_ORIGIN": origin, "CONTENT_LENGTH": "0"}
            with mock.patch.dict(os.environ, environ, clear=True), \
                    mock.patch.object(trace, "authorized", return_value=allowed), \
                    mock.patch.object(trace, "same_origin", return_value=True), \
                    mock.patch.object(trace, "traceroute", return_value="trace output") as run, \
                    mock.patch("sys.stdout", output):
                trace.main()
            self.assertIn(expected, output.getvalue())
            self.assertEqual(run.call_count, int(expected == "200 OK"))
            self.assertEqual(json.loads(output.getvalue().split("\n\n", 1)[1])["ok"], expected == "200 OK")


if __name__ == "__main__":
    unittest.main()
