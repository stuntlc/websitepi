"""Tests for the phone sensor snapshot CGI."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "cgi-bin" / "sensors.cgi"


class SensorCgiTests(unittest.TestCase):
    def request(self, helper, helper_status=0, sensor_dump=None):
        def run(command, **kwargs):
            if command[-1] == "WebsitePiSensors":
                return subprocess.CompletedProcess(command, helper_status, helper, "helper failed")
            output = {
                "sensorservice": sensor_dump if sensor_dump is not None else
                    "ACCELEROMETER: last 1 events\n  1 (ts=1) 99, 99, 99,\n",
                "battery": "level: 55\n",
                "/sys/class/thermal/thermal_zone0/temp": "25000\n",
                "wifi": "",
                "bluetooth_manager": "",
            }.get(command[-1], "")
            return subprocess.CompletedProcess(command, 0, output, "")

        with tempfile.TemporaryDirectory() as logs, \
                mock.patch.dict(os.environ, {"WEBSITEPI_LOG_DIR": logs}), \
                mock.patch("subprocess.run", side_effect=run), \
                mock.patch.object(sys, "path", [str(ROOT / "cgi-bin")] + sys.path), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            runpy.run_path(str(SCRIPT), run_name="__main__")
        return json.loads(output.getvalue().split("\n\n", 1)[1])

    def test_reads_fresh_helper_values_and_range(self):
        payload = self.request('WEBSITEPI_SENSORS={"accelerometer":[1,2.5,-3],'
                               '"proximity":[0],"proximity_max_range":1}\n')
        self.assertEqual(payload["accelerometer"], "1, 2.5, -3")
        self.assertEqual(payload["proximity"], "0")
        self.assertEqual(payload["proximity_max_range"], 1)
        self.assertEqual(payload["sensor_warnings"], [])
        self.assertEqual(payload["battery"], "55")

    def test_missing_or_invalid_readings_do_not_reuse_dump(self):
        payload = self.request('WEBSITEPI_SENSORS={"proximity":[1],"proximity_max_range":0}\n')
        self.assertEqual(payload["accelerometer"], "")
        self.assertEqual(payload["proximity"], "")
        self.assertEqual(len(payload["sensor_warnings"]), 2)

    def test_helper_failure_and_invalid_output_are_reported(self):
        for output, status in (("", 1), ("not JSON", 0), ("WEBSITEPI_SENSORS=[]", 0)):
            with self.subTest(output=output, status=status):
                payload = self.request(output, status)
                self.assertEqual(payload["accelerometer"], "")
                self.assertEqual(payload["proximity"], "")
                self.assertTrue(payload["sensor_warnings"])

    def test_light_event_time_uses_latest_light_event_not_next_sensor(self):
        dump = ("LIGHT: last 2 events\n"
                "  1 (ts=10.0, wall=12:01:02.123) 3.00, 0.00, 0.00,\n"
                "  2 (ts=11.0, wall=12:01:03.456) 0.00, 0.00, 0.00,\n"
                "PROXIMITY: last 1 events\n"
                "  1 (ts=12.0, wall=12:02:00.789) 1.00, 0.00, 0.00,\n")
        payload = self.request("WEBSITEPI_SENSORS={}", sensor_dump=dump)
        self.assertEqual(payload["light"], "0.00")
        self.assertEqual(payload["light_last_event"], "12:01:03.456")

    def test_missing_light_event_has_no_timestamp(self):
        payload = self.request("WEBSITEPI_SENSORS={}")
        self.assertEqual(payload["light_last_event"], "")


if __name__ == "__main__":
    unittest.main()
