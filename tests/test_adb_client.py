"""Unit tests for ADB client wrapper."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from droiddesk.adb_client import AdbClient, AdbError
from droiddesk.models import SdkEnvironment


class TestAdbClient(unittest.TestCase):
    def _make_client(self, tmp_path: Path) -> AdbClient:
        adb = tmp_path / "adb.exe"
        adb.write_text("", encoding="utf-8")
        return AdbClient(SdkEnvironment(sdk_root=tmp_path, adb_path=adb))

    def test_list_devices_parses_running_emulator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(Path(tmp))

            def fake_run(cmd, **_kwargs):
                args = cmd[1:]
                if args == ["devices", "-l"]:
                    return subprocess.CompletedProcess(
                        cmd,
                        0,
                        stdout=(
                            "List of devices attached\n"
                            "emulator-5554          device product:sdk_gphone64_x86_64 model:sdk_gphone64_x86_64\n"
                        ),
                        stderr="",
                    )
                if args == ["-s", "emulator-5554", "emu", "avd", "name"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout="Pixel_8\nOK\n", stderr="")
                if args == ["-s", "emulator-5554", "shell", "getprop", "sys.boot_completed"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout="1\n", stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with patch("droiddesk.adb_client.run_command", side_effect=fake_run):
                devices = client.list_devices()

            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0].serial, "emulator-5554")
            self.assertEqual(devices[0].avd_name, "Pixel_8")
            self.assertTrue(devices[0].boot_completed)
            self.assertTrue(devices[0].is_emulator)

    def test_list_packages_sorted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(Path(tmp))
            with patch(
                "droiddesk.adb_client.run_command",
                return_value=subprocess.CompletedProcess(
                    [], 0, stdout="package:com.zeta.app\npackage:com.alpha.app\n", stderr=""
                ),
            ):
                apps = client.list_packages("emulator-5554")
            self.assertEqual([a.package_name for a in apps], ["com.alpha.app", "com.zeta.app"])

    def test_install_apk_missing_file_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(Path(tmp))
            with self.assertRaises(AdbError):
                client.install_apk("emulator-5554", Path(tmp) / "missing.apk")

    def test_input_text_escapes_spaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(Path(tmp))
            captured: list[list[str]] = []

            def fake_run(cmd, **_kwargs):
                captured.append(cmd)
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with patch("droiddesk.adb_client.run_command", side_effect=fake_run):
                client.input_text("emulator-5554", "hello world!")

            self.assertEqual(captured[0][-2:], ["text", r"hello%sworld\!"])

    def test_reboot_shutdown_and_screen_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(Path(tmp))
            calls: list[list[str]] = []

            def fake_run(cmd, **_kwargs):
                calls.append(cmd)
                if "wm" in cmd:
                    return subprocess.CompletedProcess(cmd, 0, stdout="Physical size: 1920x1200\n", stderr="")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with patch("droiddesk.adb_client.run_command", side_effect=fake_run):
                self.assertEqual(client.get_screen_size("emulator-5554"), (1920, 1200))
                client.reboot_device("emulator-5554")
                client.shutdown_device("emulator-5554")

            self.assertEqual(calls[1][-1], "reboot")
            self.assertEqual(calls[2][-2:], ["reboot", "-p"])


if __name__ == "__main__":
    unittest.main()
