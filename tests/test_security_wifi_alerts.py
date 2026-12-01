"""Tests for staged Wi-Fi association SMS batching."""
import json
import os
import tempfile
import unittest
from unittest import mock

from piscripts import security_wifi_alerts as alerts


def event(n):
    return {"time": "Mar 12 01:00:%02d" % n, "radio": "wlan1",
            "mac": "02:00:00:00:00:%02X" % n,
            "message": "STA is associated. Authentication successful."}


class WifiAlertTests(unittest.TestCase):
    def test_baseline_first_alert_warning_and_group(self):
        state = alerts.new_state()
        alerts.observe(state, [event(0)], "boot", 10)
        self.assertEqual(state["outbox"], [])
        alerts.observe(state, list(reversed([event(n) for n in range(7)])), "boot", 11)
        self.assertEqual(len(state["outbox"]), 2)
        self.assertIn(event(1)["mac"], state["outbox"][0])
        self.assertIn("more than 5", state["outbox"][1])
        alerts.observe(state, list(reversed([event(n) for n in range(7)])), "boot", 911)
        self.assertEqual(len(state["outbox"]), 3)
        self.assertIn("5 additional", state["outbox"][2])
        self.assertIsNone(state["window"])

    def test_log_overlap_detects_new_events_and_reports_continuity_loss(self):
        state = alerts.new_state()
        alerts.observe(state, list(reversed([event(n) for n in range(3)])), "boot", 1)
        alerts.observe(state, list(reversed([event(n) for n in range(1, 4)])), "boot", 2)
        self.assertEqual(state["outbox"], ["Wi-Fi association: " + event(3)["mac"]])
        with self.assertRaisesRegex(RuntimeError, "continuity lost"):
            alerts.observe(state, [event(10)], "boot", 3)

    def test_disconnects_do_not_create_join_alerts(self):
        state = alerts.new_state()
        alerts.observe(state, [event(0)], "boot", 1)
        disconnected = dict(event(1), message="A wireless client is deauthenticated")
        alerts.observe(state, [disconnected, event(0)], "boot", 2)
        self.assertEqual(state["outbox"], [])

    def test_rolling_limit_and_conservative_restart(self):
        state = alerts.new_state()
        state["boot"], state["uptime"] = "old", 100
        state["outbox"] = ["alert"] * 26
        for _ in range(25):
            self.assertEqual(alerts.reserve_message(state, "old", 100), "alert")
        self.assertIsNone(alerts.reserve_message(state, "old", 101))
        self.assertEqual(alerts.reserve_message(state, "old", 100 + alerts.DAY), "alert")
        state["outbox"].append("another")
        alerts.observe(state, [], "new", 1)
        self.assertIsNone(alerts.reserve_message(state, "new", alerts.DAY - 1))
        self.assertEqual(alerts.reserve_message(state, "new", alerts.DAY), "another")

    def test_clock_reversal_and_corrupt_state_fail_closed(self):
        state = alerts.new_state()
        alerts.observe(state, [], "boot", 100)
        with self.assertRaisesRegex(ValueError, "backwards"):
            alerts.observe(state, [], "boot", 99)
        state["attempts"] = "invalid"
        with self.assertRaises(ValueError):
            alerts.reserve_message(state, "boot", 100)

    def test_reserved_attempt_survives_reload_before_send(self):
        state = alerts.new_state()
        alerts.observe(state, [], "boot", 1)
        state["outbox"].append("pending")
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "state.json")
            self.assertEqual(alerts.reserve_message(state, "boot", 1), "pending")
            alerts.save_state(path, state)
            saved = alerts.load_json(path)
            alerts.validate_state(saved)
            self.assertEqual(saved["outbox"], [])
            self.assertEqual(len(saved["attempts"]), 1)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_disabled_configuration_never_reads_log_or_sends(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "security-wifi-alerts.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"enabled": False, "sms_number": ""}, handle)
            with mock.patch.object(alerts, "log_directory", return_value=directory), \
                    mock.patch.object(alerts, "read_events") as read, \
                    mock.patch.object(alerts, "send_message") as send:
                alerts.run_once()
            read.assert_not_called()
            send.assert_not_called()

    def test_failed_send_is_reserved_and_not_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, value in (("security-wifi-alerts.json",
                                 {"enabled": True, "sms_number": "+32470123456"}),
                                ("oui-config.json", {"sms_enabled": False})):
                with open(os.path.join(directory, name), "w", encoding="utf-8") as handle:
                    json.dump(value, handle)
            state_path = os.path.join(directory, "security-wifi-alerts-state.json")
            state = alerts.new_state()
            state["outbox"].append("pending")
            alerts.save_state(state_path, state)
            with mock.patch.object(alerts, "log_directory", return_value=directory), \
                    mock.patch.object(alerts, "read_events", return_value=[]), \
                    mock.patch.object(alerts, "send_message", side_effect=RuntimeError("send failed")):
                with self.assertRaisesRegex(RuntimeError, "send failed"):
                    alerts.run_once()
            saved = alerts.load_json(state_path)
            self.assertEqual(saved["outbox"], [])
            self.assertEqual(len(saved["attempts"]), 1)

    def test_legacy_enabled_prevents_new_alerts(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, value in (("security-wifi-alerts.json",
                                 {"enabled": True, "sms_number": "+32470123456"}),
                                ("oui-config.json", {"sms_enabled": True})):
                with open(os.path.join(directory, name), "w", encoding="utf-8") as handle:
                    json.dump(value, handle)
            with mock.patch.object(alerts, "log_directory", return_value=directory), \
                    mock.patch.object(alerts, "read_events") as read:
                with self.assertRaisesRegex(RuntimeError, "Disable legacy"):
                    alerts.run_once()
            read.assert_not_called()

    def test_missing_state_does_not_reset_the_send_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, value in (("security-wifi-alerts.json",
                                 {"enabled": True, "sms_number": "+32470123456"}),
                                ("oui-config.json", {"sms_enabled": False})):
                with open(os.path.join(directory, name), "w", encoding="utf-8") as handle:
                    json.dump(value, handle)
            with mock.patch.object(alerts, "log_directory", return_value=directory), \
                    mock.patch.object(alerts, "read_events") as read:
                with self.assertRaises(FileNotFoundError):
                    alerts.run_once()
            read.assert_not_called()

    def test_initialization_cannot_overwrite_existing_state(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(alerts, "log_directory", return_value=directory):
                alerts.initialize_state()
                with self.assertRaises(FileExistsError):
                    alerts.initialize_state()
            saved = alerts.load_json(os.path.join(directory, "security-wifi-alerts-state.json"))
            alerts.validate_state(saved)

    def test_run_once_persists_cursor_and_sends_only_new_associations(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, value in (("security-wifi-alerts.json",
                                 {"enabled": True, "sms_number": "+32470123456"}),
                                ("oui-config.json", {"sms_enabled": False})):
                with open(os.path.join(directory, name), "w", encoding="utf-8") as handle:
                    json.dump(value, handle)
            with mock.patch.object(alerts, "log_directory", return_value=directory), \
                    mock.patch.object(alerts, "read_events",
                                      side_effect=[[event(0)], [event(1), event(0)],
                                                   [event(1), event(0)]]), \
                    mock.patch.object(alerts, "send_message") as send:
                alerts.initialize_state()
                alerts.run_once()
                send.assert_not_called()
                alerts.run_once()
                alerts.run_once()
                send.assert_called_once_with("+32470123456", "Wi-Fi association: " + event(1)["mac"])


if __name__ == "__main__":
    unittest.main()
