#!/usr/bin/env python3
"""Run a bounded traceroute to Google for authorized dashboard users."""
import fcntl
import json
import os
from pathlib import Path
import subprocess

from security_access import authorized, same_origin
from websitepi_paths import log_directory


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def respond(status, payload):
    print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(payload))


def traceroute():
    lock_path = Path(log_directory(ROOT)) / "internet-trace.lock"
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("A traceroute is already running.") from error
        try:
            result = subprocess.run(
                ["/usr/bin/traceroute", "-4", "-n", "-m", "15", "-q", "1", "-w", "1", "google.com"],
                capture_output=True, text=True, timeout=23,
            )
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Traceroute or DNS lookup timed out.") from error
        output = (result.stdout + result.stderr).strip()[:12000]
        if result.returncode:
            raise RuntimeError("Traceroute failed (exit %d): %s" %
                               (result.returncode, output or "no diagnostic output"))
        if not output:
            raise RuntimeError("Traceroute returned no output.")
        return output


def main():
    try:
        if not same_origin() or not authorized():
            respond("403 Forbidden", {"ok": False, "error": "Trusted device required."})
        elif os.environ.get("REQUEST_METHOD", "") != "POST":
            respond("405 Method Not Allowed", {"ok": False, "error": "Use POST."})
        elif not os.environ.get("HTTP_ORIGIN"):
            respond("403 Forbidden", {"ok": False, "error": "A same-origin browser request is required."})
        elif int(os.environ.get("CONTENT_LENGTH", "0")) != 0:
            respond("400 Bad Request", {"ok": False, "error": "Unexpected request body."})
        else:
            respond("200 OK", {"ok": True, "output": traceroute()})
    except ValueError as error:
        respond("400 Bad Request", {"ok": False, "error": str(error)})
    except (OSError, RuntimeError) as error:
        respond("503 Service Unavailable", {"ok": False, "error": str(error)})


if __name__ == "__main__":
    main()
