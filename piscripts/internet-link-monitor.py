#!/usr/bin/env python3
"""Passively watch Pi 2 link and IPv4 default-route loss."""
import importlib.util
from itertools import chain
from pathlib import Path
import subprocess
import sys


path = Path(__file__).with_name("internet-route-status.py")
spec = importlib.util.spec_from_file_location("internet_route_status", path)
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


def default_link_up():
    route = status.parse_route(status.command(["/usr/sbin/ip", "-4", "route", "show", "default"]))
    if route["state"] == "no-default":
        return False
    carrier = (Path("/sys/class/net") / route["interface"] / "carrier").read_text(encoding="ascii").strip()
    if carrier not in ("0", "1"):
        raise ValueError("Invalid default interface carrier state.")
    return carrier == "1"


def watch(events):
    previous = None
    for _ in events:
        try:
            current = default_link_up()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print("Cannot inspect default link: " + str(error), file=sys.stderr, flush=True)
            previous = None
            continue
        if previous is True and current is False:
            result = status.google_ping()
            print("Default link or route lost; Google ping: " + result["state"], flush=True)
        previous = current


def main():
    with subprocess.Popen(
        ["/usr/bin/stdbuf", "-oL", "/usr/sbin/ip", "monitor", "link", "route"],
        stdout=subprocess.PIPE, text=True, bufsize=1,
    ) as process:
        try:
            watch(chain((None,), process.stdout))
            code = process.wait()
            raise RuntimeError("ip monitor exited with status " + str(code))
        finally:
            if process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    main()
