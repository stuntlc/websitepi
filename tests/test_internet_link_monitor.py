import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
path = ROOT / "piscripts" / "internet-link-monitor.py"
spec = importlib.util.spec_from_file_location("internet_link_monitor", path)
monitor = importlib.util.module_from_spec(spec)
try:
    import telnetlib
except ModuleNotFoundError:
    telnetlib = types.SimpleNamespace(Telnet=mock.Mock())
with mock.patch.dict(sys.modules, {"telnetlib": telnetlib}):
    spec.loader.exec_module(monitor)


class InternetLinkMonitorTests(unittest.TestCase):
    def test_only_up_to_down_transitions_trigger_one_probe(self):
        with mock.patch.object(monitor, "default_link_up", side_effect=[True, True, False, False, True, False]), \
                mock.patch.object(monitor.status, "google_ping", return_value={"state": "no-reply"}) as ping:
            monitor.watch(range(6))
        self.assertEqual(ping.call_count, 2)

    def test_unknown_state_does_not_count_as_a_link_loss(self):
        with mock.patch.object(monitor, "default_link_up",
                               side_effect=[True, OSError("cannot read"), False, True]), \
                mock.patch.object(monitor.status, "google_ping") as ping, \
                mock.patch("sys.stderr"):
            monitor.watch(range(4))
        ping.assert_not_called()


if __name__ == "__main__":
    unittest.main()
