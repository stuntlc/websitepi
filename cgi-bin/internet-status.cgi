#!/usr/bin/env python3
"""Expose authorized, read-only internet route status."""
import json
import os
import socket

from security_access import authorized, same_origin


def respond(status, payload):
    print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(payload))


def read_status():
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(40)
        connection.connect("/run/websitepi/internet-status.sock")
        with connection.makefile("rb") as stream:
            line = stream.readline(131073)
    if not line.endswith(b"\n") or len(line) > 131072:
        raise ValueError("Invalid route status response.")
    result = json.loads(line.decode("utf-8"))
    if not isinstance(result, dict) or result.get("ok") is not True or not isinstance(result.get("devices"), dict):
        raise ValueError("Invalid route status response.")
    return result


def main():
    try:
        if not same_origin() or not authorized():
            respond("403 Forbidden", {"ok": False, "error": "Trusted device required."})
        elif os.environ.get("REQUEST_METHOD", "") != "GET":
            respond("405 Method Not Allowed", {"ok": False, "error": "Use GET."})
        else:
            respond("200 OK", read_status())
    except (OSError, UnicodeError, ValueError) as error:
        respond("503 Service Unavailable", {"ok": False, "error": str(error)})


if __name__ == "__main__":
    main()
