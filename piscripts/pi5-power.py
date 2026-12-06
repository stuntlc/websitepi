#!/usr/bin/env python3
"""Prepare Pi 5's removable and network filesystems before a power action."""
import json
import os
import pwd
import re
import subprocess
import sys

NETWORK_FILESYSTEMS = {"cifs", "smb3", "smbfs"}
PROTECTED_MOUNTS = {"/", "/boot", "/boot/firmware"}


def command(*args):
    try:
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=60).stdout
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "no diagnostic output").strip()
        raise RuntimeError(args[0] + " failed: " + detail) from error


def usb_devices(devices, inherited=False):
    found = set()
    for device in devices:
        is_usb = inherited or device.get("tran") == "usb"
        if is_usb:
            found.add(device["path"])
        found.update(usb_devices(device.get("children", []), is_usb))
    return found


def mounts_to_unmount(mounts, usb):
    targets = []
    for mount in mounts:
        target = mount["target"]
        source = mount["source"].split("[", 1)[0]
        if mount["fstype"] in NETWORK_FILESYSTEMS or source in usb:
            if target in PROTECTED_MOUNTS:
                raise RuntimeError("A protected system filesystem is on a USB or network device: " + target)
            targets.append(target)
    return sorted(set(targets), key=lambda path: (path.count("/"), len(path)), reverse=True)


def gvfs_smb_mounts(mounts):
    if not any(mount["fstype"] == "fuse.gvfsd-fuse" for mount in mounts):
        return []
    uid = pwd.getpwnam("q").pw_uid
    bus = "/run/user/%d/bus" % uid
    if not os.path.exists(bus):
        raise RuntimeError("Cannot inspect the Pi 5 desktop network mounts.")
    listing = command("/usr/sbin/runuser", "-u", "q", "--", "/usr/bin/env",
                      "DBUS_SESSION_BUS_ADDRESS=unix:path=" + bus, "/usr/bin/gio", "mount", "-l")
    return re.findall(r"(?m)^\s*Mount\(\d+\):.* -> (smb://\S+)\s*$", listing, re.IGNORECASE)


def run(action):
    if action not in ("poweroff", "reboot", "unmount"):
        raise ValueError("Unsupported power action.")
    sessions = json.loads(command("/usr/bin/smbstatus", "--json"))
    if not isinstance(sessions.get("tcons"), dict) or not isinstance(sessions.get("open_files"), dict):
        raise RuntimeError("Could not verify Pi 5 Samba activity.")
    if sessions["tcons"] or sessions["open_files"]:
        raise RuntimeError("Pi 5 Samba clients or files are still open.")
    devices = json.loads(command("/usr/bin/lsblk", "--json", "--output", "NAME,PATH,TYPE,TRAN"))
    mounts = json.loads(command("/usr/bin/findmnt", "--json", "--list", "--output", "TARGET,SOURCE,FSTYPE"))
    targets = mounts_to_unmount(mounts["filesystems"], usb_devices(devices["blockdevices"]))
    desktop_mounts = gvfs_smb_mounts(mounts["filesystems"])
    command("/bin/systemctl", "stop", "smbd.service")
    try:
        uid = pwd.getpwnam("q").pw_uid
        for uri in desktop_mounts:
            command("/usr/sbin/runuser", "-u", "q", "--", "/usr/bin/env",
                    "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/%d/bus" % uid,
                    "/usr/bin/gio", "mount", "-u", uri)
        if gvfs_smb_mounts(mounts["filesystems"]):
            raise RuntimeError("A Pi 5 desktop SMB mount is still present.")
        command("/bin/sync")
        for target in targets:
            command("/usr/bin/umount", "--", target)
        remaining = json.loads(command("/usr/bin/findmnt", "--json", "--list", "--output", "TARGET,SOURCE,FSTYPE"))
        remaining_targets = {mount["target"] for mount in remaining["filesystems"]}
        if any(target in remaining_targets for target in targets):
            raise RuntimeError("A selected filesystem is still mounted.")
        if action != "unmount":
            command("/bin/systemd-run", "--unit=websitepi-pi5-power",
                    "--on-active=5s", "/bin/systemctl", "--no-block", action)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("Samba remains stopped; check and remount storage before restarting it.", file=sys.stderr)
        raise
    if action == "unmount":
        print("Pi 5 unmounts completed; Samba remains stopped.", flush=True)
    else:
        print("Pi 5 unmounts completed and " + action + " was requested.", flush=True)


if __name__ == "__main__":
    try:
        if os.geteuid() != 0:
            raise RuntimeError("This helper must run as root.")
        if len(sys.argv) != 2:
            raise ValueError("Specify poweroff, reboot or unmount.")
        run(sys.argv[1])
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print("Pi 5 power action failed: " + str(error), file=sys.stderr)
        sys.exit(1)
