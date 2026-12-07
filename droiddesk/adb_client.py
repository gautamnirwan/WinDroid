"""ADB client wrapper for managing running emulators, APKs, apps, and device controls."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Optional

from .models import ConnectedDevice, InstalledApp, SdkEnvironment
from .process_utils import build_sdk_env, no_window_flags, run_command
from .sdk_discovery import portable_runtime_dir


KEYEVENTS: dict[str, int] = {
    "home": 3,
    "back": 4,
    "recents": 187,
    "power": 26,
    "volume_up": 24,
    "volume_down": 25,
    "menu": 82,
    "enter": 66,
}


class AdbError(RuntimeError):
    """Raised when an ADB command fails."""


class AdbClient:
    """High-level wrapper around Android Debug Bridge (`adb.exe`)."""

    def __init__(self, env: SdkEnvironment) -> None:
        self.sdk_env = env

    def _require_adb(self) -> Path:
        if not self.sdk_env.has_adb or self.sdk_env.adb_path is None:
            raise AdbError("adb.exe was not found. Install Android SDK Platform-Tools first.")
        return self.sdk_env.adb_path

    def _proc_env(self) -> dict[str, str]:
        env = build_sdk_env(self.sdk_env.sdk_root, self.sdk_env.java_path)
        runtime_dir = portable_runtime_dir()
        if (runtime_dir / "avd").is_dir():
            env["ANDROID_USER_HOME"] = str(runtime_dir)
            env["ANDROID_AVD_HOME"] = str(runtime_dir / "avd")
        return env

    def _run(
        self,
        args: list[str],
        serial: Optional[str] = None,
        timeout: int = 30,
    ) -> subprocess.CompletedProcess[str]:
        adb = self._require_adb()
        cmd = [str(adb)]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(args)
        proc = run_command(cmd, env=self._proc_env(), timeout=timeout)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            raise AdbError(err or f"adb command failed: {' '.join(cmd)}")
        return proc

    def list_devices(self) -> list[ConnectedDevice]:
        """Return currently connected/running devices from `adb devices -l`."""
        proc = self._run(["devices", "-l"], timeout=10)
        devices: list[ConnectedDevice] = []
        for raw_line in proc.stdout.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("List of devices"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            model = ""
            for token in parts[2:]:
                if token.startswith("model:"):
                    model = token.split(":", 1)[1]
                    break

            avd_name = ""
            boot_completed = False
            if state == "device":
                if serial.startswith("emulator-"):
                    avd_name = self.get_emulator_avd_name(serial)
                boot_completed = self.is_boot_completed(serial)

            devices.append(
                ConnectedDevice(
                    serial=serial,
                    state=state,
                    model=model,
                    avd_name=avd_name,
                    boot_completed=boot_completed,
                )
            )
        return devices

    def get_emulator_avd_name(self, serial: str) -> str:
        """Query the AVD name of a running emulator via `adb emu avd name`."""
        try:
            proc = self._run(["emu", "avd", "name"], serial=serial, timeout=5)
            lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip() and ln.strip() != "OK"]
            return lines[0] if lines else ""
        except (AdbError, subprocess.SubprocessError):
            return ""

    def is_boot_completed(self, serial: str) -> bool:
        try:
            proc = self._run(["shell", "getprop", "sys.boot_completed"], serial=serial, timeout=5)
            return proc.stdout.strip() == "1"
        except (AdbError, subprocess.SubprocessError):
            return False

    def install_apk(self, serial: str, apk_path: Path, grant_permissions: bool = True) -> str:
        """Install an APK file (`-r` replace, optionally `-g` grant runtime permissions)."""
        if not apk_path.is_file():
            raise AdbError(f"APK file not found: {apk_path}")
        args = ["install", "-r"]
        if grant_permissions:
            args.append("-g")
        args.append(str(apk_path))
        proc = self._run(args, serial=serial, timeout=180)
        return proc.stdout.strip() or "Success"

    def install_multiple_apks(self, serial: str, apk_paths: list[Path], grant_permissions: bool = True) -> str:
        """Install split APKs using `adb install-multiple`."""
        if not apk_paths:
            raise AdbError("No APK files provided.")
        for path in apk_paths:
            if not path.is_file():
                raise AdbError(f"Split APK file not found: {path}")
        args = ["install-multiple", "-r"]
        if grant_permissions:
            args.append("-g")
        args.extend(str(p) for p in apk_paths)
        proc = self._run(args, serial=serial, timeout=180)
        return proc.stdout.strip() or "Success"

    def list_packages(self, serial: str, include_system: bool = False) -> list[InstalledApp]:
        """List installed packages on the device."""
        args = ["shell", "pm", "list", "packages"]
        if not include_system:
            args.append("-3")
        proc = self._run(args, serial=serial, timeout=20)
        apps: list[InstalledApp] = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("package:"):
                pkg = line.split("package:", 1)[1].strip()
                if pkg:
                    apps.append(InstalledApp(package_name=pkg, is_system=include_system))
        apps.sort(key=lambda item: item.package_name.lower())
        return apps

    def launch_package(self, serial: str, package_name: str) -> str:
        """Resolve launcher activity or fall back to monkey to open an Android app."""
        try:
            resolved = self._run(
                [
                    "shell",
                    "cmd",
                    "package",
                    "resolve-activity",
                    "--brief",
                    "-c",
                    "android.intent.category.LAUNCHER",
                    package_name,
                ],
                serial=serial,
                timeout=10,
            )
            lines = [ln.strip() for ln in resolved.stdout.splitlines() if "/" in ln]
            if lines:
                component = lines[-1]
                proc = self._run(["shell", "am", "start", "-n", component], serial=serial, timeout=10)
                return proc.stdout.strip() or f"Launched {component}"
        except AdbError:
            pass

        proc = self._run(
            ["shell", "monkey", "-p", package_name, "-c", "android.intent.category.LAUNCHER", "1"],
            serial=serial,
            timeout=10,
        )
        return proc.stdout.strip() or f"Launched {package_name}"

    def force_stop(self, serial: str, package_name: str) -> None:
        self._run(["shell", "am", "force-stop", package_name], serial=serial, timeout=10)

    def clear_data(self, serial: str, package_name: str) -> str:
        proc = self._run(["shell", "pm", "clear", package_name], serial=serial, timeout=15)
        return proc.stdout.strip()

    def uninstall_package(self, serial: str, package_name: str) -> str:
        proc = self._run(["uninstall", package_name], serial=serial, timeout=30)
        return proc.stdout.strip()

    def send_keyevent(self, serial: str, action_or_code: str | int) -> None:
        if isinstance(action_or_code, str):
            code = KEYEVENTS.get(action_or_code.lower())
            if code is None:
                raise AdbError(f"Unknown keyevent action: {action_or_code}")
        else:
            code = action_or_code
        self._run(["shell", "input", "keyevent", str(code)], serial=serial, timeout=10)

    def set_rotation(self, serial: str, landscape: bool) -> None:
        """Disable auto-rotate and set portrait (0) or landscape (1)."""
        self._run(
            ["shell", "settings", "put", "system", "accelerometer_rotation", "0"],
            serial=serial,
            timeout=10,
        )
        rotation = "1" if landscape else "0"
        self._run(
            ["shell", "settings", "put", "system", "user_rotation", rotation],
            serial=serial,
            timeout=10,
        )

    def enable_soft_keyboard_with_hardware(self, serial: str) -> None:
        """Keep the on-screen touch keyboard available while using the laptop keyboard."""
        self._run(
            ["shell", "settings", "put", "secure", "show_ime_with_hard_keyboard", "1"],
            serial=serial,
            timeout=10,
        )

    def input_text(self, serial: str, text: str) -> None:
        """Send text to the focused Android input field."""
        # Escape characters that Android `input text` treats specially in sh
        escaped = re.sub(r'(["\'\\$`!&|;()<>*?~])', r"\\\1", text).replace(" ", "%s")
        self._run(["shell", "input", "text", escaped], serial=serial, timeout=10)

    def open_url(self, serial: str, url: str) -> str:
        proc = self._run(
            ["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url],
            serial=serial,
            timeout=10,
        )
        return proc.stdout.strip()

    def push_file(self, serial: str, local_path: Path, remote_dir: str = "/sdcard/Download") -> str:
        if not local_path.is_file():
            raise AdbError(f"Local file not found: {local_path}")
        remote_target = f"{remote_dir.rstrip('/')}/{local_path.name}"
        proc = self._run(["push", str(local_path), remote_target], serial=serial, timeout=120)
        return proc.stdout.strip() or f"Pushed to {remote_target}"

    def take_screenshot(self, serial: str, output_png: Path) -> Path:
        """Capture PNG screenshot using `adb exec-out screencap -p`."""
        adb = self._require_adb()
        output_png.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [str(adb), "-s", serial, "exec-out", "screencap", "-p"],
            env=self._proc_env(),
            capture_output=True,
            timeout=15,
            creationflags=no_window_flags(),
        )
        if proc.returncode != 0 or not proc.stdout:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise AdbError(err or "Failed to capture screenshot")
        output_png.write_bytes(proc.stdout)
        return output_png

    def kill_emulator(self, serial: str) -> None:
        self._run(["emu", "kill"], serial=serial, timeout=15)

    def shutdown_device(self, serial: str) -> None:
        """Gracefully power off Android OS (`reboot -p`), falling back to `emu kill`."""
        try:
            self._run(["shell", "reboot", "-p"], serial=serial, timeout=10)
        except AdbError:
            self.kill_emulator(serial)

    def reboot_device(self, serial: str) -> None:
        """Restart the Android tablet OS cleanly via `adb reboot`."""
        self._run(["reboot"], serial=serial, timeout=15)

    def get_screen_size(self, serial: str) -> tuple[int, int]:
        """Return the Android display `(width, height)` in pixels via `wm size`."""
        try:
            proc = self._run(["shell", "wm", "size"], serial=serial, timeout=5)
            match = re.search(r"(\d+)x(\d+)", proc.stdout)
            if match:
                return int(match.group(1)), int(match.group(2))
        except AdbError:
            pass
        return (1920, 1200)
