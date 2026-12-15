#!/usr/bin/env python3
"""Request a short, experimental modem LED indication."""
import json
import os
import re
import shlex
import socket
import sys
from urllib.parse import parse_qs

from security_access import authorized, same_origin


LEDS = {
    "power": (0,), "downstream": (1,), "upstream": (2,), "online": (3,),
    "link": (4,), "voice1": (5,), "voice2": (6,), "battery": (7,),
    "downstream_blue": (8,), "upstream_blue": (9,), "link_blue": (10,),
    "all": tuple(range(11)),
}
MODES = {"off": 0, "on": 1, "slow": 2, "fast": 3}
FLASH_LEDS = {"voice1", "voice2", "battery", "downstream_blue", "upstream_blue", "link_blue"}
MAX_RESPONSE = 65536


def respond(status, payload):
    print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(payload))


def read_until(connection, marker, initial=b""):
    data = initial
    while marker not in data:
        chunk = connection.recv(4096)
        if not chunk:
            raise RuntimeError("Modem connection closed before the test completed.")
        data += chunk
        if len(data) > MAX_RESPONSE:
            raise RuntimeError("Modem response was too large.")
    return data


def led_test(led, mode):
    numbers = " ".join(str(number) for number in LEDS[led])
    state = MODES[mode]
    script = (
        "lock=/tmp/websitepi-modem-led.lock; "
        "if ! mkdir \"$lock\"; then echo __LED_BUSY__; exit 1; fi; "
        "armed=''; "
        "cleanup() { "
        "clean=0; for number in $armed; do "
        "/usr/sbin/ledd -m \"$number\" 0 || clean=1; done; "
        "rmdir \"$lock\"; removed=$?; "
        "printf '\\n__LED_CLEAN__%%s,%%s\\n' \"$clean\" \"$removed\"; }; "
        "trap cleanup EXIT; trap 'exit 1' HUP INT TERM; "
        "set -- $(pidof ledd); "
        "if [ \"$#\" -ne 1 ] || [ ! -r \"/proc/$1/status\" ]; then "
        "echo __LED_DAEMON_UNAVAILABLE__; exit 1; fi; "
        "if grep -q '^State:[[:space:]]*[Tt]' \"/proc/$1/status\"; then "
        "echo __LED_DAEMON_STOPPED__; exit 1; fi; "
        "for number in %s; do "
        "armed=\"$armed $number\"; /usr/sbin/ledd -m \"$number\" %d; result=$?; "
        "if [ \"$result\" -ne 0 ]; then exit \"$result\"; fi; done; sleep 5"
    ) % (numbers, state)
    command = ("echo __LED_BEGIN__; sh -c " + shlex.quote(script) +
               "; printf '\\n__LED_RESULT__%s\\n__LED_END__\\n' \"$?\"\r\n")
    with socket.create_connection(("10.0.0.1", 8888), timeout=8) as connection:
        connection.settimeout(20)
        read_until(connection, b"# ")
        connection.sendall(command.encode("ascii"))
        raw = read_until(connection, b"\n__LED_END__\r\n")
    text = raw.decode("utf-8", "replace").replace("\r", "")
    begin = text.find("\n__LED_BEGIN__\n")
    end = text.find("\n__LED_END__\n", begin + 1)
    if begin < 0 or end < 0:
        raise RuntimeError("Modem response was incomplete; the LED state is unknown.")
    output = text[begin:end]
    if "__LED_BUSY__" in output:
        raise RuntimeError("Another LED test is active or its lock was left behind.")
    if "__LED_DAEMON_UNAVAILABLE__" in output or "__LED_DAEMON_STOPPED__" in output:
        raise RuntimeError("The normal LED daemon is unavailable or paused; no test was started.")
    if not re.search(r"\n__LED_CLEAN__0,0\n", output) or not re.search(r"\n__LED_RESULT__0(?:\n|$)", output):
        raise RuntimeError("The LED test or cleanup failed; the LED state is unknown.")


def main():
    try:
        if not same_origin() or not authorized():
            respond("403 Forbidden", {"ok": False, "error": "Trusted device required."})
            return
        method = os.environ.get("REQUEST_METHOD", "")
        if method == "GET":
            respond("200 OK", {"ok": True})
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
        if set(form) != {"led", "mode"} or len(form["led"]) != 1 or len(form["mode"]) != 1:
            raise ValueError("Invalid LED request.")
        led, mode = form["led"][0], form["mode"][0]
        if led not in LEDS or mode not in MODES:
            raise ValueError("Unknown LED or mode.")
        if mode in {"slow", "fast"} and led not in FLASH_LEDS:
            raise ValueError("Flash mode has not been confirmed for that LED selection.")
        led_test(led, mode)
        respond("200 OK", {"ok": True, "message":
                "Test commands completed. The physical LED state was not verified."})
    except ValueError as error:
        respond("400 Bad Request", {"ok": False, "error": str(error)})
    except (OSError, RuntimeError) as error:
        respond("503 Service Unavailable", {"ok": False, "error":
                str(error) + " Check the modem before retrying."})


if __name__ == "__main__":
    main()
