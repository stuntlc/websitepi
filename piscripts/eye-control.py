#!/usr/bin/env python3
"""Prepare and supervise the existing Pi 5 God's Eye checkout."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request


ROOT = Path("/media/q/STORAGE/gods-eye-view")
STATE = Path.home() / ".local/state/websitepi-eye"
NODE = Path("/home/q/.nvm/versions/node/v24.21.0/bin")
URL = "http://10.0.0.50:1337"
APP = "websitepi-eye.service"
PREPARE = "websitepi-eye-prepare.service"


def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True,
                          timeout=15)


def save(stage, message):
    data = {"stage": stage, "message": message, "updated": time.time()}
    fd, filename = tempfile.mkstemp(dir=STATE)
    with os.fdopen(fd, "w") as stream:
        json.dump(data, stream)
    os.replace(filename, STATE / "status.json")


def log(message):
    print(datetime.datetime.now().astimezone().isoformat(timespec="seconds") + " " + message,
          flush=True)


def run(args, timeout=120):
    log("$ " + " ".join(args))
    with subprocess.Popen(args, cwd=ROOT, start_new_session=True) as process:
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            raise
        if code:
            raise subprocess.CalledProcessError(code, args)


def ready():
    try:
        with urllib.request.urlopen(URL, timeout=3) as response:
            return response.status == 200 and b"<html" in response.read(4096).lower()
    except (OSError, ValueError):
        return False


def prepare():
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE / "prepare.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with (STATE / "launch.log").open("w", buffering=1) as output:
            os.dup2(output.fileno(), 1)
            os.dup2(output.fileno(), 2)
            try:
                save("preparing", "Checking the existing checkout and fetching updates.")
                log("EYE launch requested. API-key files are preserved. LAN port: 1337.")
                if not ROOT.is_dir():
                    raise RuntimeError("The storage checkout is unavailable.")
                os.environ["PATH"] = str(NODE) + ":" + os.environ["PATH"]
                os.environ["GIT_TERMINAL_PROMPT"] = "0"
                os.environ["PUPPETEER_SKIP_DOWNLOAD"] = "true"
                dirty = subprocess.check_output(
                    ["git", "status", "--porcelain", "--untracked-files=normal"],
                    cwd=ROOT, text=True, timeout=15,
                )
                if dirty.strip():
                    raise RuntimeError("Local checkout changes block updating. Inspect git status; nothing overwritten.")
                branch = subprocess.check_output(["git", "branch", "--show-current"],
                                                  cwd=ROOT, text=True, timeout=15).strip()
                if branch != "main":
                    raise RuntimeError("Expected the existing main branch.")
                origin = subprocess.check_output(["git", "remote", "get-url", "origin"],
                                                  cwd=ROOT, text=True, timeout=15).strip()
                if origin != "https://github.com/bilawalsidhu/gods-eye-view.git":
                    raise RuntimeError("Unexpected update origin; update refused.")
                run(["git", "fetch", "--progress", "--prune", "origin", "main"], timeout=600)
                run(["git", "merge-base", "--is-ancestor", "HEAD", "origin/main"])
                run(["git", "log", "-1", "--format=Updating to %h %s", "origin/main"])
                save("preparing", "Updating, installing locked dependencies and running doctor.")
                stopped = systemctl("stop", APP)
                if stopped.returncode:
                    raise RuntimeError("Could not stop the managed app: " + stopped.stderr.strip())
                run(["git", "merge", "--ff-only", "origin/main"])
                fingerprint = hashlib.sha256(
                    (ROOT / "package.json").read_bytes() +
                    (ROOT / "package-lock.json").read_bytes() + str(NODE).encode()
                ).hexdigest()
                stamp = STATE / "dependencies.sha256"
                installed = stamp.read_text().strip() if stamp.exists() else None
                manifest = json.loads((ROOT / "package.json").read_text())
                packages = set(manifest.get("dependencies", {})) | set(manifest.get("devDependencies", {}))
                missing = any(not (ROOT / "node_modules" / name / "package.json").is_file()
                              for name in packages)
                if installed != fingerprint or missing:
                    run(["npm", "ci", "--no-audit", "--no-fund"], timeout=900)
                    stamp.write_text(fingerprint + "\n")
                else:
                    log("Locked dependencies unchanged and installed; skipping npm ci.")
                run(["npm", "run", "doctor"], timeout=90)
                save("starting", "Doctor passed. Starting the background server.")
                started = systemctl("start", APP)
                if started.returncode:
                    raise RuntimeError("Server start failed: " + started.stderr.strip())
                for _ in range(60):
                    if systemctl("is-active", "--quiet", APP).returncode:
                        raise RuntimeError("Server exited. Inspect journalctl --user -u " + APP)
                    if ready():
                        log("HTTP readiness confirmed at " + URL)
                        save("ready", "Updated, doctor passed, and HTTP server is ready.")
                        return
                    time.sleep(2)
                raise RuntimeError("Server did not become HTTP-ready within 120 seconds.")
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                log("ERROR: " + str(error))
                save("error", str(error))
                raise


def control(action):
    if action not in ("start", "status"):
        raise ValueError("Invalid action.")
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE / "control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "start":
            state = systemctl("show", PREPARE, "--property=ActiveState", "--value")
            if state.returncode:
                raise RuntimeError(state.stderr.strip())
            if state.stdout.strip() not in ("active", "activating", "deactivating"):
                result = systemctl("start", "--no-block", PREPARE)
                if result.returncode:
                    raise RuntimeError(result.stderr.strip())
                return {"ok": True, "stage": "queued", "message": "Launch queued on Pi 5.",
                        "running": True, "url": URL, "log": ""}
        try:
            data = json.loads((STATE / "status.json").read_text())
        except FileNotFoundError:
            data = {"stage": "idle", "message": "Not launched yet."}
        active = systemctl("show", PREPARE, "--property=ActiveState", "--value")
        if active.returncode:
            raise RuntimeError(active.stderr.strip())
        data["running"] = active.stdout.strip() in ("active", "activating", "deactivating")
        if not data["running"] and data["stage"] in ("preparing", "starting"):
            data.update(stage="error", message="Preparation was interrupted. Inspect the launch log.")
        if data["stage"] == "ready" and systemctl("is-active", "--quiet", APP).returncode:
            data.update(stage="error", message="The app is no longer running.")
        try:
            with (STATE / "launch.log").open("rb") as stream:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell() - 16000))
                data["log"] = stream.read().decode("utf-8", "replace")
        except FileNotFoundError:
            data["log"] = ""
        return dict(data, ok=True, url=URL)


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    else:
        try:
            print(json.dumps(control(sys.argv[1] if len(sys.argv) == 2 else "")))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(json.dumps({"ok": False, "error": str(error)}))
