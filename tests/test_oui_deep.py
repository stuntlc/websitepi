"""Tests for deep scan's guarded Realtek startup."""
import contextlib
import io
import os
from pathlib import Path
import runpy
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


class DeepScanTests(unittest.TestCase):
    def test_cgi_has_linux_shebang(self):
        self.assertEqual((ROOT / "cgi-bin" / "oui-deep.cgi").read_bytes().splitlines(keepends=True)[0],
                         b"#!/usr/bin/env python3\n")

    def test_existing_web_server_is_not_started_again(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"<html></html>"
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("urllib.request.urlopen", return_value=response), \
                mock.patch("subprocess.run") as start, contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(ROOT / "cgi-bin" / "oui-deep.cgi"))
        start.assert_not_called()

    def test_unavailable_server_runs_guarded_script_directly(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"<html></html>"
        result = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("urllib.request.urlopen", side_effect=[OSError("offline"), response, response, response, response]), \
                mock.patch("subprocess.run", return_value=result) as start, \
                mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(ROOT / "cgi-bin" / "oui-deep.cgi"))
        start.assert_called_once_with([str(ROOT / "piscripts" / "realtek")],
                                      capture_output=True, text=True, timeout=60)


if __name__ == "__main__":
    unittest.main()
