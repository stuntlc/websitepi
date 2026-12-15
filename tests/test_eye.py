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
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("eye_control", ROOT / "piscripts" / "eye-control.py")
eye = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eye)


class EyeTests(unittest.TestCase):
    def test_timed_out_commands_terminate_their_process_group(self):
        process = mock.MagicMock()
        process.pid = 12345
        process.__enter__.return_value = process
        process.wait.side_effect = [subprocess.TimeoutExpired(["git"], 1), 0]
        with mock.patch.object(eye.subprocess, "Popen", return_value=process), \
                mock.patch.object(eye.os, "killpg") as kill:
            with self.assertRaises(subprocess.TimeoutExpired):
                eye.run(["git"], timeout=1)
        kill.assert_called_once_with(12345, eye.signal.SIGTERM)

    def test_local_changes_block_update_before_stopping_app(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with mock.patch.object(eye, "STATE", path), mock.patch.object(eye, "ROOT", path), \
                    mock.patch.object(eye.os, "dup2"), \
                    mock.patch.object(eye.subprocess, "check_output", return_value=" M package.json\n"), \
                    mock.patch.object(eye, "systemctl") as systemctl, \
                    mock.patch.object(eye, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "Local checkout changes"):
                    eye.prepare()
            systemctl.assert_not_called()
            run.assert_not_called()
            self.assertEqual(json.loads((path / "status.json").read_text())["stage"], "error")

    def test_doctor_failure_does_not_start_app(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "package.json").write_text('{"dependencies":{"example":"1"}}')
            (path / "package-lock.json").write_text("{}")
            def command(args, **kwargs):
                if args == ["npm", "run", "doctor"]:
                    raise subprocess.CalledProcessError(1, args)
            with mock.patch.object(eye, "STATE", path), mock.patch.object(eye, "ROOT", path), \
                    mock.patch.object(eye.os, "dup2"), \
                    mock.patch.object(eye.subprocess, "check_output", side_effect=[
                        "", "main\n", "https://github.com/bilawalsidhu/gods-eye-view.git\n"]), \
                    mock.patch.object(eye, "run", side_effect=command), \
                    mock.patch.object(eye, "systemctl",
                                      return_value=subprocess.CompletedProcess([], 0, "", "")) as systemctl:
                with self.assertRaises(subprocess.CalledProcessError):
                    eye.prepare()
            systemctl.assert_called_once_with("stop", eye.APP)
            self.assertEqual(json.loads((path / "status.json").read_text())["stage"], "error")

    def test_already_running_preparation_is_not_restarted(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(eye, "STATE", Path(directory)), \
                mock.patch.object(eye, "systemctl",
                                  return_value=subprocess.CompletedProcess([], 0, "activating\n", "")) as systemctl:
            result = eye.control("start")
        self.assertTrue(result["running"])
        self.assertFalse(any(call.args[0] == "start" for call in systemctl.call_args_list))

    def test_successful_launch_reuses_unchanged_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "package.json").write_text('{"dependencies":{"example":"1"}}')
            (path / "package-lock.json").write_text("{}")
            package = path / "node_modules" / "example"
            package.mkdir(parents=True)
            (package / "package.json").write_text("{}")
            with mock.patch.object(eye, "STATE", path), mock.patch.object(eye, "ROOT", path), \
                    mock.patch.object(eye.os, "dup2"), \
                    mock.patch.object(eye.subprocess, "check_output", side_effect=[
                        "", "main\n", "https://github.com/bilawalsidhu/gods-eye-view.git\n"] * 2), \
                    mock.patch.object(eye, "run") as run, \
                    mock.patch.object(eye, "ready", return_value=True), \
                    mock.patch.object(eye, "systemctl",
                                      return_value=subprocess.CompletedProcess([], 0, "", "")):
                eye.prepare()
                eye.prepare()
            installs = [call for call in run.call_args_list if call.args[0][:2] == ["npm", "ci"]]
            self.assertEqual(len(installs), 1)
            self.assertEqual(json.loads((path / "status.json").read_text())["stage"], "ready")

    def test_cgi_authorization_origin_and_fixed_action(self):
        access = types.SimpleNamespace(authorized=lambda: True, same_origin=lambda: True)
        with mock.patch.dict(sys.modules, {"security_access": access}):
            main = runpy.run_path(str(ROOT / "cgi-bin" / "eye.cgi"))["main"]
        for allowed, method, origin, query, expected, action in (
            (False, "POST", "http://host", "", "403", None),
            (True, "POST", "", "", "403", None),
            (True, "POST", "http://host", "command=rm", "400", None),
            (True, "GET", "", "", "200", "status"),
            (True, "POST", "http://host", "", "200", "start"),
        ):
            request = mock.Mock(return_value={"ok": True})
            output = io.StringIO()
            with mock.patch.dict(os.environ, {"REQUEST_METHOD": method, "HTTP_ORIGIN": origin,
                                             "QUERY_STRING": query}, clear=True), \
                    mock.patch.dict(main.__globals__, {"authorized": lambda: allowed, "request": request}), \
                    mock.patch("sys.stdout", output):
                main()
            self.assertIn("Status: " + expected, output.getvalue())
            if action:
                request.assert_called_once_with(action)
            else:
                request.assert_not_called()

    def test_unix_cgi_shebang(self):
        self.assertEqual((ROOT / "cgi-bin" / "eye.cgi").read_bytes().split(b"\n")[0],
                         b"#!/usr/bin/env python3")


if __name__ == "__main__":
    unittest.main()
