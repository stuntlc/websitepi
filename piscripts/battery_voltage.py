#!/usr/bin/env python3
"""Record pack voltage independently of the sensor dashboard."""
import math
import os
from pathlib import Path
from contextlib import closing
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cgi-bin"))
from websitepi_paths import log_directory
import ads1115
from ads1115 import pack_voltage

MAX_SAMPLES = 10080
DISPLAY_SAMPLES = 1440
STALE_SECONDS = 180


def database_path():
    return os.path.join(log_directory(str(ROOT)), "battery-voltage.sqlite3")


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()


def record(path, voltage, boot, uptime, timestamp, calibration=None):
    if calibration is None:
        calibration = ads1115.VOLTAGE_CALIBRATION
    if (not math.isfinite(voltage) or voltage < 0 or
            not math.isfinite(calibration) or calibration <= 0):
        raise ValueError("Invalid pack voltage")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS samples (
            id INTEGER PRIMARY KEY, boot TEXT NOT NULL, uptime REAL NOT NULL,
            timestamp REAL NOT NULL, voltage REAL NOT NULL, calibration REAL NOT NULL DEFAULT 1.0)""")
        columns = {row[1] for row in db.execute("PRAGMA table_info(samples)")}
        if "calibration" not in columns:
            db.execute("ALTER TABLE samples ADD COLUMN calibration REAL NOT NULL DEFAULT 1.0")
        db.execute("INSERT INTO samples (boot, uptime, timestamp, voltage, calibration) VALUES (?, ?, ?, ?, ?)",
                   (boot, uptime, timestamp, voltage, calibration))
        db.execute("DELETE FROM samples WHERE id <= (SELECT id FROM samples "
                   "ORDER BY id DESC LIMIT 1 OFFSET ?)", (MAX_SAMPLES,))


def history(path, current_boot, current_uptime):
    if not os.path.isfile(path):
        raise RuntimeError("Voltage logger has not recorded a sample")
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(samples)")}
        calibration_column = "calibration" if "calibration" in columns else "1.0"
        rows = db.execute("SELECT boot, uptime, timestamp, voltage, " + calibration_column + " FROM samples "
                          "ORDER BY id DESC LIMIT ?", (DISPLAY_SAMPLES,)).fetchall()
        if not rows:
            raise RuntimeError("Voltage logger has not recorded a sample")
        first = db.execute("SELECT uptime FROM samples WHERE boot = ? ORDER BY id LIMIT 1",
                           (current_boot,)).fetchone()
    corrected = []
    for boot, uptime, stamp, voltage, calibration in rows:
        if not math.isfinite(calibration) or calibration <= 0:
            raise ValueError("Invalid recorded voltage calibration")
        corrected.append((boot, uptime, stamp, voltage * ads1115.VOLTAGE_CALIBRATION / calibration))
    latest = corrected[0]
    age = current_uptime - latest[1] if latest[0] == current_boot else None
    fresh = age is not None and 0 <= age <= STALE_SECONDS
    elapsed = latest[1] - first[0] if first and latest[0] == current_boot else None
    return {
        "voltage": latest[3],
        "timestamp": latest[2],
        "fresh": fresh,
        "monitoring_seconds": elapsed if elapsed is not None and elapsed >= 0 else None,
        "samples": [
            {"boot": boot, "uptime": uptime, "timestamp": stamp, "voltage": voltage}
            for boot, uptime, stamp, voltage in reversed(corrected)
        ],
    }


if __name__ == "__main__":
    try:
        record(database_path(), pack_voltage(), boot_id(), time.monotonic(), time.time())
    except (OSError, sqlite3.Error, ValueError) as error:
        print("Voltage logging failed: " + str(error), file=sys.stderr)
        raise SystemExit(1)
