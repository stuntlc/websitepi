"""Persist the last verified Orange SIM balance and check status."""
import fcntl
import json
import math
import os
import re
import tempfile

from websitepi_paths import log_directory


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(log_directory(ROOT), "sim-balance.json")
INTERVAL = 1800


def parse_balance(text):
    match = re.search(r"\bdata\s*[, :]\s*(\d+(?:[.,]\d+)?)\s*(GB|MB)\b", text, re.I)
    if not match:
        raise ValueError("Orange returned an unrecognized data balance.")
    value = float(match.group(1).replace(",", "."))
    if not math.isfinite(value):
        raise ValueError("Invalid Orange data balance.")
    return value if match.group(2).upper() == "GB" else value / 1000


def read_state(path=PATH):
    with open(path, encoding="utf-8") as handle:
        state = json.load(handle)
    if (not isinstance(state, dict) or set(state) !=
            {"remaining_gb", "source", "checked_at", "last_attempt", "status", "error"} or
            (state["remaining_gb"] is not None and
             (type(state["remaining_gb"]) not in (int, float) or
              not math.isfinite(state["remaining_gb"]) or state["remaining_gb"] < 0)) or
            state["source"] not in ("pending", "carrier") or
            (state["source"] == "pending") != (state["remaining_gb"] is None) or
            (state["checked_at"] is not None and type(state["checked_at"]) is not int) or
            (state["source"] == "pending") != (state["checked_at"] is None) or
            type(state["last_attempt"]) is not int or
            state["status"] not in ("pending", "ok", "deferred", "error") or
            not isinstance(state["error"], str)):
        raise ValueError("Invalid saved SIM balance.")
    return state


def update_state(changes, path=PATH, seed=False):
    directory = os.path.dirname(path)
    with open(path + ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = read_state(path)
        except FileNotFoundError:
            if not seed:
                raise
            state = {"remaining_gb": None, "source": "pending", "checked_at": None,
                     "last_attempt": 0, "status": "pending", "error": ""}
        state.update(changes)
        fd, temporary = tempfile.mkstemp(prefix=".sim-balance-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(state, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return state
