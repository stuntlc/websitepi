#!/usr/bin/env python3
"""Return Pi light readings and recorded pack voltage history."""
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "piscripts"))
from ads1115 import light_level, light_voltage, pack_voltage
from battery_voltage import boot_id, database_path, history
from security_gate import require_access


if require_access("json"):
    if os.environ.get("REQUEST_METHOD") != "GET":
        print("Status: 405 Method Not Allowed")
        print("Content-Type: application/json; charset=utf-8\n")
        print(json.dumps({"ok": False, "error": "Use GET."}))
    else:
        result = {"ok": True, "light": None, "pack": None, "battery": None}
        try:
            voltage = light_voltage()
            if not math.isfinite(voltage) or voltage < 0:
                raise ValueError("Invalid Pi light sensor reading")
            result["light"] = {"voltage": voltage, "level": light_level(voltage)}
        except (OSError, ValueError, ImportError) as error:
            result["light_error"] = str(error)
        try:
            voltage = pack_voltage()
            if not math.isfinite(voltage) or voltage < 0:
                raise ValueError("Invalid pack voltage")
            result["pack"] = {"voltage": voltage, "boot": boot_id(),
                              "uptime": time.monotonic(), "timestamp": time.time()}
        except (OSError, ValueError, ImportError) as error:
            result["pack_error"] = str(error)
        try:
            result["battery"] = history(database_path(), boot_id(), time.monotonic())
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            result["battery_error"] = str(error)
        print("Content-Type: application/json; charset=utf-8")
        print("Cache-Control: no-store\n")
        print(json.dumps(result))
