#!/usr/bin/env python3
"""Store proposed device policies without enforcing them."""
import fcntl
import ipaddress
import json
import os
import re
import sys
import tempfile
from urllib.parse import parse_qs

from security_access import authorized, same_origin
from websitepi_paths import log_directory


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(log_directory(ROOT), "security-policy-drafts.json")
MAC = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


def valid_policy(mac, policy):
    if not isinstance(mac, str) or not MAC.fullmatch(mac) or mac == "00:00:00:00:00:00" or int(mac[:2], 16) & 1:
        return False
    if not isinstance(policy, dict) or set(policy) != {"ip", "limit_mb", "wifi"}:
        return False
    ip = policy["ip"]
    if not isinstance(ip, str):
        return False
    if ip:
        try:
            if ipaddress.ip_address(ip) not in ipaddress.ip_network("10.0.0.0/24"):
                return False
        except ValueError:
            return False
    limit = policy["limit_mb"]
    return (limit is None or type(limit) is int and 0 <= limit <= 1000000000) and policy["wifi"] in ("unchanged", "allow", "block")


def read_policies(path):
    try:
        with open(path, encoding="utf-8") as handle:
            policies = json.load(handle)
    except FileNotFoundError:
        return {}
    if not isinstance(policies, dict) or any(not valid_policy(mac, policy) for mac, policy in policies.items()):
        raise ValueError("Invalid saved policy drafts.")
    return policies


def save_policy(path, mac, policy):
    if not valid_policy(mac, policy):
        raise ValueError("Invalid draft policy.")
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    with open(path + ".lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        policies = read_policies(path)
        policies[mac] = policy
        fd, temporary = tempfile.mkstemp(prefix=".security-policy-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(policies, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return policies


def respond(status, payload):
    print("Status: " + status)
    print("Content-Type: application/json; charset=utf-8")
    print("Cache-Control: no-store")
    print()
    print(json.dumps(payload))


def main():
    try:
        if not same_origin() or not authorized():
            respond("403 Forbidden", {"ok": False, "error": "Trusted device required."})
            return
        method = os.environ.get("REQUEST_METHOD", "")
        if method == "GET":
            policies = read_policies(PATH)
        elif method == "POST":
            length = int(os.environ.get("CONTENT_LENGTH", "0"))
            if not 0 < length <= 2048 or os.environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
                raise ValueError("Invalid request.")
            form = parse_qs(sys.stdin.read(length), keep_blank_values=True, strict_parsing=True)
            if set(form) != {"mac", "ip", "limit_mb", "wifi"} or any(len(values) != 1 for values in form.values()):
                raise ValueError("Invalid request fields.")
            limit = form["limit_mb"][0].strip()
            if limit and not re.fullmatch(r"[0-9]{1,10}", limit):
                raise ValueError("Limit must be a non-negative number of MB or blank.")
            mac = form["mac"][0].strip().upper()
            policy = {"ip": form["ip"][0].strip(), "limit_mb": int(limit) if limit else None,
                      "wifi": form["wifi"][0]}
            policies = save_policy(PATH, mac, policy)
        else:
            respond("405 Method Not Allowed", {"ok": False, "error": "Use GET or POST."})
            return
        respond("200 OK", {"ok": True, "enforced": False, "policies": policies})
    except ValueError as error:
        respond("400 Bad Request", {"ok": False, "error": str(error)})
    except OSError as error:
        respond("500 Internal Server Error", {"ok": False, "error": "Could not read or save policy drafts: " + str(error)})


if __name__ == "__main__":
    main()
