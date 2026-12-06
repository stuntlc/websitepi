"""Tests for fail-closed coordinated power sequencing."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock


path = Path(__file__).resolve().parents[1] / "piscripts" / "power-coordinator.py"
spec = importlib.util.spec_from_file_location("power_coordinator", path)
power = importlib.util.module_from_spec(spec)
spec.loader.exec_module(power)


class PowerCoordinatorTests(unittest.TestCase):
    def test_unknown_socket_request_never_executes_an_action(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(power, "STATE_DIR", Path(directory)), \
                mock.patch("sys.stdin", io.StringIO("invalid\n")), \
                mock.patch("sys.stdout", output), \
                mock.patch.object(power, "coordinate") as coordinate:
            self.assertEqual(power.main(), 0)
        self.assertFalse(json.loads(output.getvalue())["ok"])
        coordinate.assert_not_called()

    def test_global_shutdown_stops_when_modem_unmount_fails(self):
        events = []
        with mock.patch.object(power, "connected_phone", return_value="phone"), \
                mock.patch.object(power, "ensure_phone_root"), \
                mock.patch.object(power, "ping", return_value=True), \
                mock.patch.object(power, "modem_disk_mounted", return_value=True), \
                mock.patch.object(power, "publish"), \
                mock.patch.object(power, "pi5_action", side_effect=lambda action: events.append(("pi5", action))), \
                mock.patch.object(power, "phone_action", side_effect=lambda serial, action: events.append(("phone", action))), \
                mock.patch.object(power, "unmount_modem", side_effect=RuntimeError("busy")), \
                mock.patch.object(power, "schedule_modem_reboot") as reboot, \
                mock.patch.object(power, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "busy"):
                power.coordinate("global-off")
        self.assertEqual(events, [("pi5", "poweroff"), ("phone", "poweroff")])
        reboot.assert_not_called()
        run.assert_not_called()

    def test_global_shutdown_schedules_delayed_modem_before_pi2(self):
        events = []
        with mock.patch.object(power, "connected_phone", return_value="phone"), \
                mock.patch.object(power, "ensure_phone_root"), \
                mock.patch.object(power, "ping", return_value=True), \
                mock.patch.object(power, "modem_disk_mounted", return_value=True), \
                mock.patch.object(power, "publish", side_effect=lambda *args, **kwargs: events.append(("status", args, kwargs))), \
                mock.patch.object(power, "pi5_action", side_effect=lambda action: events.append(("pi5", action))), \
                mock.patch.object(power, "phone_action", side_effect=lambda serial, action: events.append(("phone", action))), \
                mock.patch.object(power, "unmount_modem", side_effect=lambda: events.append(("unmount",))), \
                mock.patch.object(power.time, "sleep"), \
                mock.patch.object(power, "schedule_modem_reboot", side_effect=lambda: events.append(("modem",)) or 1234), \
                mock.patch.object(power, "request_modem_reboot") as immediate_reboot, \
                mock.patch.object(power, "run", side_effect=lambda *args, **kwargs: events.append(("run", args))):
            power.coordinate("global-off")
        self.assertLess(events.index(("pi5", "poweroff")), events.index(("phone", "poweroff")))
        self.assertLess(events.index(("unmount",)), events.index(("modem",)))
        scheduled_status = next(event for event in events if event[0] == "status" and event[1][0] == "modem-scheduled")
        pi2_run = next(event for event in events if event[0] == "run")
        self.assertLess(events.index(("modem",)), events.index(scheduled_status))
        self.assertLess(events.index(scheduled_status), events.index(pi2_run))
        self.assertEqual(scheduled_status[2]["modem_reboot_at"], 1234)
        self.assertEqual(pi2_run[1][-1], "poweroff")
        immediate_reboot.assert_not_called()

    def test_uncertain_modem_schedule_prevents_pi2_shutdown(self):
        with mock.patch.object(power, "connected_phone", return_value="phone"), \
                mock.patch.object(power, "ensure_phone_root"), \
                mock.patch.object(power, "ping", return_value=True), \
                mock.patch.object(power, "modem_disk_mounted", return_value=True), \
                mock.patch.object(power, "publish"), \
                mock.patch.object(power, "pi5_action"), \
                mock.patch.object(power, "phone_action"), \
                mock.patch.object(power, "unmount_modem"), \
                mock.patch.object(power, "modem_command", side_effect=RuntimeError("connection lost")), \
                mock.patch.object(power, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "may already be scheduled"):
                power.coordinate("global-off")
        run.assert_not_called()

    def test_modem_reboot_uses_180_second_delay_and_requires_confirmation(self):
        with mock.patch.object(power, "modem_command", return_value="scheduled\n") as command, \
                mock.patch.object(power.time, "time", return_value=100):
            self.assertEqual(power.schedule_modem_reboot(), 280)
        self.assertIn("sleep 180; /sbin/reboot", command.call_args.args[0])
        with mock.patch.object(power, "modem_command", return_value="unexpected"):
            with self.assertRaisesRegex(RuntimeError, "may already be scheduled"):
                power.schedule_modem_reboot()

    def test_pi2_schedule_failure_warns_modem_reboot_remains_scheduled(self):
        with mock.patch.object(power, "connected_phone", return_value="phone"), \
                mock.patch.object(power, "ensure_phone_root"), \
                mock.patch.object(power, "ping", return_value=True), \
                mock.patch.object(power, "modem_disk_mounted", return_value=True), \
                mock.patch.object(power, "publish"), \
                mock.patch.object(power, "pi5_action"), \
                mock.patch.object(power, "phone_action"), \
                mock.patch.object(power, "unmount_modem"), \
                mock.patch.object(power.time, "sleep"), \
                mock.patch.object(power, "schedule_modem_reboot", return_value=1234), \
                mock.patch.object(power, "run", side_effect=RuntimeError("failed")):
            with self.assertRaisesRegex(RuntimeError, "modem reboot remains scheduled"):
                power.coordinate("global-off")

    def test_global_reboot_schedules_pi2_after_modem_request(self):
        events = []
        with mock.patch.object(power, "connected_phone", return_value="phone"), \
                mock.patch.object(power, "ensure_phone_root"), \
                mock.patch.object(power, "ping", return_value=True), \
                mock.patch.object(power, "modem_disk_mounted", return_value=True), \
                mock.patch.object(power, "publish"), \
                mock.patch.object(power, "pi5_action", side_effect=lambda action: events.append(("pi5", action))), \
                mock.patch.object(power, "phone_action", side_effect=lambda serial, action: events.append(("phone", action))), \
                mock.patch.object(power, "unmount_modem", side_effect=lambda: events.append(("unmount",))), \
                mock.patch.object(power.time, "sleep"), \
                mock.patch.object(power, "request_modem_reboot", side_effect=lambda: events.append(("modem",))), \
                mock.patch.object(power, "run", side_effect=lambda *args, **kwargs: events.append(("run", args))):
            power.coordinate("global-reboot")
        self.assertEqual(events[:4], [("pi5", "reboot"), ("phone", "reboot"),
                                     ("unmount",), ("modem",)])
        self.assertEqual(events[4][1], ("/usr/bin/sudo", "-n", "/bin/systemd-run",
                                       "--unit=websitepi-pi2-power", "--on-active=20s",
                                       "/bin/systemctl", "--no-block", "reboot"))

    def test_phone_root_failure_stops_before_touching_pi5(self):
        with mock.patch.object(power, "connected_phone", return_value="phone"), \
                mock.patch.object(power, "ensure_phone_root", side_effect=RuntimeError("root unavailable")), \
                mock.patch.object(power, "pi5_action") as pi5:
            with self.assertRaisesRegex(RuntimeError, "root unavailable"):
                power.coordinate("global-off")
        pi5.assert_not_called()

    def test_unexpected_modem_disk_is_rejected(self):
        listing = ("/dev/root / squashfs ro 0 0\n"
                   "/dev/sda1 /var/tmp/mnt/PSSD\\040T7\\040Touch_S5K9NK0N302117F1 fuseblk rw 0 0\n"
                   "/dev/sdb1 /other fuseblk rw 0 0\n")
        with mock.patch.object(power, "modem_command", return_value=listing):
            with self.assertRaisesRegex(RuntimeError, "unexpected modem disk"):
                power.modem_disk_mounted()

    def test_incomplete_modem_mount_list_is_not_treated_as_unmounted(self):
        with mock.patch.object(power, "modem_command", return_value=""):
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                power.modem_disk_mounted()

    def test_modem_command_accepts_empty_success_output(self):
        connection = mock.MagicMock()
        connection.read_until.side_effect = [
            b"# ", b"\r\n__WP_BEGIN__\r\n__WP_RC__0\r\n__WP_END__\r\n",
        ]
        with mock.patch.object(power.telnetlib, "Telnet", return_value=connection):
            self.assertEqual(power.modem_command("true"), "")


if __name__ == "__main__":
    unittest.main()
