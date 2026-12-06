#!/usr/bin/env python3
"""Authorized status and requests for the coordinated power menu."""
import json
import os
from pathlib import Path
import re
import socket
import sys
import time
from urllib.parse import parse_qs

from security_access import authorized, same_origin

SOCKET = "/run/websitepi/power.sock"
STATUS = Path("/var/lib/websitepi-power/status.json")


def respond(status, payload):
    print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(payload))


def read_status():
    try:
        with STATUS.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {"stage": "idle", "message": "No power sequence has been started.", "running": False}
    if not isinstance(data, dict) or not isinstance(data.get("running"), bool) or \
            not isinstance(data.get("message"), str) or not isinstance(data.get("boot"), str) or \
            type(data.get("updated")) not in (int, float):
        raise ValueError("Invalid power sequence status.")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    if data["running"] and data["boot"] != boot:
        data["running"] = False
        data["stage"] = "interrupted"
        data["message"] = "Pi 2 restarted; the previous sequence's final result is not confirmed."
    elif data["running"] and time.time() - data["updated"] > 900:
        data["running"] = False
        data["stage"] = "interrupted"
        data["message"] = "The sequence status is stale. Inspect the service log before retrying."
    return data


def request_action(action):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(20)
            connection.connect(SOCKET)
            connection.sendall((action + "\n").encode("ascii"))
            with connection.makefile("rb") as stream:
                line = stream.readline(2049)
    except OSError as error:
        raise RuntimeError("Could not confirm the request: " + str(error) +
                           "; check status before retrying.") from error
    if not line.endswith(b"\n") or len(line) > 2048:
        raise RuntimeError("The power service returned an invalid response; check status before retrying.")
    result = json.loads(line.decode("utf-8"))
    if not isinstance(result, dict) or not isinstance(result.get("ok"), bool):
        raise RuntimeError("The power service returned an invalid response; check status before retrying.")
    return result


def main():
    try:
        if not same_origin() or not authorized():
            respond("403 Forbidden", {"ok": False, "error": "Trusted device required."})
            return
        method = os.environ.get("REQUEST_METHOD", "")
        if method == "GET":
            respond("200 OK", {"ok": True, "status": read_status(), "server_time": time.time()})
            return
        if method != "POST":
            respond("405 Method Not Allowed", {"ok": False, "error": "Use GET or POST."})
            return
        if not os.environ.get("HTTP_ORIGIN"):
            respond("403 Forbidden", {"ok": False, "error": "A same-origin browser request is required."})
            return
        length = int(os.environ.get("CONTENT_LENGTH", "0"))
        if not 0 < length <= 128 or os.environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower() != \
                "application/x-www-form-urlencoded":
            raise ValueError("Invalid request.")
        form = parse_qs(sys.stdin.read(length), keep_blank_values=True, strict_parsing=True)
        if set(form) != {"action"} or len(form["action"]) != 1 or \
                not re.fullmatch(r"[a-z0-9-]{1,32}", form["action"][0]):
            raise ValueError("Invalid action.")
        result = request_action(form["action"][0])
        respond("200 OK" if result["ok"] else "409 Conflict", result)
    except ValueError as error:
        respond("400 Bad Request", {"ok": False, "error": str(error)})
    except (OSError, RuntimeError) as error:
        respond("503 Service Unavailable", {"ok": False, "error": str(error)})


if __name__ == "__main__":
    main()
