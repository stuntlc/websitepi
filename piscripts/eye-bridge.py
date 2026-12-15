#!/usr/bin/env python3
"""Forward fixed EYE control actions using the existing Pi 5 SSH access."""
import json
import subprocess
import sys


def request(action):
    if action not in ("start", "status"):
        raise ValueError("Invalid EYE action.")
    result = subprocess.run([
        "/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
        "-o", "StrictHostKeyChecking=yes", "q@10.0.0.50",
        "/usr/bin/python3 /home/q/.local/lib/websitepi-eye/eye-control.py " + action,
    ], capture_output=True, text=True, timeout=25, check=True)
    if len(result.stdout) > 100000:
        raise ValueError("Oversized EYE response.")
    data = json.loads(result.stdout)
    if not isinstance(data, dict) or type(data.get("ok")) is not bool:
        raise ValueError("Invalid EYE response.")
    return data


if __name__ == "__main__":
    try:
        line = sys.stdin.readline(32)
        print(json.dumps(request(line.strip())), flush=True)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"ok": False, "error": str(error)}), flush=True)
