"""Tests for explicitly non-enforcing policy drafts."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import urlencode


if os.name != "nt":
    path = Path(__file__).resolve().parents[1] / "cgi-bin" / "security-policy.cgi"
    sys.path.insert(0, str(path.parent))
    loader = importlib.machinery.SourceFileLoader("security_policy", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    policy = importlib.util.module_from_spec(spec)
    loader.exec_module(policy)


@unittest.skipIf(os.name == "nt", "The CGI uses Linux file locks")
class PolicyTests(unittest.TestCase):
    def test_saves_drafts_and_rejects_bad_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "drafts.json")
            mac = "02:11:22:33:44:55"
            draft = {"ip": "10.0.0.77", "limit_mb": 0, "wifi": "block"}
            self.assertEqual(policy.save_policy(path, mac, draft), {mac: draft})
            self.assertEqual(policy.read_policies(path), {mac: draft})
            for bad in (dict(draft, ip="192.168.1.1"), dict(draft, limit_mb=-1),
                        dict(draft, limit_mb=True), dict(draft, wifi="activate")):
                with self.assertRaises(ValueError):
                    policy.save_policy(path, mac, bad)
            self.assertEqual(policy.read_policies(path), {mac: draft})

    def test_corrupt_storage_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "drafts.json")
            Path(path).write_text('{"bad": {}}', encoding="utf-8")
            with self.assertRaises(ValueError):
                policy.save_policy(path, "02:11:22:33:44:55",
                                   {"ip": "", "limit_mb": None, "wifi": "unchanged"})
            self.assertEqual(Path(path).read_text(encoding="utf-8"), '{"bad": {}}')

    def test_authorized_post_is_marked_not_enforced_and_cross_origin_is_denied(self):
        body = urlencode({"mac": "02:11:22:33:44:55", "ip": "10.0.0.77",
                          "limit_mb": "100", "wifi": "block"})
        env = {"REQUEST_METHOD": "POST", "HTTP_HOST": "pi", "WEBSITEPI_SEC_HTTP": "1",
               "HTTP_ORIGIN": "http://pi", "CONTENT_LENGTH": str(len(body)),
               "CONTENT_TYPE": "application/x-www-form-urlencoded"}
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "drafts.json")
            with mock.patch.object(policy, "PATH", path), mock.patch.object(policy, "authorized", return_value=True):
                for origin in ("http://other", "http://pi"):
                    output = io.StringIO()
                    with mock.patch.dict(os.environ, dict(env, HTTP_ORIGIN=origin), clear=True), \
                            mock.patch("sys.stdin", io.StringIO(body)), contextlib.redirect_stdout(output):
                        policy.main()
                    result = json.loads(output.getvalue().split("\n\n", 1)[1])
                    if origin == "http://other":
                        self.assertFalse(result["ok"])
                        self.assertFalse(os.path.exists(path))
                    else:
                        self.assertFalse(result["enforced"])
                        self.assertEqual(result["policies"]["02:11:22:33:44:55"]["limit_mb"], 100)


if __name__ == "__main__":
    unittest.main()
