"""Tests for the experimental modem LED endpoint."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import types
import unittest
from unittest import mock
from urllib.parse import urlencode


SCRIPT = Path(__file__).resolve().parents[1] / "cgi-bin" / "modem-led.cgi"


def load(allowed=True):
    access = types.SimpleNamespace(authorized=lambda: allowed, same_origin=lambda: True)
    with mock.patch.dict("sys.modules", {"security_access": access}):
        return runpy.run_path(str(SCRIPT))


class ModemLedTests(unittest.TestCase):
    def test_executable_shebang_uses_unix_line_endings(self):
        self.assertEqual(SCRIPT.read_bytes().split(b"\n", 1)[0], b"#!/usr/bin/env python3")

    def request(self, data, allowed=True):
        module = load(allowed)
        main = module["main"]
        body = urlencode(data, doseq=True)
        env = {
            "REQUEST_METHOD": "POST", "HTTP_ORIGIN": "http://example.test",
            "CONTENT_TYPE": "application/x-www-form-urlencoded",
            "CONTENT_LENGTH": str(len(body)),
        }
        output = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(__import__("sys"), "stdin", io.StringIO(body)), \
                mock.patch.dict(main.__globals__, {"led_test": mock.Mock()}) as globals_, \
                contextlib.redirect_stdout(output):
            main()
            test = globals_["led_test"]
        return output.getvalue(), test

    def test_only_authorized_valid_requests_reach_the_modem(self):
        output, test = self.request({"led": "downstream_blue", "mode": "slow"})
        test.assert_called_once_with("downstream_blue", "slow")
        self.assertIn("physical LED state was not verified", output)
        for data, allowed in (
            ({"led": "downstream", "mode": "slow"}, False),
            ({"led": "8;reboot", "mode": "slow"}, True),
            ({"led": "downstream", "mode": ["on", "off"]}, True),
            ({"led": "downstream", "mode": "slow", "extra": "1"}, True),
            ({"led": "all", "mode": "slow"}, True),
            ({"led": "link", "mode": "fast"}, True),
        ):
            with self.subTest(data=data, allowed=allowed):
                output, test = self.request(data, allowed)
                self.assertFalse(json.loads(output.split("\n\n", 1)[1])["ok"])
                test.assert_not_called()

    def run_modem_response(self, response, led="downstream_blue", mode="slow"):
        module = load()
        led_test = module["led_test"]
        connection = mock.MagicMock()
        connection.__enter__.return_value = connection
        connection.recv.side_effect = [b"/dev # ", response]
        with mock.patch.object(led_test.__globals__["socket"], "create_connection", return_value=connection):
            led_test(led, mode)
        return connection.sendall.call_args.args[0]

    def test_command_is_bounded_and_does_not_stop_daemon(self):
        sent = self.run_modem_response(
            b"\r\n__LED_BEGIN__\r\n\r\n__LED_CLEAN__0,0\r\n\r\n__LED_RESULT__0\r\n__LED_END__\r\n"
        )
        self.assertIn(b"for number in 8;", sent)
        self.assertIn(b'/usr/sbin/ledd -m "$number" 2', sent)
        self.assertIn(b'/usr/sbin/ledd -m "$number" 0', sent)
        self.assertIn(b"sleep 5", sent)
        self.assertNotIn(b"kill -STOP", sent)

    def test_all_leds_are_included_in_the_bounded_request(self):
        sent = self.run_modem_response(
            b"\r\n__LED_BEGIN__\r\n\r\n__LED_CLEAN__0,0\r\n\r\n__LED_RESULT__0\r\n__LED_END__\r\n",
            led="all", mode="on",
        )
        self.assertIn(b"for number in 0 1 2 3 4 5 6 7 8 9 10;", sent)

    def test_cleanup_failure_or_busy_lock_is_not_reported_as_success(self):
        responses = (
            b"\r\n__LED_BEGIN__\r\n\r\n__LED_CLEAN__1,0\r\n\r\n__LED_RESULT__0\r\n__LED_END__\r\n",
            b"\r\n__LED_BEGIN__\r\n__LED_BUSY__\r\n\r\n__LED_RESULT__1\r\n__LED_END__\r\n",
            b"\r\n__LED_BEGIN__\r\n__LED_DAEMON_STOPPED__\r\n\r\n__LED_CLEAN__0,0\r\n"
            b"\r\n__LED_RESULT__1\r\n__LED_END__\r\n",
        )
        for response in responses:
            with self.subTest(response=response), self.assertRaises(RuntimeError):
                self.run_modem_response(response)

    @unittest.skipIf(os.name == "nt", "The modem command requires a POSIX shell")
    def test_shell_turns_off_every_attempted_led_after_partial_failure(self):
        response = b"\r\n__LED_BEGIN__\r\n\r\n__LED_CLEAN__0,0\r\n\r\n__LED_RESULT__0\r\n__LED_END__\r\n"
        command = self.run_modem_response(response, led="all", mode="on").decode("ascii")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            led = root / "fake-ledd"
            pidof = root / "pidof"
            sleep = root / "sleep"
            log = root / "calls"
            led.write_text(
                '#!/bin/sh\nprintf "%s %s\\n" "$2" "$3" >> "$LED_LOG"\n'
                'if [ "$2" = 3 ] && [ "$3" = 1 ]; then exit 7; fi\n',
                encoding="ascii",
            )
            pidof.write_text("#!/bin/sh\necho %d\n" % os.getpid(), encoding="ascii")
            sleep.write_text("#!/bin/sh\nexit 0\n", encoding="ascii")
            for file in (led, pidof, sleep):
                file.chmod(0o755)
            command = command.replace("/usr/sbin/ledd", str(led))
            command = command.replace("/tmp/websitepi-modem-led.lock", str(root / "lock"))
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ["PATH"], LED_LOG=str(log))
            result = subprocess.run(["/bin/sh", "-c", command], env=env, capture_output=True, text=True, timeout=10)
            self.assertIn("__LED_RESULT__7", result.stdout)
            self.assertIn("__LED_CLEAN__0,0", result.stdout)
            self.assertEqual(log.read_text(encoding="ascii").splitlines(),
                             ["0 1", "1 1", "2 1", "3 1", "0 0", "1 0", "2 0", "3 0"])
            self.assertFalse((root / "lock").exists())


if __name__ == "__main__":
    unittest.main()
