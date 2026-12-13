"""Tests for the weather CGI and its forecast command."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.name == "nt", "Weather CGI requires a POSIX shell")
class MeteoTests(unittest.TestCase):
    def run_cgi(self, curl_script):
        with tempfile.TemporaryDirectory() as directory:
            curl = Path(directory) / "curl"
            curl.write_text("#!/bin/sh\n" + curl_script, encoding="utf-8")
            curl.chmod(0o755)
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ["PATH"])
            return subprocess.run(
                ["sh", str(ROOT / "cgi-bin" / "meteo.cgi")],
                env=env, capture_output=True, text=True, check=True,
            ).stdout

    def test_full_forecast_is_plain_text_and_bounded(self):
        result = self.run_cgi(
            """if [ "$*" != "-fsS --connect-timeout 5 --max-time 15 https://v2.wttr.in/" ]; then
  echo "missing timeout or full forecast URL" >&2
  exit 1
fi
printf '\\033[32mSunny & warm 🌒\\033[0m\\nSunrise: 08:00 | Sunset: 16:00\\n'
"""
        )
        self.assertEqual(
            result,
            "Content-Type: text/plain; charset=utf-8\n\n"
            "Sunny & warm 🌒\nSunrise: 08:00 | Sunset: 16:00\n",
        )

    def test_failure_is_reported_as_bad_gateway(self):
        result = self.run_cgi('echo "connection timed out" >&2\nexit 28\n')
        self.assertTrue(result.startswith("Status: 502 Bad Gateway\n"))
        self.assertIn("Weather unavailable: connection timed out", result)


if __name__ == "__main__":
    unittest.main()
