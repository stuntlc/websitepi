#!/usr/bin/env python3
"""Coordinate power actions without forcing storage unmounts."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import telnetlib
import tempfile
import time


STATE_DIR = Path("/var/lib/websitepi-power")
STATUS = STATE_DIR / "status.json"
PI5 = ("10.0.0.50", "10.0.0.30")
MODEM = "10.0.0.1"
MODEM_DISK = "/var/tmp/mnt/PSSD T7 Touch_S5K9NK0N302117F1"
PI5_TIMEOUT = 180
MODEM_REBOOT_DELAY = 180
REQUESTS = {
    "global-off", "global-reboot", "pi5-off", "pi5-reboot", "pi5-unmount",
    "pi2-off", "pi2-reboot", "phone-off", "phone-reboot",
    "modem-unmount", "modem-reboot",
}


def publish(stage, message, action, running=True, modem_reboot_at=None):
    data = {"stage": stage, "message": message, "action": action,
            "running": running, "updated": time.time(),
            "boot": Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()}
    if modem_reboot_at is not None:
        data["modem_reboot_at"] = modem_reboot_at
    fd, name = tempfile.mkstemp(prefix=".status-", dir=STATE_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.chmod(name, 0o644)
        os.replace(name, STATUS)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def run(*args, timeout=30):
    try:
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=timeout).stdout
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "no diagnostic output").strip()
        raise RuntimeError(args[0] + " failed: " + detail[:512]) from error


def ping(address):
    result = subprocess.run(["/bin/ping", "-n", "-c", "1", "-W", "2", address],
                            capture_output=True, timeout=5)
    if result.returncode not in (0, 1):
        raise RuntimeError("Ping failed for " + address)
    return result.returncode == 0


def wait_offline(addresses, timeout):
    deadline = time.monotonic() + timeout
    missed = 0
    while time.monotonic() < deadline:
        if any(ping(address) for address in addresses):
            missed = 0
        else:
            missed += 1
            if missed >= 3:
                return
        time.sleep(2)
    raise RuntimeError("Device still responds or did not disconnect within the timeout.")


def adb_devices():
    output = run("/usr/bin/adb", "devices", timeout=15)
    devices = []
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) == 2:
            devices.append((fields[0], fields[1]))
    return devices


def connected_phone():
    devices = adb_devices()
    if len(devices) != 1 or devices[0][1] != "device":
        raise RuntimeError("Exactly one authorized ADB phone must be connected.")
    return devices[0][0]


def ensure_phone_root(serial):
    root = run("/usr/bin/adb", "-s", serial, "shell", "id", "-u", timeout=15).strip()
    if root != "0":
        raise RuntimeError("Phone ADB root access is unavailable.")


def phone_action(serial, action):
    ensure_phone_root(serial)
    if action == "poweroff":
        run("/usr/bin/adb", "-s", serial, "shell", "reboot", "-p", timeout=20)
    else:
        run("/usr/bin/adb", "-s", serial, "reboot", timeout=20)
    deadline = time.monotonic() + 240
    disconnected = False
    while time.monotonic() < deadline:
        state = dict(adb_devices()).get(serial)
        if state != "device":
            disconnected = True
            if action == "poweroff":
                return
        elif disconnected and action == "reboot":
            boot = run("/usr/bin/adb", "-s", serial, "shell", "getprop",
                       "sys.boot_completed", timeout=15).strip()
            if boot == "1":
                return
        time.sleep(3)
    raise RuntimeError("Phone power action could not be confirmed through ADB.")


def modem_command(command, timeout=30):
    connection = telnetlib.Telnet(MODEM, 8888, 8)
    try:
        if not connection.read_until(b"# ", 5).endswith(b"# "):
            raise RuntimeError("Modem shell prompt not confirmed.")
        script = ("echo __WP_BEGIN__; " + command +
                  "; result=$?; echo __WP_RC__$result; echo __WP_END__\r\n")
        connection.write(script.encode("ascii"))
        raw = connection.read_until(b"\n__WP_END__\r\n", timeout).replace(b"\r", b"")
    finally:
        connection.close()
    match = re.search(rb"\n__WP_BEGIN__\n(.*?)^__WP_RC__(\d+)\n__WP_END__\n", raw, re.S | re.M)
    if not match:
        raise RuntimeError("Modem command response was incomplete; check its drive manually.")
    output = match.group(1).decode("utf-8", "replace")
    if int(match.group(2)):
        raise RuntimeError("Modem command failed: " + (output.strip()[:512] or "no diagnostic output"))
    return output


def modem_disk_mounted():
    found = False
    root_found = False
    for line in modem_command("cat /proc/mounts").splitlines():
        fields = line.split()
        if len(fields) >= 3:
            target = fields[1].replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\")
            if target == "/":
                root_found = True
            if target == MODEM_DISK:
                if fields[0] != "/dev/sda1" or fields[2] != "fuseblk":
                    raise RuntimeError("The modem drive identity does not match the expected disk.")
                found = True
            elif fields[0].startswith("/dev/sd"):
                raise RuntimeError("An unexpected modem disk is mounted; inspect it manually.")
    if not root_found:
        raise RuntimeError("The modem mount list is incomplete; no power action was requested.")
    return found


def request_modem_reboot():
    connection = telnetlib.Telnet(MODEM, 8888, 8)
    try:
        if not connection.read_until(b"# ", 5).endswith(b"# "):
            raise RuntimeError("Modem reboot prompt not confirmed.")
        connection.write(b"echo __WP_REBOOT__; /sbin/reboot\r\n")
        raw = connection.read_until(b"\n__WP_REBOOT__\r\n", 8).replace(b"\r", b"")
        if b"\n__WP_REBOOT__\n" not in raw:
            raise RuntimeError("Modem reboot request could not be confirmed.")
    finally:
        connection.close()


def schedule_modem_reboot():
    try:
        output = modem_command(
            "(sleep {0}; /sbin/reboot) </dev/null >/dev/null 2>&1 & "
            "pid=$!; kill -0 \"$pid\" && echo scheduled".format(MODEM_REBOOT_DELAY))
        if output.strip() != "scheduled":
            raise RuntimeError("The delayed modem job was not confirmed.")
    except (OSError, EOFError, RuntimeError) as error:
        raise RuntimeError("Modem reboot may already be scheduled, but could not be confirmed. "
                           "Pi 2 shutdown was not requested; do not cut power. " + str(error)) from error
    return time.time() + MODEM_REBOOT_DELAY


def pi5_action(action):
    run("/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
        "-o", "StrictHostKeyChecking=yes", "q@10.0.0.50",
        "sudo", "-n", "/usr/local/sbin/websitepi-pi5-power", action, timeout=300)
    if action != "unmount":
        wait_offline(PI5, PI5_TIMEOUT)


def unmount_modem():
    if not modem_disk_mounted():
        return "The modem drive was already unmounted."
    modem_command("sync && umount '/var/tmp/mnt/PSSD T7 Touch_S5K9NK0N302117F1'", timeout=60)
    if modem_disk_mounted():
        raise RuntimeError("The modem drive still appears mounted.")
    return "The modem drive was unmounted."


def coordinate_global(request):
    action = "poweroff" if request == "global-off" else "reboot"
    serial = connected_phone()
    ensure_phone_root(serial)
    if not any(ping(address) for address in PI5) or not ping(MODEM):
        raise RuntimeError("Pi 5 or modem is not reachable; nothing was shut down.")
    modem_disk_mounted()
    publish("pi5", "Preparing Pi 5 storage and requesting " + action +
            "; waiting for ping loss, which does not prove shutdown.", request)
    pi5_action(action)
    publish("phone", "Requesting phone " + action + ".", request)
    phone_action(serial, action)
    publish("modem-drive", "Syncing and unmounting the modem drive.", request)
    unmount_modem()
    if request == "global-off":
        publish("final", "Scheduling the modem reboot after a {}-second delay. "
                "Do not cut power; Pi 2 has not yet been shut down.".format(MODEM_REBOOT_DELAY), request)
        reboot_at = schedule_modem_reboot()
        try:
            publish("modem-scheduled", "Modem reboot scheduled after a {}-second sleep. "
                    "Pi 2 shutdown will be scheduled next; the page will disconnect. "
                    "Check device lights; this timer does not confirm shutdown or safe power removal."
                    .format(MODEM_REBOOT_DELAY), request, modem_reboot_at=reboot_at)
            time.sleep(8)
            run("/usr/bin/sudo", "-n", "/bin/systemd-run", "--unit=websitepi-pi2-power",
                "--on-active=20s", "/bin/systemctl", "--no-block", action, timeout=15)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            raise RuntimeError("Pi 2 shutdown scheduling was not confirmed. "
                               "The modem reboot remains scheduled; do not cut power. " + str(error)) from error
        publish("pi2", "Pi 2 shutdown scheduled; modem reboot scheduled after a {}-second sleep. "
                "The page will disconnect. Check device lights; this timer does not confirm "
                "shutdown or safe power removal.".format(MODEM_REBOOT_DELAY),
                request, modem_reboot_at=reboot_at)
        return
    publish("final", "Modem reboot and Pi 2 " + action +
            " will be requested. The page may disconnect. For shutdown, wait until device lights indicate off before cutting power.",
            request)
    time.sleep(8)
    request_modem_reboot()
    run("/usr/bin/sudo", "-n", "/bin/systemd-run", "--unit=websitepi-pi2-power",
        "--on-active=20s", "/bin/systemctl", "--no-block", action, timeout=15)
    try:
        modem_status = "responds" if ping(MODEM) else "does not respond"
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        modem_status = "ping could not be checked: " + str(error)
    publish("pi2", "Modem reboot requested; modem " + modem_status +
            ". Pi 2 " + action + " is scheduled. Ping is not proof of shutdown. "
            "For shutdown, wait until device lights indicate off before cutting power.", request)


def coordinate(request):
    if request.startswith("global-"):
        coordinate_global(request)
        return
    if request.startswith("pi5-"):
        action = {"pi5-off": "poweroff", "pi5-reboot": "reboot", "pi5-unmount": "unmount"}[request]
        publish("pi5", "Preparing Pi 5 storage; a lost ping does not prove shutdown.", request)
        pi5_action(action)
        message = ("Pi 5 unmounts completed; Samba remains stopped." if action == "unmount" else
                   "Pi 5 stopped responding to ping; check its lights. Network loss does not prove shutdown.")
    elif request.startswith("phone-"):
        serial = connected_phone()
        action = "poweroff" if request == "phone-off" else "reboot"
        publish("phone", "Requesting phone " + action + ".", request)
        phone_action(serial, action)
        message = ("Phone disconnected from ADB; check that it is off." if action == "poweroff" else
                   "Phone reconnected to ADB and reported boot complete.")
    elif request.startswith("modem-"):
        publish("modem-drive", "Syncing and unmounting the modem drive.", request)
        message = unmount_modem()
        if request == "modem-reboot":
            publish("modem", "Drive unmounted; requesting modem reboot. The page may disconnect.", request)
            time.sleep(8)
            request_modem_reboot()
            wait_offline((MODEM,), 90)
            message = "Modem is unreachable; this does not prove its reboot completed."
    elif request.startswith("pi2-"):
        action = "poweroff" if request == "pi2-off" else "reboot"
        publish("pi2", "Requesting Pi 2 " + action +
                ". The page will disconnect. For shutdown, wait for the lights before cutting power.", request)
        time.sleep(8)
        run("/usr/bin/sudo", "-n", "/bin/systemctl", "--no-block", action, timeout=15)
        return
    else:
        raise ValueError("Unsupported power action.")
    publish("done", message, request, running=False)


def main():
    STATE_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)
    request = sys.stdin.readline(128).strip()
    if request not in REQUESTS:
        print(json.dumps({"ok": False, "error": "Unsupported power action."}), flush=True)
        return 0
    with open(STATE_DIR / "lock", "a", encoding="ascii") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"ok": False, "error": "A power sequence is already running."}), flush=True)
            return 0
        publish("starting", "Checking devices and storage.", request)
        print(json.dumps({"ok": True}), flush=True)
        try:
            coordinate(request)
        except (OSError, EOFError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            publish("error", str(error), request, running=False)
            print("Power sequence stopped: " + str(error), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
