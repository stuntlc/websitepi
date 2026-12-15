#!/usr/bin/env python3
"""Trusted dashboard access to the fixed Pi 5 EYE launcher."""
import json
import os
import socket

from security_access import authorized, same_origin


def respond(status, data):
    print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(data))


def request(action):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(30)
        connection.connect("/run/websitepi/eye.sock")
        connection.sendall((action + "\n").encode("ascii"))
        with connection.makefile("rb") as stream:
            line = stream.readline(100001)
    if len(line) > 100000 or not line.endswith(b"\n"):
        raise ValueError("Invalid EYE bridge response.")
    data = json.loads(line)
    if not isinstance(data, dict) or type(data.get("ok")) is not bool:
        raise ValueError("Invalid EYE bridge response.")
    return data


def main():
    try:
        if not same_origin() or not authorized():
            respond("403 Forbidden", {"ok": False, "error": "Trusted device required."})
            return
        method = os.environ.get("REQUEST_METHOD", "")
        if method not in ("GET", "POST"):
            respond("405 Method Not Allowed", {"ok": False, "error": "Use GET or POST."})
            return
        if method == "POST" and not os.environ.get("HTTP_ORIGIN"):
            respond("403 Forbidden", {"ok": False, "error": "A same-origin browser request is required."})
            return
        if os.environ.get("QUERY_STRING") or int(os.environ.get("CONTENT_LENGTH") or "0") != 0:
            raise ValueError("No parameters accepted.")
        data = request("start" if method == "POST" else "status")
        respond("200 OK" if data["ok"] else "503 Service Unavailable", data)
    except ValueError as error:
        respond("400 Bad Request", {"ok": False, "error": str(error)})
    except OSError as error:
        respond("503 Service Unavailable", {"ok": False, "error": str(error)})


if __name__ == "__main__":
    main()
