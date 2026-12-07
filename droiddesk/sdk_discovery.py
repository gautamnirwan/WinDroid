"""Discover Java JDK, Android SDK tools, system images, and Windows virtualization."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .models import SdkEnvironment
from .process_utils import run_command


def app_base_dir() -> Path:
    """Return the directory containing DroidDesk.exe (frozen) or the project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def portable_runtime_dir() -> Path:
    """Return the bundled `runtime` folder next to the application executable."""
    return app_base_dir() / "runtime"


def default_sdk_install_dir() -> Path:
    """Return the portable SDK dir if present, otherwise standard per-user Windows SDK dir."""
    portable_sdk = portable_runtime_dir() / "android-sdk"
    if portable_sdk.is_dir():
        return portable_sdk
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "Android" / "Sdk"
    return Path.home() / "AppData" / "Local" / "Android" / "Sdk"


def find_java_executable() -> tuple[Optional[Path], Optional[str]]:
    """Locate java.exe via bundled portable JDK, JAVA_HOME, PATH, or Windows JDK folders."""
    candidates: list[Path] = [
        portable_runtime_dir() / "jdk" / "bin" / "java.exe",
    ]

    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / "java.exe")

    which_java = shutil.which("java")
    if which_java:
        candidates.append(Path(which_java))

    program_files_dirs = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs",
    ]
    for base in program_files_dirs:
        for vendor in ("Microsoft", "Eclipse Adoptium", "Java", "Temurin", "Zulu"):
            vendor_dir = base / vendor
            if vendor_dir.exists():
                for jdk_dir in sorted(vendor_dir.iterdir(), reverse=True):
                    candidates.append(jdk_dir / "bin" / "java.exe")

    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve() if candidate.exists() else candidate
        if resolved in seen:
            continue
        seen.add(resolved)
        if candidate.is_file():
            version = _probe_java_version(candidate)
            return candidate, version

    return None, None


def _probe_java_version(java_exe: Path) -> Optional[str]:
    try:
        proc = run_command([str(java_exe), "-version"], timeout=10)
        combined = f"{proc.stdout}\n{proc.stderr}"
        match = re.search(r'version\s+"([^"]+)"', combined)
        return match.group(1) if match else None
    except (OSError, subprocess.SubprocessError):
        return None


def find_sdk_root(custom_sdk_root: Optional[Path] = None) -> Optional[Path]:
    """Return the first existing directory that looks like an Android SDK root."""
    candidates: list[Path] = []
    if custom_sdk_root is not None:
        candidates.append(custom_sdk_root)

    # Prefer bundled portable SDK when running from a self-contained folder
    candidates.append(portable_runtime_dir() / "android-sdk")

    for env_var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(env_var)
        if val:
            candidates.append(Path(val))

    candidates.extend(
        [
            default_sdk_install_dir(),
            Path.home() / "Android" / "Sdk",
            Path(r"C:\Android\Sdk"),
        ]
    )

    for candidate in candidates:
        if _looks_like_sdk_root(candidate):
            return candidate

    # Fallback: return the first existing candidate even if partially initialized
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def _looks_like_sdk_root(path: Path) -> bool:
    if not path.is_dir():
        return False
    markers = (
        path / "platform-tools" / "adb.exe",
        path / "emulator" / "emulator.exe",
        path / "cmdline-tools",
        path / "system-images",
    )
    return any(m.exists() for m in markers)


def _find_cmdline_tool(sdk_root: Optional[Path], tool_base: str) -> Optional[Path]:
    if sdk_root is not None:
        cmdline_root = sdk_root / "cmdline-tools"
        search_bins: list[Path] = [cmdline_root / "latest" / "bin"]
        if cmdline_root.is_dir():
            for entry in sorted(cmdline_root.iterdir(), reverse=True):
                if entry.is_dir() and entry.name != "latest":
                    search_bins.append(entry / "bin")
        search_bins.append(sdk_root / "tools" / "bin")

        for bin_dir in search_bins:
            for ext in (".bat", ".exe", ""):
                candidate = bin_dir / f"{tool_base}{ext}"
                if candidate.is_file():
                    return candidate

    which_path = shutil.which(tool_base)
    return Path(which_path) if which_path else None


def _find_sdk_binary(sdk_root: Optional[Path], rel_parts: tuple[str, ...], exe_name: str) -> Optional[Path]:
    if sdk_root is not None:
        candidate = sdk_root.joinpath(*rel_parts)
        if candidate.is_file():
            return candidate
    which_path = shutil.which(exe_name)
    return Path(which_path) if which_path else None


def list_installed_system_images(sdk_root: Optional[Path]) -> list[str]:
    """Scan `<sdk_root>/system-images/android-*/<tag>/<abi>` for installed images."""
    if sdk_root is None:
        return []
    sys_img_dir = sdk_root / "system-images"
    if not sys_img_dir.is_dir():
        return []

    found: list[str] = []
    for api_dir in sorted(sys_img_dir.iterdir()):
        if not api_dir.is_dir():
            continue
        for variant_dir in sorted(api_dir.iterdir()):
            if not variant_dir.is_dir():
                continue
            for abi_dir in sorted(variant_dir.iterdir()):
                if abi_dir.is_dir() and (abi_dir / "source.properties").is_file():
                    found.append(f"system-images;{api_dir.name};{variant_dir.name};{abi_dir.name}")
    return found


def check_virtualization_status() -> str:
    """Check hardware virtualization / Windows Hypervisor Platform readiness."""
    try:
        proc = run_command(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty VirtualizationFirmwareEnabled)",
            ],
            timeout=10,
        )
        virt_fw = proc.stdout.strip().lower()
    except (OSError, subprocess.SubprocessError):
        virt_fw = ""

    if virt_fw == "true":
        return "Hardware Virtualization Enabled (VT-x/AMD-V)"
    if virt_fw == "false":
        return "Virtualization Disabled in BIOS/UEFI (Enable VT-x/SVM for fast emulation)"
    return "Virtualization status unknown (ensure Hyper-V / WHPX or VT-x is enabled)"


def discover_environment(
    custom_sdk_root: Optional[Path] = None,
    check_virt: bool = True,
) -> SdkEnvironment:
    """Inspect the host and return an SdkEnvironment summary."""
    java_path, java_version = find_java_executable()
    sdk_root = find_sdk_root(custom_sdk_root)
    adb_path = _find_sdk_binary(sdk_root, ("platform-tools", "adb.exe"), "adb")
    emulator_path = _find_sdk_binary(sdk_root, ("emulator", "emulator.exe"), "emulator")
    sdkmanager_path = _find_cmdline_tool(sdk_root, "sdkmanager")
    avdmanager_path = _find_cmdline_tool(sdk_root, "avdmanager")
    system_images = list_installed_system_images(sdk_root)
    virt_hint = check_virtualization_status() if check_virt else "Not checked"

    return SdkEnvironment(
        java_path=java_path,
        java_version=java_version,
        sdk_root=sdk_root,
        adb_path=adb_path,
        emulator_path=emulator_path,
        sdkmanager_path=sdkmanager_path,
        avdmanager_path=avdmanager_path,
        installed_system_images=system_images,
        virtualization_hint=virt_hint,
    )
