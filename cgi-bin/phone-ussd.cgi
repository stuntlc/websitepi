#!/usr/bin/env python3
"""Read the Orange prepaid data response and dismiss its USSD dialog."""
import json
import os
import re
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from phone_lock import phone_lock
from device_status import fm_state
from sim_balance import INTERVAL, parse_balance, read_state, update_state


PHONE_PACKAGE = "com.android.phone"
USSD_URI = "tel:%23123%2A1%23"
VIDEO_STATE = "/tmp/websitepi-video-rotation.json"


class CheckDeferred(RuntimeError):
    pass


def adb(*args):
    command = [os.environ.get("ADB", "adb")]
    serial = os.environ.get("PHONE_ADB_SERIAL")
    if serial:
        command.extend(["-s", serial])
    result = subprocess.run(command + list(args), capture_output=True, text=True, timeout=30)
    if result.returncode or (args[:3] == ("shell", "am", "start") and
                             ("Error:" in result.stdout or "Error:" in result.stderr)):
        raise RuntimeError((result.stderr or result.stdout).strip() or "ADB command failed.")
    return result.stdout


def phone_ui():
    output = adb("exec-out", "uiautomator", "dump", "/dev/tty")
    start = output.find("<?xml")
    end = output.find("</hierarchy>")
    if start < 0 or end < 0:
        raise RuntimeError("Could not read the phone screen.")
    return ET.fromstring(output[start:end + len("</hierarchy>")])


def phone_dialog(root):
    nodes = [node for node in root.iter("node") if node.get("package") == PHONE_PACKAGE]
    messages = [node.get("text", "").strip() for node in nodes
                if node.get("resource-id") == "android:id/message"]
    if len(messages) > 1:
        raise RuntimeError("Multiple phone dialogs are visible.")
    return (messages[0], nodes) if messages else (None, nodes)


def request_pending(message):
    return message.lower().startswith("ussd code running")


def close_dialog():
    deadline = time.monotonic() + 25
    clear_checks = 0
    while time.monotonic() < deadline:
        message, nodes = phone_dialog(phone_ui())
        if message is None:
            clear_checks += 1
            if clear_checks == 2:
                return
        elif request_pending(message):
            clear_checks = 0
        else:
            clear_checks = 0
            buttons = [node for node in nodes
                       if node.get("clickable") == "true" and
                       ((node.get("resource-id") == "android:id/button2" and
                         node.get("text", "").strip().lower() == "cancel") or
                        (node.get("resource-id") == "android:id/button1" and
                         node.get("text", "").strip().lower() == "ok" and
                         "invalid mmi code" in message.lower()))]
            if len(buttons) != 1:
                raise RuntimeError("Cannot safely identify the USSD close button.")
            bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", buttons[0].get("bounds", ""))
            if not bounds:
                raise RuntimeError("Invalid USSD close button bounds.")
            left, top, right, bottom = map(int, bounds.groups())
            if right <= left or bottom <= top:
                raise RuntimeError("Invalid USSD close button bounds.")
            adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))
        time.sleep(1)
    raise RuntimeError("USSD dialog did not close.")


def require_idle_phone():
    try:
        os.stat(VIDEO_STATE)
    except FileNotFoundError:
        pass
    else:
        raise CheckDeferred("Phone video is active.")
    try:
        fm_active = fm_state()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        raise CheckDeferred("Cannot verify FM state: " + str(error)) from error
    if fm_active:
        raise CheckDeferred("FM radio is active.")
    activity = adb("shell", "dumpsys", "activity", "activities")
    resumed = re.findall(r"topResumedActivity=ActivityRecord\{[^\n]*?\s([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)", activity)
    home = adb("shell", "cmd", "package", "resolve-activity", "--brief",
               "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME").strip().splitlines()
    if len(resumed) != 1 or not home or resumed[0] != home[-1]:
        raise CheckDeferred("Phone is not on its home screen.")
    package, activity_name = home[-1].split("/", 1)
    home_component = package + "/" + (package + activity_name if activity_name.startswith(".") else activity_name)
    windows = adb("shell", "dumpsys", "window")
    focus = re.findall(r"(?m)^\s*mCurrentFocus=Window\{[^\n]*?\s([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)\}", windows)
    if len(focus) != 1 or focus[0] != home_component:
        raise CheckDeferred("Another window is on the phone screen.")
    power = adb("shell", "dumpsys", "power")
    trust = adb("shell", "dumpsys", "trust")
    if not re.search(r"\bmWakefulness=Awake\b", power) or not re.search(
            r"(?m)^\s*User .*?\(current\):.*\bdeviceLocked=0\b", trust):
        raise CheckDeferred("Phone screen is locked, asleep or its state is unknown.")


