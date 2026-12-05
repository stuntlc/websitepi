"""Tests for voltage history and coordinated ADC conversions."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock
import runpy
import sqlite3


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "piscripts"))
import ads1115
import battery_voltage


class BatteryVoltageTests(unittest.TestCase):
    def test_history_persists_across_boots_and_marks_stale(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "voltage.sqlite3")
            battery_voltage.record(path, 16.4, "boot-a", 100, 1000)
            battery_voltage.record(path, 16.2, "boot-a", 160, 1060)
            live = battery_voltage.history(path, "boot-a", 170)
            self.assertTrue(live["fresh"])
            self.assertEqual(live["monitoring_seconds"], 60)
            self.assertEqual([row["voltage"] for row in live["samples"]], [16.4, 16.2])
            self.assertFalse(battery_voltage.history(path, "boot-a", 400)["fresh"])
            interrupted = battery_voltage.history(path, "boot-b", 10)
            self.assertFalse(interrupted["fresh"])
            self.assertIsNone(interrupted["monitoring_seconds"])
            battery_voltage.record(path, 15.9, "boot-b", 20, 2000)
            restarted = battery_voltage.history(path, "boot-b", 30)
            self.assertTrue(restarted["fresh"])
            self.assertEqual(restarted["monitoring_seconds"], 0)
            self.assertEqual(len(restarted["samples"]), 3)

    def test_missing_and_invalid_samples_are_not_treated_as_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "voltage.sqlite3")
            with self.assertRaises(RuntimeError):
                battery_voltage.history(path, "boot-a", 1)
            for value in (float("nan"), -1):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    battery_voltage.record(path, value, "boot-a", 1, 1)
            self.assertFalse(os.path.exists(path))

    def test_calibration_updates_history_without_overwriting_original_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "voltage.sqlite3")
            with contextlib.closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE samples (id INTEGER PRIMARY KEY, boot TEXT NOT NULL, "
                           "uptime REAL NOT NULL, timestamp REAL NOT NULL, voltage REAL NOT NULL)")
                db.execute("INSERT INTO samples (boot, uptime, timestamp, voltage) VALUES ('a', 1, 1, 16)")
            with mock.patch.object(ads1115, "VOLTAGE_CALIBRATION", 1.02):
                old = battery_voltage.history(path, "a", 2)
                self.assertAlmostEqual(old["voltage"], 16.32)
                battery_voltage.record(path, 16.32, "a", 2, 2)
            with mock.patch.object(ads1115, "VOLTAGE_CALIBRATION", 1.04):
                updated = battery_voltage.history(path, "a", 3)
                self.assertAlmostEqual(updated["samples"][0]["voltage"], 16.64)
                self.assertAlmostEqual(updated["samples"][1]["voltage"], 16.64)
            with contextlib.closing(sqlite3.connect(path)) as db:
                rows = db.execute("SELECT voltage, calibration FROM samples ORDER BY id").fetchall()
            self.assertEqual(rows, [(16, 1.0), (16.32, 1.02)])

    def test_adc_selects_and_locks_each_channel(self):
        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / "adc.lock"
            lock_path.touch()
            bus = mock.Mock()
            bus.read_i2c_block_data.return_value = [0x10, 0x00]
            fcntl = types.SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=mock.Mock())
            smbus = types.SimpleNamespace(SMBus=mock.Mock(return_value=bus))
            with mock.patch.object(ads1115, "LOCK_PATH", str(lock_path)), \
                    mock.patch.dict(sys.modules, {"fcntl": fcntl, "smbus": smbus}), \
                    mock.patch.object(ads1115.time, "sleep"):
                self.assertEqual(ads1115.read_raw(0), 4096)
                self.assertEqual(ads1115.read_raw(1), 4096)
            self.assertEqual(fcntl.flock.call_count, 2)
            self.assertEqual(bus.write_i2c_block_data.call_args_list, [
                mock.call(0x48, 1, [0xC3, 0x80]),
                mock.call(0x48, 1, [0xD3, 0x80]),
            ])
            self.assertEqual(bus.close.call_count, 2)

    def test_pi_sensor_cgi_reports_independent_errors(self):
        helper = types.SimpleNamespace(light_voltage=mock.Mock(side_effect=OSError("ADC unavailable")),
                                       light_level=mock.Mock(),
                                       pack_voltage=mock.Mock(side_effect=OSError("Pack input unavailable")))
        logger = types.SimpleNamespace(
            boot_id=lambda: "boot", database_path=lambda: "history",
            history=mock.Mock(side_effect=RuntimeError("Logger has no data")),
        )
        gate = types.SimpleNamespace(require_access=lambda kind: True)
        with mock.patch.dict(sys.modules, {"ads1115": helper, "battery_voltage": logger,
                                          "security_gate": gate}), \
                mock.patch.dict(os.environ, {"REQUEST_METHOD": "GET"}), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            runpy.run_path(str(ROOT / "cgi-bin" / "pi-sensors.cgi"), run_name="__main__")
        payload = json.loads(output.getvalue().split("\n\n", 1)[1])
        self.assertIsNone(payload["light"])
        self.assertIsNone(payload["battery"])
        self.assertIn("ADC unavailable", payload["light_error"])
        self.assertIn("Pack input unavailable", payload["pack_error"])
        self.assertIn("Logger has no data", payload["battery_error"])


if __name__ == "__main__":
    unittest.main()
