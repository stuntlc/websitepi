#!/usr/bin/env python3
"""Batch Wi-Fi association alerts without enabling the alert service."""
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "cgi-bin"))
from realtek_log import read_events
from websitepi_paths import log_directory


WINDOW = 15 * 60
DAY = 24 * 60 * 60
DAILY_MAX = 25
MAC = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


def new_state():
    return {"version": 1, "boot": None, "uptime": 0, "last_log": None,
            "window": None, "outbox": [], "attempts": []}


def load_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save_state(path, state):
    directory = os.path.dirname(path)
    fd, temporary = tempfile.mkstemp(prefix=".wifi-alert-", dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def validate_state(state):
    if not isinstance(state, dict) or set(state) != {
            "version", "boot", "uptime", "last_log", "window", "outbox", "attempts"}:
        raise ValueError("Invalid Wi-Fi alert state.")
    if state["version"] != 1 or (state["boot"] is not None and
                                  not isinstance(state["boot"], str)):
        raise ValueError("Invalid Wi-Fi alert state.")
    if type(state["uptime"]) is not int or state["uptime"] < 0:
        raise ValueError("Invalid Wi-Fi alert uptime.")
    if not isinstance(state["outbox"], list) or len(state["outbox"]) > 1000 or any(
            not isinstance(text, str) or not text or len(text) > 160 or
            not text.isascii() or any(ord(char) < 32 for char in text)
            for text in state["outbox"]):
        raise ValueError("Invalid Wi-Fi alert outbox.")
    if not isinstance(state["attempts"], list) or len(state["attempts"]) > DAILY_MAX or any(
            not isinstance(entry, dict) or set(entry) != {"boot", "uptime"} or
            not isinstance(entry["boot"], str) or type(entry["uptime"]) is not int or
            entry["uptime"] < 0 for entry in state["attempts"]):
        raise ValueError("Invalid Wi-Fi alert attempt history.")
    log = state["last_log"]
    if log is not None and (not isinstance(log, list) or len(log) > 100 or any(
            not isinstance(item, list) or len(item) != 4 or
            any(not isinstance(value, str) for value in item) for item in log)):
        raise ValueError("Invalid Wi-Fi alert log cursor.")
    window = state["window"]
    if window is not None and (not isinstance(window, dict) or set(window) != {
            "start", "count", "macs", "warned"} or type(window["start"]) is not int or
            window["start"] < 0 or type(window["count"]) is not int or window["count"] < 1 or
            not isinstance(window["macs"], list) or len(window["macs"]) > 3 or
            any(not isinstance(mac, str) or not MAC.fullmatch(mac) for mac in window["macs"]) or
            type(window["warned"]) is not bool):
        raise ValueError("Invalid Wi-Fi alert window.")


def finish_window(state):
    window = state["window"]
    if window and window["count"] > 1:
        message = "Wi-Fi: %d additional association(s) in 15 minutes" % (window["count"] - 1)
        if window["macs"]:
            message += ": " + ", ".join(window["macs"])
        state["outbox"].append(message)
    state["window"] = None


def log_rows(events):
    rows = []
    for event in reversed(events):
        row = [event[key] for key in ("time", "radio", "mac", "message")]
        if any(not isinstance(value, str) for value in row) or not MAC.fullmatch(row[2]):
            raise ValueError("Invalid Wi-Fi log event.")
        rows.append(row)
    return rows


def observe(state, events, boot, uptime):
    validate_state(state)
    if not isinstance(boot, str) or not boot or type(uptime) is not int or uptime < 0:
        raise ValueError("Invalid boot or uptime.")
    if state["boot"] == boot and uptime < state["uptime"]:
        raise ValueError("Wi-Fi alert uptime moved backwards.")
    if state["boot"] is not None and state["boot"] != boot:
        finish_window(state)
    elif state["window"] and uptime - state["window"]["start"] >= WINDOW:
        finish_window(state)
    state["boot"], state["uptime"] = boot, uptime
    rows = log_rows(events)
    previous = state["last_log"]
    if previous is None:
        incoming = []
    elif not previous:
        incoming = rows
    else:
        overlap = next((size for size in range(min(len(previous), len(rows)), 0, -1)
                        if previous[-size:] == rows[:size]), 0)
        if not overlap:
            raise RuntimeError("Wi-Fi log continuity lost; review alert state before resuming.")
        incoming = rows[overlap:]
    state["last_log"] = rows
    for _, _, mac, message in incoming:
        if "is associated" not in message.lower() or "authentication successful" not in message.lower():
            continue
        if state["window"] is None:
            state["window"] = {"start": uptime, "count": 1, "macs": [], "warned": False}
            state["outbox"].append("Wi-Fi association: " + mac)
            continue
        window = state["window"]
        window["count"] += 1
        if mac not in window["macs"] and len(window["macs"]) < 3:
            window["macs"].append(mac)
        if window["count"] > 5 and not window["warned"]:
            state["outbox"].append("Warning: more than 5 Wi-Fi associations within 15 minutes.")
            window["warned"] = True
    validate_state(state)


def reserve_message(state, boot, uptime):
    validate_state(state)
    if state["boot"] != boot or uptime < state["uptime"]:
        raise ValueError("Wi-Fi alert clock was not observed.")
    attempts = state["attempts"]
    if any(entry["boot"] != boot for entry in attempts) and uptime < DAY:
        return None
    attempts[:] = [entry for entry in attempts
                   if entry["boot"] == boot and uptime - entry["uptime"] < DAY]
    if not state["outbox"] or len(attempts) >= DAILY_MAX:
        return None
    message = state["outbox"].pop(0)
    attempts.append({"boot": boot, "uptime": uptime})
    return message


def send_message(number, message):
    process = subprocess.Popen(
        ["/bin/bash", os.path.join(ROOT, "piscripts", "smsend"), number, message],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        process.communicate(timeout=60)
    except subprocess.TimeoutExpired as error:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
        raise RuntimeError("Wi-Fi SMS send timed out; the attempt was counted.") from error
    if process.returncode:
        raise RuntimeError("Wi-Fi SMS send failed; the attempt was counted.")


def initialize_state():
    directory = log_directory(ROOT)
    path = os.path.join(directory, "security-wifi-alerts-state.json")
    with open(path + ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(new_state(), handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    print("Initialized Wi-Fi alert state; historical events will not be sent.")


def run_once():
    directory = log_directory(ROOT)
    config = load_json(os.path.join(directory, "security-wifi-alerts.json"))
    if not isinstance(config, dict) or set(config) != {"enabled", "sms_number"} or type(config["enabled"]) is not bool:
        raise ValueError("Invalid Wi-Fi alert configuration.")
    if not config["enabled"]:
        print("Wi-Fi SMS alerts are disabled.")
        return
    number = config["sms_number"]
    if not isinstance(number, str) or not re.fullmatch(r"\+[1-9]\d{6,14}", number):
        raise ValueError("Invalid Wi-Fi alert phone number.")
    legacy = load_json(os.path.join(directory, "oui-config.json"))
    if not isinstance(legacy, dict) or legacy.get("sms_enabled"):
        raise RuntimeError("Disable legacy device SMS alerts before enabling Wi-Fi alerts.")
    path = os.path.join(directory, "security-wifi-alerts-state.json")
    with open(path + ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = load_json(path)
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as handle:
            boot = handle.read().strip()
        uptime = int(time.clock_gettime(time.CLOCK_BOOTTIME))
        observe(state, read_events(), boot, uptime)
        message = reserve_message(state, boot, uptime)
        save_state(path, state)
        if message is not None:
            send_message(number, message)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--initialize"]:
            initialize_state()
        elif sys.argv[1:]:
            raise ValueError("Use no arguments or --initialize.")
        else:
            run_once()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print("Wi-Fi SMS alerts: " + str(error), file=sys.stderr)
        raise SystemExit(1)