def read_balance(only_when_idle=False):
    with phone_lock():
        if only_when_idle:
            require_idle_phone()
        message, _ = phone_dialog(phone_ui())
        if message is not None:
            raise RuntimeError("A phone dialog is already open; close it before checking balance.")
        error = None
        balance = None
        try:
            try:
                adb("shell", "am", "start", "-a", "android.intent.action.CALL", "-d", USSD_URI)
                deadline = time.monotonic() + 35
                while time.monotonic() < deadline:
                    message, _ = phone_dialog(phone_ui())
                    if message and not request_pending(message):
                        lines = [line.strip() for line in message.splitlines()
                                 if re.match(r"^(?:option\s*:\s*)?data\s*[, :]", line.strip(), re.I)]
                        if len(lines) != 1:
                            raise RuntimeError("Orange returned an unexpected response; no data balance was read.")
                        balance = re.sub(r"^option\s*:\s*", "", lines[0], flags=re.I)
                        break
                    time.sleep(1)
                if balance is None:
                    raise RuntimeError("Orange did not respond in time; a delayed phone dialog may still appear.")
            except (OSError, RuntimeError, subprocess.TimeoutExpired, ET.ParseError) as exc:
                error = exc
        finally:
            try:
                close_dialog()
            except (OSError, RuntimeError, subprocess.TimeoutExpired, ET.ParseError) as exc:
                detail = "Could not verify that the USSD dialog closed: " + str(exc)
                if error is not None:
                    detail = str(error) + " " + detail
                raise RuntimeError(detail) from exc
        if error is not None:
            raise RuntimeError(str(error)) from error
        return balance


def check_and_save():
    try:
        balance = read_balance(only_when_idle=True)
        remaining = parse_balance(balance)
    except CheckDeferred as error:
        return update_state({"status": "deferred", "error": str(error)})
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired, ET.ParseError) as error:
        return update_state({"status": "error", "error": str(error), "last_attempt": int(time.time())})
    checked = int(time.time())
    return update_state({"remaining_gb": remaining, "source": "carrier", "checked_at": checked,
                         "last_attempt": checked, "status": "ok", "error": ""})


def scheduled():
    state = read_state()
    if time.time() - state["last_attempt"] >= INTERVAL:
        state = check_and_save()
        if state["status"] in ("error", "deferred"):
            print("SIM check {}: {}".format(state["status"], state["error"]), file=sys.stderr)


def main():
    method = os.environ.get("REQUEST_METHOD")
    if method not in ("GET", "POST"):
        respond({"ok": False, "error": "Use GET or POST."}, "405 Method Not Allowed")
        return
    origin = os.environ.get("HTTP_ORIGIN")
    if os.environ.get("HTTP_SEC_FETCH_SITE") == "cross-site" or (
            origin and (urlsplit(origin).scheme not in ("http", "https") or
                        urlsplit(origin).netloc.lower() != os.environ.get("HTTP_HOST", "").lower())):
        respond({"ok": False, "error": "Cross-origin requests are not allowed."}, "403 Forbidden")
        return

    from security_gate import require_access
    if not require_access("json"):
        return

    try:
        state = read_state() if method == "GET" else check_and_save()
    except (OSError, ValueError) as error:
        respond({"ok": False, "error": "SIM balance unavailable: " + str(error)}, "500 Internal Server Error")
        return
    respond({"ok": True, "balance": state})


def respond(payload, status=None):
    if status:
        print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(payload))


if __name__ == "__main__":
    def interrupted(signum, frame):
        raise RuntimeError("SIM check was interrupted.")

    signal.signal(signal.SIGTERM, interrupted)
    if sys.argv[1:] == ["--scheduled"]:
        scheduled()
    elif sys.argv[1:] == ["--initialize-pending"]:
        update_state({}, seed=True)
    else:
        main()
