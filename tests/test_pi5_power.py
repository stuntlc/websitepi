"""Tests for preparing Pi 5 storage before a power action."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock


path = Path(__file__).resolve().parents[1] / "piscripts" / "pi5-power.py"
spec = importlib.util.spec_from_file_location("pi5_power", path)
pi5_power = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pi5_power)


class Pi5PowerTests(unittest.TestCase):
    def test_selects_usb_and_smb_mounts_in_child_first_order(self):
        usb = pi5_power.usb_devices([
            {"path": "/dev/sda", "tran": "usb", "children": [
                {"path": "/dev/sda1", "tran": None},
            ]},
        ])
        mounts = [
            {"target": "/media/disk", "source": "/dev/sda1", "fstype": "ext4"},
            {"target": "/media/disk/share", "source": "//server/share", "fstype": "cifs"},
            {"target": "/", "source": "/dev/mmcblk0p2", "fstype": "ext4"},
        ]
        self.assertEqual(pi5_power.mounts_to_unmount(mounts, usb),
                         ["/media/disk/share", "/media/disk"])

    def test_refuses_to_unmount_usb_root(self):
        with self.assertRaisesRegex(RuntimeError, "protected system filesystem"):
            pi5_power.mounts_to_unmount(
                [{"target": "/", "source": "/dev/sda1", "fstype": "ext4"}], {"/dev/sda1"})

    def test_busy_samba_stops_before_power_action(self):
        with mock.patch.object(pi5_power, "command", return_value=json.dumps({
            "tcons": {"client": {}}, "open_files": {},
        })) as command:
            with self.assertRaisesRegex(RuntimeError, "Samba clients"):
                pi5_power.run("poweroff")
        command.assert_called_once_with("/usr/bin/smbstatus", "--json")

    def test_missing_samba_status_is_not_treated_as_idle(self):
        with mock.patch.object(pi5_power, "command", return_value="{}"):
            with self.assertRaisesRegex(RuntimeError, "verify Pi 5 Samba"):
                pi5_power.run("poweroff")

    def test_power_action_is_scheduled_only_after_unmount(self):
        calls = []
        listings = iter([
            {"filesystems": [{"target": "/media/disk", "source": "/dev/sda1", "fstype": "ext4"}]},
            {"filesystems": []},
        ])

        def fake_command(*args):
            calls.append(args)
            if args[0] == "/usr/bin/smbstatus":
                return json.dumps({"tcons": {}, "open_files": {}})
            if args[0] == "/usr/bin/lsblk":
                return json.dumps({"blockdevices": [{"path": "/dev/sda1", "tran": "usb"}]})
            if args[0] == "/usr/bin/findmnt":
                return json.dumps(next(listings))
            return ""

        with mock.patch.object(pi5_power, "command", side_effect=fake_command):
            pi5_power.run("poweroff")
        unmount = calls.index(("/usr/bin/umount", "--", "/media/disk"))
        schedule = next(i for i, call in enumerate(calls) if call[0] == "/bin/systemd-run")
        self.assertLess(unmount, schedule)

    def test_failed_unmount_keeps_samba_stopped_and_never_powers_off(self):
        calls = []

        def fake_command(*args):
            calls.append(args)
            if args[0] == "/usr/bin/smbstatus":
                return json.dumps({"tcons": {}, "open_files": {}})
            if args[0] == "/usr/bin/lsblk":
                return json.dumps({"blockdevices": [{"path": "/dev/sda1", "tran": "usb"}]})
            if args[0] == "/usr/bin/findmnt":
                return json.dumps({"filesystems": [
                    {"target": "/media/disk", "source": "/dev/sda1", "fstype": "ext4"},
                ]})
            if args[0] == "/usr/bin/umount":
                raise OSError("device is busy")
            return ""

        with mock.patch.object(pi5_power, "command", side_effect=fake_command):
            with self.assertRaisesRegex(OSError, "busy"):
                pi5_power.run("poweroff")
        self.assertNotIn(("/bin/systemctl", "start", "smbd.service"), calls)
        self.assertFalse(any(args[0] == "/bin/systemd-run" for args in calls))


if __name__ == "__main__":
    unittest.main()
