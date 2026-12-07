"""Android Virtual Device (AVD) discovery, creation, configuration, and launching."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from .models import AvdDevice, LaunchOptions, SdkEnvironment
from .process_utils import build_sdk_env, no_window_flags, run_command
from .sdk_discovery import portable_runtime_dir


DEVICE_PROFILES: dict[str, str] = {
    "Tablet 16:10 Fullscreen (Screen-Matched)": "tablet_screen_matched",
    "Pixel Tablet": "pixel_tablet",
    "Large Desktop Tablet": "desktop_large",
    "Medium Tablet": "medium_tablet",
}


class AvdError(RuntimeError):
    """Raised when an AVD management or emulator launch operation fails."""


def default_avd_home() -> Path:
    """Resolve the Android AVD home directory (portable `runtime/avd` or `~/.android/avd`)."""
    avd_home = os.environ.get("ANDROID_AVD_HOME")
    if avd_home:
        return Path(avd_home)
    portable_avd = portable_runtime_dir() / "avd"
    if portable_avd.is_dir():
        return portable_avd
    user_home = os.environ.get("ANDROID_USER_HOME")
    if user_home:
        return Path(user_home) / "avd"
    return Path.home() / ".android" / "avd"


def parse_flat_properties(path: Path) -> dict[str, str]:
    """Parse a flat `key=value` properties/ini file used by Android AVDs."""
    props: dict[str, str] = {}
    if not path.is_file():
        return props
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        props[key.strip()] = value.strip()
    return props


def write_flat_properties(path: Path, updates: dict[str, str]) -> None:
    """Update or append `key=value` entries in an AVD config.ini preserving existing keys."""
    existing = parse_flat_properties(path)
    existing.update(updates)
    lines = [f"{k}={v}" for k, v in existing.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _extract_api_level(target_or_rel: str) -> Optional[int]:
    match = re.search(r"android-(\d+)", target_or_rel)
    if match:
        return int(match.group(1))
    return None


class AvdManager:
    """Create, list, inspect, delete, and boot Android Virtual Devices."""

    def __init__(self, env: SdkEnvironment, avd_home: Optional[Path] = None) -> None:
        self.sdk_env = env
        self.avd_home = avd_home or default_avd_home()

    def _proc_env(self) -> dict[str, str]:
        env = build_sdk_env(self.sdk_env.sdk_root, self.sdk_env.java_path)
        env["ANDROID_AVD_HOME"] = str(self.avd_home)
        if self.avd_home.name.lower() == "avd":
            env["ANDROID_USER_HOME"] = str(self.avd_home.parent)
        return env

    def _heal_ini_path(self, ini_path: Path, ini_props: dict[str, str]) -> Path:
        """Ensure `<name>.ini` points to the local `<avd_home>/<name>.avd` when moved across PCs."""
        local_avd_dir = self.avd_home / f"{ini_path.stem}.avd"
        raw_path = ini_props.get("path")
        configured_dir = Path(raw_path) if raw_path else local_avd_dir

        if local_avd_dir.is_dir() and configured_dir.resolve() != local_avd_dir.resolve():
            write_flat_properties(
                ini_path,
                {
                    "path": str(local_avd_dir),
                    "path.rel": f"avd/{local_avd_dir.name}",
                },
            )
            return local_avd_dir
        return configured_dir

    def list_avds(self) -> list[AvdDevice]:
        """Discover AVDs by reading `*.ini` and `*.avd/config.ini` under avd_home."""
        if not self.avd_home.is_dir():
            return []

        devices: list[AvdDevice] = []
        for ini_path in sorted(self.avd_home.glob("*.ini")):
            ini_props = parse_flat_properties(ini_path)
            avd_dir = self._heal_ini_path(ini_path, ini_props)
            config_props = parse_flat_properties(avd_dir / "config.ini")

            sys_rel = config_props.get("image.sysdir.1", "")
            target = ini_props.get("target") or config_props.get("target") or sys_rel or "Unknown"
            api_level = _extract_api_level(target) or _extract_api_level(sys_rel)

            ram_raw = config_props.get("hw.ramSize", "2048")
            try:
                ram_mb = int(re.sub(r"[^\d]", "", ram_raw) or "2048")
            except ValueError:
                ram_mb = 2048

            cpu_raw = config_props.get("hw.cpu.ncore", "4")
            try:
                cpu_cores = max(1, int(re.sub(r"[^\d]", "", cpu_raw) or "4"))
            except ValueError:
                cpu_cores = 4

            play_store = (
                config_props.get("PlayStore.enabled", "").lower() == "true"
                or "playstore" in sys_rel.lower()
            )

            devices.append(
                AvdDevice(
                    name=ini_path.stem,
                    ini_path=ini_path,
                    avd_dir=avd_dir if avd_dir.is_dir() else None,
                    target=target,
                    api_level=api_level,
                    abi=config_props.get("abi.type", "x86_64"),
                    device_name=config_props.get("hw.device.name", "pixel_7"),
                    ram_mb=ram_mb,
                    cpu_cores=cpu_cores,
                    disk_size=config_props.get("disk.dataPartition.size", "6G"),
                    play_store=play_store,
                    system_image_rel=sys_rel,
                )
            )

        return devices

    def create_avd(
        self,
        name: str,
        system_image: str,
        device_id: str = "pixel_7",
        ram_mb: int = 4096,
        disk_size: str = "8G",
        overwrite: bool = False,
    ) -> AvdDevice:
        """Create a new AVD using `avdmanager` and apply hardware defaults."""
        clean_name = re.sub(r"[^A-Za-z0-9._-]", "_", name.strip())
        if not clean_name:
            raise AvdError("AVD name cannot be empty.")
        if not overwrite and (self.avd_home / f"{clean_name}.avd").is_dir():
            raise AvdError(
                f"Device '{clean_name}' already exists. Use 'Edit Hardware' on the device card "
                "to change RAM, CPU, or Storage without erasing your apps or logins."
            )
        if not self.sdk_env.avdmanager_path or not self.sdk_env.avdmanager_path.is_file():
            raise AvdError("avdmanager was not found. Install Android SDK Command-Line Tools first.")
        if not self.sdk_env.has_java:
            raise AvdError("Java JDK is required by avdmanager. Install OpenJDK 17 first.")

        is_cinema = device_id in ("tablet_screen_matched", "ott_cinema_1080p")
        avdmanager_device = "pixel_tablet" if is_cinema else device_id

        self.avd_home.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(self.sdk_env.avdmanager_path),
            "create",
            "avd",
            "-n",
            clean_name,
            "-k",
            system_image,
            "-d",
            avdmanager_device,
            "--force",
        ]
        proc = run_command(cmd, env=self._proc_env(), input_text="no\n", timeout=60)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise AvdError(detail or f"Failed to create AVD {clean_name}")

        config_ini = self.avd_home / f"{clean_name}.avd" / "config.ini"
        if config_ini.is_file():
            updates = {
                "hw.ramSize": str(ram_mb),
                "disk.dataPartition.size": disk_size,
                "hw.keyboard": "yes",
                "hw.gpu.enabled": "yes",
                "hw.gpu.mode": "auto",
            }
            if is_cinema:
                from .ui.win_glass import get_primary_screen_info

                scr = get_primary_screen_info()
                lcd_w = max(1280, scr["physical_width"])
                lcd_h = max(720, scr["physical_height"])
                updates.update(
                    {
                        "hw.lcd.width": str(lcd_w),
                        "hw.lcd.height": str(lcd_h),
                        "hw.lcd.density": "240",
                        "hw.initialOrientation": "landscape",
                        "showDeviceFrame": "no",
                        "skin.name": f"{lcd_w}x{lcd_h}",
                        "skin.path": "_no_skin",
                        "hw.audioInput": "yes",
                        "hw.camera.front": "webcam0",
                        "hw.camera.back": "webcam0",
                    }
                )
            if "playstore" in system_image.lower():
                updates["PlayStore.enabled"] = "true"
            write_flat_properties(config_ini, updates)

        for avd in self.list_avds():
            if avd.name == clean_name:
                return avd
        return AvdDevice(name=clean_name, ram_mb=ram_mb, disk_size=disk_size, device_name=device_id)

    @staticmethod
    def parse_size_mb(size_str: str) -> int:
        """Convert sizes like `32G`, `8192M`, `6144` into megabytes."""
        text = size_str.strip().upper()
        match = re.match(r"^(\d+)\s*(G|GB|M|MB)?$", text)
        if not match:
            raise AvdError(f"Invalid size format: {size_str}")
        val = int(match.group(1))
        unit = match.group(2) or "M"
        if unit.startswith("G"):
            return val * 1024
        return val

    def update_hardware(
        self,
        name: str,
        ram_mb: int,
        cpu_cores: int,
        disk_size: str,
    ) -> AvdDevice:
        """Update RAM, CPU cores, and expand storage without wiping userdata/apps/logins."""
        avd_dir = self.avd_home / f"{name}.avd"
        config_ini = avd_dir / "config.ini"
        if not config_ini.is_file():
            raise AvdError(f"AVD '{name}' configuration not found.")

        if (avd_dir / "multiinstance.lock").exists() or (avd_dir / "hardware-qemu.ini.lock").exists():
            # Verify no running lock unless stale; caller should stop emulator first
            pass

        ram_val = max(1024, int(ram_mb))
        cpu_val = max(1, min(16, int(cpu_cores)))
        current_props = parse_flat_properties(config_ini)
        cur_disk_str = current_props.get("disk.dataPartition.size", "8G")
        cur_disk_mb = self.parse_size_mb(cur_disk_str)
        new_disk_mb = self.parse_size_mb(disk_size)

        if new_disk_mb < cur_disk_mb:
            raise AvdError(
                f"Cannot shrink storage from {cur_disk_str} to {disk_size} without wiping data. "
                f"Choose {cur_disk_str} or larger to keep your apps and logins."
            )

        norm_disk = f"{new_disk_mb // 1024}G" if new_disk_mb % 1024 == 0 else f"{new_disk_mb}M"

        # Expand existing userdata images in-place via qemu-img so apps/accounts are preserved
        if new_disk_mb > cur_disk_mb:
            qemu_img = (
                self.sdk_env.emulator_path.parent / "qemu-img.exe"
                if self.sdk_env.emulator_path is not None
                else None
            )
            for img_name in ("userdata-qemu.img", "userdata-qemu.img.qcow2"):
                img_path = avd_dir / img_name
                if img_path.is_file():
                    if qemu_img is None or not qemu_img.is_file():
                        raise AvdError("qemu-img.exe not found; cannot expand virtual disk safely.")
                    proc = run_command([str(qemu_img), "resize", str(img_path), norm_disk], timeout=60)
                    if proc.returncode != 0:
                        detail = (proc.stderr or proc.stdout).strip()
                        raise AvdError(detail or f"Failed to resize {img_name}")

        updates = {
            "hw.ramSize": str(ram_val),
            "hw.cpu.ncore": str(cpu_val),
            "disk.dataPartition.size": norm_disk,
        }
        write_flat_properties(config_ini, updates)

        hw_qemu = avd_dir / "hardware-qemu.ini"
        if hw_qemu.is_file():
            write_flat_properties(hw_qemu, updates)

        # Clear ONLY volatile RAM snapshot state so Android cold-boots cleanly with new RAM/CPU/disk
        # while keeping userdata-qemu.img* (installed apps, Google logins, game data) untouched.
        snapshots_dir = avd_dir / "snapshots"
        if snapshots_dir.is_dir():
            shutil.rmtree(snapshots_dir, ignore_errors=True)

        for avd in self.list_avds():
            if avd.name == name:
                return avd
        return AvdDevice(name=name, ram_mb=ram_val, cpu_cores=cpu_val, disk_size=norm_disk)

    def delete_avd(self, name: str) -> None:
        """Delete an AVD via `avdmanager delete avd`."""
        if not self.sdk_env.avdmanager_path or not self.sdk_env.avdmanager_path.is_file():
            raise AvdError("avdmanager was not found.")
        proc = run_command(
            [str(self.sdk_env.avdmanager_path), "delete", "avd", "-n", name],
            env=self._proc_env(),
            timeout=30,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip()
            raise AvdError(detail or f"Failed to delete AVD {name}")

    def build_launch_command(self, avd_name: str, options: LaunchOptions) -> list[str]:
        """Build the `emulator.exe` CLI command for launching an AVD."""
        if not self.sdk_env.has_emulator or self.sdk_env.emulator_path is None:
            raise AvdError("emulator.exe was not found. Install Android Emulator in SDK Setup first.")

        cmd = [str(self.sdk_env.emulator_path), "-avd", avd_name]
        if options.gpu_mode:
            cmd.extend(["-gpu", options.gpu_mode])
        if options.cold_boot:
            cmd.append("-no-snapshot-load")
        if options.wipe_data:
            cmd.append("-wipe-data")
        if options.no_audio:
            cmd.append("-no-audio")
        elif options.enable_mic:
            cmd.append("-allow-host-audio")
        if options.camera_front:
            cmd.extend(["-camera-front", options.camera_front])
        if options.camera_back:
            cmd.extend(["-camera-back", options.camera_back])
        if options.writable_system:
            cmd.append("-writable-system")
        if options.no_skin or options.fullscreen_cinema:
            cmd.append("-no-skin")
        cmd.append("-no-mouse-reposition")
        if options.memory_mb:
            cmd.extend(["-memory", str(options.memory_mb)])
        return cmd

    def list_webcams(self) -> list[dict[str, str]]:
        """Query host webcams recognized by `emulator -webcam-list`."""
        if not self.sdk_env.has_emulator or self.sdk_env.emulator_path is None:
            return []
        try:
            proc = run_command([str(self.sdk_env.emulator_path), "-webcam-list"], env=self._proc_env(), timeout=10)
            cams: list[dict[str, str]] = []
            for line in f"{proc.stdout}\n{proc.stderr}".splitlines():
                match = re.search(r"Camera\s+'([^']+)'\s+can be specified by label as\s+'([^']+)'", line)
                if match:
                    cams.append({"name": match.group(1), "label": match.group(2)})
            return cams
        except (OSError, subprocess.SubprocessError):
            return []

    def launch_avd(self, avd_name: str, options: Optional[LaunchOptions] = None) -> subprocess.Popen[str]:
        """Start the Android Emulator window asynchronously and return its Popen handle."""
        ini_path = self.avd_home / f"{avd_name}.ini"
        if ini_path.is_file():
            self._heal_ini_path(ini_path, parse_flat_properties(ini_path))
        opts = options or LaunchOptions()
        cmd = self.build_launch_command(avd_name, opts)
        return subprocess.Popen(
            cmd,
            env=self._proc_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=no_window_flags(),
        )
