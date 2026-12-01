#!/usr/bin/env python3
"""Return recent Realtek Wi-Fi events to an authorized device."""
import json
import os

from realtek_log import read_events
from security_access import authorized, same_origin


def respond(status, payload):
    print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(payload))


def main():
    try:
        if not same_origin() or not authorized():
            respond("403 Forbidden", {"ok": False, "error": "Trusted device required."})
            return
        if os.environ.get("REQUEST_METHOD", "") != "GET":
            respond("405 Method Not Allowed", {"ok": False, "error": "Use GET."})
            return
        respond("200 OK", {"ok": True, "events": read_events()})
    except (OSError, ValueError, RuntimeError) as error:
        respond("503 Service Unavailable", {"ok": False, "error": "Router log unavailable: " + str(error)})


if __name__ == "__main__":
    main()
