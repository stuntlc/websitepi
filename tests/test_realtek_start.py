"""Tests for safe Realtek web-server startup."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import pty
import select
import threading
import time
import unittest
from unittest import mock


path = Path(__file__).resolve().parents[1] / "piscripts" / "realtek"
loader = importlib.machinery.SourceFileLoader("realtek_start", str(path))
spec = importlib.util.spec_from_loader(loader.name, loader)
realtek = importlib.util.module_from_spec(spec)
loader.exec_module(realtek)


class RealtekStartupTests(unittest.TestCase):
    def test_interpreter_line_uses_linux_line_ending(self):
        self.assertEqual(path.read_bytes().splitlines(keepends=True)[0], b"#!/usr/bin/env python3\n")

    def test_running_web_server_never_opens_serial(self):
        with mock.patch.object(realtek, "web_available", return_value=True), \
                mock.patch.object(realtek.os, "open") as open_port:
            realtek.start()
        open_port.assert_not_called()

    def test_busy_serial_port_is_not_interrupted(self):
        with mock.patch.object(realtek, "web_available", return_value=False), \
                mock.patch.object(realtek, "serial_holders", return_value={123}), \
                mock.patch.object(realtek.os, "open") as open_port:
            with self.assertRaisesRegex(RuntimeError, "in use"):
                realtek.start()
        open_port.assert_not_called()

    def test_ctrl_c_prompt_and_single_web_command(self):
        master, slave = pty.openpty()
        received = bytearray()
        error = []

        def console():
            try:
                deadline = time.monotonic() + 5
                replied = False
                while time.monotonic() < deadline and b"webs&\r" not in received:
                    ready, _, _ = select.select([master], [], [], 0.1)
                    if not ready:
                        continue
                    received.extend(os.read(master, 8192))
                    if received == b"\x03\r":
                        os.write(master, b"\r\n# LIM background log\r\n")
                    elif realtek.PROCESS_COMMAND in received and not replied:
                        os.write(master, b"\r\n__WEBSITEPI_PS_BEGIN__\r\nPID COMMAND\r\n1 init\r\n"
                                         b"__WEBSITEPI_PS_END__\r\n")
                        replied = True
            except OSError as exc:
                error.append(exc)

        thread = threading.Thread(target=console, daemon=True)
        thread.start()
        try:
            with mock.patch.object(realtek, "PORT", os.ttyname(slave)), \
                    mock.patch.object(realtek, "serial_holders", return_value=set()), \
            mock.patch.object(realtek, "web_available", side_effect=[False, False, False, True]), \
            mock.patch.object(realtek, "INTERRUPT_TIMEOUT", 0.1):
                realtek.start()
            thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertFalse(error)
            self.assertEqual(bytes(received), b"\x03\r" + realtek.PROCESS_COMMAND + b"webs&\r")
        finally:
            os.close(slave)
            os.close(master)
            thread.join(1)

    def test_missing_prompt_never_sends_web_command(self):
        master, slave = pty.openpty()
        try:
            with mock.patch.object(realtek, "PORT", os.ttyname(slave)), \
                    mock.patch.object(realtek, "serial_holders", return_value=set()), \
                    mock.patch.object(realtek, "web_available", return_value=False), \
                    mock.patch.object(realtek, "INTERRUPT_TIMEOUT", 0.1), \
                    mock.patch.object(realtek, "PROMPT_TIMEOUT", 0.1):
                with self.assertRaisesRegex(RuntimeError, "prompt did not appear"):
                    realtek.start()
            self.assertEqual(os.read(master, 8192), b"\x03\r")
            self.assertFalse(select.select([master], [], [], 0)[0])
        finally:
            os.close(slave)
            os.close(master)

    def test_immediate_prompt_sends_web_command_once_even_if_startup_fails(self):
        master, slave = pty.openpty()
        try:
            with mock.patch.object(realtek, "PORT", os.ttyname(slave)), \
                    mock.patch.object(realtek, "serial_holders", return_value=set()), \
                    mock.patch.object(realtek, "web_available", return_value=False), \
                    mock.patch.object(realtek, "wait_for_prompt", return_value=True), \
                    mock.patch.object(realtek, "web_process_running", return_value=False), \
                    mock.patch.object(realtek, "START_TIMEOUT", 0), \
                    mock.patch.object(realtek, "send") as send:
                with self.assertRaisesRegex(RuntimeError, "check it manually"):
                    realtek.start()
            self.assertEqual([call.args[1] for call in send.call_args_list], [b"\x03", b"webs&\r"])
        finally:
            os.close(slave)
            os.close(master)

    def test_command_is_drained_and_port_stays_open_until_http_is_ready(self):
        master, slave = pty.openpty()
        sent = []

        def remember_send(fd, data):
            sent.append((fd, data))

        def web_status():
            if len(sent) == 2:
                os.fstat(sent[-1][0])
                return True
            return False

        try:
            with mock.patch.object(realtek, "PORT", os.ttyname(slave)), \
                    mock.patch.object(realtek, "serial_holders", return_value=set()), \
                    mock.patch.object(realtek, "web_available", side_effect=web_status), \
                    mock.patch.object(realtek, "wait_for_prompt", return_value=True), \
                    mock.patch.object(realtek, "web_process_running", return_value=False), \
                    mock.patch.object(realtek, "send", side_effect=remember_send), \
                    mock.patch.object(realtek.termios, "tcdrain") as drain:
                realtek.start()
            drain.assert_called_once_with(sent[-1][0])
        finally:
            os.close(slave)
            os.close(master)

    def test_existing_web_process_is_not_started_again(self):
        master, slave = pty.openpty()
        try:
            with mock.patch.object(realtek, "PORT", os.ttyname(slave)), \
                    mock.patch.object(realtek, "serial_holders", return_value=set()), \
                    mock.patch.object(realtek, "web_available", return_value=False), \
                    mock.patch.object(realtek, "wait_for_prompt", return_value=True), \
                    mock.patch.object(realtek, "web_process_running", return_value=True), \
                    mock.patch.object(realtek, "send") as send:
                with self.assertRaisesRegex(RuntimeError, "already exists"):
                    realtek.start()
            self.assertEqual([call.args[1] for call in send.call_args_list], [b"\x03"])
        finally:
            os.close(slave)
            os.close(master)

    def test_process_list_detects_existing_web_server(self):
        master, slave = pty.openpty()
        try:
            realtek.tty.setraw(slave)

            def console():
                command = os.read(master, 8192)
                if command == realtek.PROCESS_COMMAND:
                    os.write(master, b"\r\n__WEBSITEPI_PS_BEGIN__\r\nPID COMMAND\r\n"
                                     b"42 /bin/webs\r\n__WEBSITEPI_PS_END__\r\n")

            thread = threading.Thread(target=console, daemon=True)
            thread.start()
            self.assertTrue(realtek.web_process_running(slave))
            thread.join(1)
            self.assertFalse(thread.is_alive())
        finally:
            os.close(slave)
            os.close(master)

    def test_uncertain_web_response_does_not_count_as_stopped(self):
        connection = mock.MagicMock()
        with mock.patch.object(realtek.http.client, "HTTPConnection", return_value=connection):
            connection.request.side_effect = TimeoutError("network timeout")
            with self.assertRaises(TimeoutError):
                realtek.web_available()
            connection.request.side_effect = ConnectionRefusedError()
            self.assertFalse(realtek.web_available())
            connection.request.side_effect = None
            connection.getresponse.return_value.status = 403
            with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                realtek.web_available()


if __name__ == "__main__":
    unittest.main()
