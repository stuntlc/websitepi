#!/usr/bin/env python3
"""Live phone sensor/system snapshot over adb, returned as JSON for the sensors dashboard."""
import json
import math
import os
import re
import subprocess
import time

from websitepi_paths import log_directory

ADB = os.environ.get("ADB", "adb")
PHONE_ADB_SERIAL = os.environ.get("PHONE_ADB_SERIAL", "SOEUDQIBF6ZLXK75")
SENSOR_HELPER = "/data/local/tmp/websitepi-sensors.dex"


def respond(payload, status=None):
    if status:
        print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print()
    print(json.dumps(payload))


def run_adb(args, timeout=10):
    return subprocess.run(
        [ADB, "-s", PHONE_ADB_SERIAL, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


NUM = r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
VECTOR_PATTERNS = [
    re.compile(r"\[\s*(" + NUM + r")\s*,\s*(" + NUM + r")\s*,\s*(" + NUM + r")\s*\]"),
    re.compile(r"<\s*(" + NUM + r")\s*,\s*(" + NUM + r")\s*,\s*(" + NUM + r")\s*>"),
    re.compile(r"x\s*[:=]\s*(" + NUM + r")[^0-9\-]+y\s*[:=]\s*(" + NUM + r")[^0-9\-]+z\s*[:=]\s*(" + NUM + r")", re.IGNORECASE),
]
SCALAR_PATTERNS = [
    re.compile(r"\[\s*(" + NUM + r")\s*\]"),
    re.compile(r"value[s]?\s*[:=]\s*(" + NUM + r")", re.IGNORECASE),
]


def extract_reading(text, label, vector=True, lookahead=8):
    """Scan for the sensor's name and pull the freshest numeric reading near it.

    Different Android/vendor builds format "dumpsys sensorservice" differently
    (bracketed vectors, angle-bracket vectors, or x=/y=/z= tuples), so try each
    shape and keep the last (most recent) match found in the whole dump.
    """
    lines = text.splitlines()
    lower_label = label.lower()
    patterns = VECTOR_PATTERNS if vector else SCALAR_PATTERNS
    best = ""
    event_header = re.compile(r"^\s*(.+?):\s+last\s+\d+\s+events\s*$", re.IGNORECASE)
    event_label = ""
    for index, line in enumerate(lines):
        header = event_header.match(line)
        if header:
            event_label = header.group(1).strip().lower()
            continue
        if event_label == lower_label:
            event = re.match(r"^\s*\d+\s+\(ts=[^)]+\)\s*(.*)$", line)
            if event:
                values = re.findall(NUM, event.group(1))
                required = 3 if vector else 1
                if len(values) >= required:
                    best = ", ".join(values[:required])
            continue
        event_label = ""
        if lower_label not in line.lower():
            continue
        window = "\n".join(lines[index:index + lookahead])
        for pattern in patterns:
            match = pattern.search(window)
            if match:
                best = ", ".join(match.groups())
                break
    return best


def first_number(text):
    match = re.search(r"-?\d+(\.\d+)?", text or "")
    return match.group(0) if match else ""


def last_event_time(text, label):
    header = re.compile(r"^\s*(.+?):\s+last\s+\d+\s+events\s*$", re.IGNORECASE)
    event = re.compile(r"^\s*\d+\s+\(ts=[^)]*\bwall=(\d{2}:\d{2}:\d{2}(?:\.\d+)?)\)")
    in_sensor = False
    latest = ""
    for line in text.splitlines():
        match = header.match(line)
        if match:
            in_sensor = match.group(1).strip().lower() == label.lower()
        elif in_sensor:
            match = event.match(line)
            if not match:
                in_sensor = False
            else:
                latest = match.group(1)
    return latest


def read_phone_sensors():
    result = run_adb([
        "shell", "CLASSPATH=" + SENSOR_HELPER,
        "app_process", "/system/bin", "WebsitePiSensors",
    ])
    if result.returncode:
        raise RuntimeError("phone sensor helper failed; install the helper and check ADB access")
    prefix = "WEBSITEPI_SENSORS="
    lines = [line[len(prefix):] for line in result.stdout.splitlines() if line.startswith(prefix)]
    if len(lines) != 1:
        raise RuntimeError("phone sensor helper returned no valid result")
    try:
        data = json.loads(lines[0])
    except ValueError as error:
        raise RuntimeError("phone sensor helper returned invalid JSON") from error
    if not isinstance(data, dict):
        raise RuntimeError("phone sensor helper returned invalid data")
    return data


def valid_values(value, count):
    return (isinstance(value, list) and len(value) == count and
            all(type(item) in (int, float) and math.isfinite(item) for item in value))


try:
    sensor_dump = run_adb(["shell", "dumpsys", "sensorservice"])
    if sensor_dump.returncode:
        raise RuntimeError(sensor_dump.stderr.strip() or "sensorservice dump failed")
    sensors = sensor_dump.stdout
except (OSError, subprocess.TimeoutExpired, RuntimeError) as error:
    respond({"ok": False, "error": "adb command failed: " + str(error)}, "502 Bad Gateway")
    raise SystemExit

sensor_warnings = []
accelerometer = ""
proximity = ""
proximity_max_range = None
try:
    phone_sensors = read_phone_sensors()
    accel_values = phone_sensors.get("accelerometer")
    if valid_values(accel_values, 3):
        accelerometer = ", ".join(format(value, ".6g") for value in accel_values)
    else:
        sensor_warnings.append("accelerometer: no reading")
    prox_values = phone_sensors.get("proximity")
    max_range = phone_sensors.get("proximity_max_range")
    if (valid_values(prox_values, 1) and type(max_range) in (int, float) and
            math.isfinite(max_range) and max_range > 0):
        proximity = format(prox_values[0], ".6g")
        proximity_max_range = max_range
    else:
        sensor_warnings.append("proximity: no reading or range")
except (OSError, subprocess.TimeoutExpired, RuntimeError) as error:
    sensor_warnings.append(str(error))

try:
    battery_dump = run_adb(["shell", "dumpsys", "battery"]).stdout
    thermal = run_adb(["shell", "cat", "/sys/class/thermal/thermal_zone0/temp"]).stdout.strip()
    wifi_dump = run_adb(["shell", "dumpsys", "wifi"]).stdout
    bt_dump = run_adb(["shell", "dumpsys", "bluetooth_manager"]).stdout
except (OSError, subprocess.TimeoutExpired) as error:
    respond({"ok": False, "error": "adb command failed: " + str(error)}, "502 Bad Gateway")
    raise SystemExit

battery_match = re.search(r"level:\s*(-?\d+)", battery_dump, re.IGNORECASE)
wifi_values = re.findall(r"\b(?:m?RSSI)\s*[:=]\s*(-?\d+)\b", wifi_dump, re.IGNORECASE)
wifi_rssi = next((value for value in reversed(wifi_values) if -127 <= int(value) < 0), "")
bt_match = re.search(r"enabled:?\s*(true|false)", bt_dump, re.IGNORECASE)

try:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(log_directory(root), "sensors-debug.log"), "w", encoding="utf-8") as debug_file:
        debug_file.write(sensors)
except OSError:
    pass

respond({
    "ok": True,
    "timestamp": int(time.time()),
    "accelerometer": accelerometer,
    "gyroscope": extract_reading(sensors, "gyroscope", vector=True),
    "light": extract_reading(sensors, "light", vector=False),
    "light_last_event": last_event_time(sensors, "light"),
    "proximity": proximity,
    "proximity_max_range": proximity_max_range,
    "sensor_warnings": sensor_warnings,
    "orientation": extract_reading(sensors, "orientation", vector=True),
    "battery": battery_match.group(1) if battery_match else "",
    "thermal": first_number(thermal),
    "wifi_rssi": wifi_rssi,
    "bluetooth_enabled": bt_match.group(1).lower() if bt_match else "",
})
