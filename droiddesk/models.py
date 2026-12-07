"""Data models for DroidDesk Windows Android Emulator Manager."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class SdkEnvironment:
    """Resolved paths and readiness status for Java and Android SDK tools."""

    java_path: Optional[Path] = None
    java_version: Optional[str] = None
    sdk_root: Optional[Path] = None
    adb_path: Optional[Path] = None
    emulator_path: Optional[Path] = None
    sdkmanager_path: Optional[Path] = None
    avdmanager_path: Optional[Path] = None
    installed_system_images: list[str] = field(default_factory=list)
    virtualization_hint: str = "Unknown"

    @property
    def has_java(self) -> bool:
        return self.java_path is not None and self.java_path.exists()

    @property
    def has_sdk_tools(self) -> bool:
        return (
            self.sdkmanager_path is not None
            and self.sdkmanager_path.exists()
            and self.avdmanager_path is not None
            and self.avdmanager_path.exists()
        )

    @property
    def has_adb(self) -> bool:
        return self.adb_path is not None and self.adb_path.exists()

    @property
    def has_emulator(self) -> bool:
        return self.emulator_path is not None and self.emulator_path.exists()

    @property
    def is_ready_to_run(self) -> bool:
        return self.has_adb and self.has_emulator and len(self.installed_system_images) > 0


@dataclass
class AvdDevice:
    """Metadata for a configured Android Virtual Device (AVD)."""

    name: str
    ini_path: Optional[Path] = None
    avd_dir: Optional[Path] = None
    target: str = "Unknown"
    api_level: Optional[int] = None
    abi: str = "x86_64"
    device_name: str = "pixel_7"
    ram_mb: int = 2048
    cpu_cores: int = 4
    disk_size: str = "6G"
    play_store: bool = False
    system_image_rel: str = ""

    @property
    def display_target(self) -> str:
        if self.api_level:
            store = " (Play Store)" if self.play_store else ""
            return f"Android API {self.api_level}{store}"
        return self.target


@dataclass
class LaunchOptions:
    """Options passed when booting an AVD with the Android emulator."""

    gpu_mode: str = "auto"  # auto, host, swiftshader_indirect, off
    cold_boot: bool = False
    wipe_data: bool = False
    no_audio: bool = False
    enable_mic: bool = True
    camera_front: str = "webcam0"
    camera_back: str = "webcam0"
    writable_system: bool = False
    no_skin: bool = False
    fullscreen_cinema: bool = False
    memory_mb: Optional[int] = None


@dataclass
class ConnectedDevice:
    """A running emulator or ADB-connected Android device."""

    serial: str
    state: str  # device, offline, unauthorized, etc.
    model: str = ""
    avd_name: str = ""
    boot_completed: bool = False

    @property
    def is_emulator(self) -> bool:
        return self.serial.startswith("emulator-")


@dataclass
class InstalledApp:
    """An installed Android package on a running device."""

    package_name: str
    apk_path: str = ""
    is_system: bool = False
