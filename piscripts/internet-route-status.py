#!/usr/bin/env python3
"""Report the observed IPv4 default routes without changing them."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import telnetlib
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor


PING_DIR = Path("/var/lib/websitepi-internet-status")
PING_INTERVAL = 60


def command(args):
    result = subprocess.run(args, check=True, capture_output=True, text=True, timeout=12)
    return result.stdout


def modem_routes():
    with telnetlib.Telnet("10.0.0.1", 8888, 8) as connection:
        if not connection.read_until(b"# ", 5).endswith(b"# "):
            raise RuntimeError("Modem prompt was not received.")
        connection.write(
            b"echo __ROUTE_BEGIN__; /dev/busybox.root ip -4 route show; "
            b"echo __ROUTE_RESULT__$?; echo __ROUTE_END__\r\n"
        )
        raw = connection.read_until(b"\n__ROUTE_END__\r\n", 8).replace(b"\r", b"")
    match = re.search(rb"\n__ROUTE_BEGIN__\n(.*?)^__ROUTE_RESULT__(\d+)\n__ROUTE_END__\n",
                      raw, re.S | re.M)
    if not match or match.group(2) != b"0":
        raise RuntimeError("Modem route response was incomplete or failed.")
    return match.group(1).decode("ascii", "replace")


def parse_route(text):
    routes = []
    for line in text.splitlines():
        fields = line.split()
        if not fields or fields[0] != "default":
            continue
        if "nexthop" in fields or "dev" not in fields:
            raise ValueError("Unsupported default route: " + line)
        try:
            interface = fields[fields.index("dev") + 1]
            gateway = fields[fields.index("via") + 1] if "via" in fields else None
            metric = int(fields[fields.index("metric") + 1]) if "metric" in fields else 0
        except (IndexError, ValueError) as error:
            raise ValueError("Invalid default route: " + line) from error
        routes.append((metric, gateway, interface))
    if not routes:
        return {"state": "no-default", "gateway": None, "interface": None}
    routes.sort(key=lambda route: route[0])
    if len(routes) > 1 and routes[0][0] == routes[1][0]:
        raise ValueError("Multiple default routes have the same priority.")
    _, gateway, interface = routes[0]
    return {"state": "route", "gateway": gateway, "interface": interface}


def parse_phone_route(text):
    lines = text.splitlines()
    fields = lines[0].split() if lines else []
    if not fields or fields[0] != "1.1.1.1":
        raise ValueError("Invalid phone route lookup.")
    return parse_route("default " + " ".join(fields[1:]))


def save_ping(name, data):
    fd, filename = tempfile.mkstemp(prefix=".ping-", dir=PING_DIR)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(filename, PING_DIR / (name + ".json"))
    finally:
        if os.path.exists(filename):
            os.unlink(filename)


def cached_ping(name, run):
    boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    with (PING_DIR / (name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        now = time.monotonic()
        try:
            with (PING_DIR / (name + ".json")).open(encoding="utf-8") as handle:
                cached = json.load(handle)
        except FileNotFoundError:
            cached = None
        if cached is not None:
            if not isinstance(cached, dict) or not isinstance(cached.get("boot"), str) or \
                    type(cached.get("started")) not in (int, float) or \
                    cached.get("state") not in ("success", "no-reply", "error") or \
                    not isinstance(cached.get("output"), str) or \
                    type(cached.get("checked_at")) not in (int, float):
                raise ValueError("Invalid cached Google ping result.")
            if cached["boot"] == boot and 0 <= now - cached["started"] < PING_INTERVAL:
                return {key: cached[key] for key in ("state", "checked_at", "output")}
        result = {"boot": boot, "started": now, "checked_at": time.time(),
                  "state": "error", "output": "The previous ping did not complete."}
        save_ping(name, result)
        try:
            completed = run()
            output = (completed.stdout + completed.stderr).strip()
            result["state"] = "success" if completed.returncode == 0 else \
                "no-reply" if completed.returncode == 1 and "packets transmitted" in output else "error"
            result["output"] = output[:2048] or \
                "Ping returned exit code " + str(completed.returncode) + "."
        except subprocess.TimeoutExpired:
            result["output"] = "Ping or DNS lookup timed out."
        except (OSError, EOFError, RuntimeError) as error:
            result["output"] = "Ping could not complete: " + str(error)
        save_ping(name, result)
        return {key: result[key] for key in ("state", "checked_at", "output")}


def run_ping(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=16)


def google_ping():
    return cached_ping("ping", lambda: run_ping(
        ["/usr/bin/ping", "-4", "-n", "-c", "1", "-W", "3", "-w", "5", "google.com"]))


def modem_ping():
    with telnetlib.Telnet("10.0.0.1", 8888, 8) as connection:
        if not connection.read_until(b"# ", 5).endswith(b"# "):
            raise RuntimeError("Modem prompt was not received.")
        connection.write(
            b"echo _PB; /dev/busybox.root ping -c 1 -W 3 -w 5 8.8.8.8; "
            b"echo _PR$?; echo _PE\r\n"
        )
        raw = connection.read_until(b"\n_PE\r\n", 12).replace(b"\r", b"")
    match = re.search(rb"\n_PB\n(.*?)^_PR(\d+)\n_PE\n", raw, re.S | re.M)
    if not match:
        raise RuntimeError("Modem ping response was incomplete.")
    return subprocess.CompletedProcess([], int(match.group(2)),
                                       stdout=match.group(1).decode("utf-8", "replace"), stderr="")


def phone_ping():
    return run_ping([
        "/usr/bin/adb", "shell", "timeout", "10",
        "ping", "-n", "-c", "1", "-W", "3", "-w", "5", "google.com",
    ])


def ethernet_link():
    carrier = Path("/sys/class/net/eth0/carrier").read_text(encoding="ascii").strip()
    if carrier not in ("0", "1"):
        raise ValueError("Invalid Ethernet carrier state.")
    return {"state": "up" if carrier == "1" else "down"}


def phone_usb():
    state = command(["/usr/bin/adb", "get-state"]).strip()
    if state != "device":
        raise RuntimeError("ADB device is not ready: " + state)
    return {"state": "up"}


def monitor_status():
    result = subprocess.run(
        ["/usr/bin/systemctl", "is-active", "websitepi-internet-monitor.service"],
        capture_output=True, text=True, timeout=5,
    )
    return {"state": "active" if result.returncode == 0 else "unavailable",
            "detail": (result.stdout + result.stderr).strip()}


def status():
    readers = {
        "modem": (modem_routes, parse_route),
        "pi2": (lambda: command(["/usr/sbin/ip", "-4", "route", "show", "default"]), parse_route),
        "pi5": (lambda: command([
            "/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
            "-o", "StrictHostKeyChecking=yes", "q@10.0.0.50",
            "ip -4 route show default",
        ]), parse_route),
        "phone": (lambda: command([
            "/usr/bin/adb", "shell", "ip", "-4", "route", "get", "1.1.1.1",
        ]), parse_phone_route),
    }

    def read_device(read, parse):
        try:
            return parse(read())
        except (OSError, EOFError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            return {"state": "unavailable", "error": str(error)}

    probes = {
        "modem": lambda: cached_ping("modem-internet", modem_ping),
        "pi2": google_ping,
        "pi5": lambda: cached_ping("pi5-internet", lambda: run_ping([
            "/usr/bin/ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
            "-o", "StrictHostKeyChecking=yes", "q@10.0.0.50",
            "timeout 10 ping -4 -n -c 1 -W 3 -w 5 google.com",
        ])),
        "phone": lambda: cached_ping("phone-internet", phone_ping),
    }
    lan_addresses = {"modem": "10.0.0.1", "pi5": "10.0.0.50", "pc": "10.0.0.77"}

    def lan_ping(name, address):
        return cached_ping(name + "-lan", lambda: run_ping([
            "/usr/bin/ping", "-4", "-n", "-c", "1", "-W", "3", "-w", "5", address,
        ]))

    with ThreadPoolExecutor(max_workers=12) as executor:
        futures = {name: executor.submit(read_device, read, parse)
                   for name, (read, parse) in readers.items()}
        ping_futures = {name: executor.submit(read_device, read, lambda value: value)
                        for name, read in probes.items()}
        lan_futures = {name: executor.submit(read_device,
                       lambda name=name, address=address: lan_ping(name, address),
                       lambda value: value) for name, address in lan_addresses.items()}
        lan_futures["pi2"] = executor.submit(read_device, ethernet_link, lambda value: value)
        lan_futures["phone"] = executor.submit(read_device, phone_usb, lambda value: value)
        monitor = executor.submit(read_device, monitor_status, lambda value: value)
        devices = {name: future.result() for name, future in futures.items()}
        pings = {name: future.result() for name, future in ping_futures.items()}
        lan = {name: future.result() for name, future in lan_futures.items()}
        monitor_result = monitor.result()
    return {"ok": True, "devices": devices, "ping": pings["pi2"], "pings": pings,
            "lan": lan, "monitor": monitor_result}


def main():
    print(json.dumps(status()), flush=True)


if __name__ == "__main__":
    main()
