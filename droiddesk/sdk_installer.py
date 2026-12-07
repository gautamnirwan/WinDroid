"""Install Java (via winget) and Android SDK Command-Line Tools / Emulator packages."""

from __future__ import annotations

import shutil
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Callable, Optional

from .models import SdkEnvironment
from .process_utils import build_sdk_env, stream_command


REPOSITORY_XML_URL = "https://dl.google.com/android/repository/repository2-3.xml"
FALLBACK_CMDLINE_TOOLS_URL = "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip"
REPOSITORY_BASE_URL = "https://dl.google.com/android/repository/"


class SdkInstallError(RuntimeError):
    """Raised when downloading or installing SDK components fails."""


def resolve_latest_cmdline_tools_url(xml_bytes: Optional[bytes] = None) -> str:
    """Resolve the newest Windows commandlinetools archive URL from Google's repo XML."""
    try:
        if xml_bytes is None:
            with urllib.request.urlopen(REPOSITORY_XML_URL, timeout=15) as resp:
                xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        candidates: list[tuple[tuple[int, ...], str]] = []
        for pkg in root.iter("remotePackage"):
            path_attr = pkg.attrib.get("path", "")
            if not path_attr.startswith("cmdline-tools;"):
                continue
            version_str = path_attr.split(";", 1)[1]
            # Parse numeric revision parts, ignoring non-numeric tags for sorting
            parts = tuple(int(p) for p in version_str.split(".") if p.isdigit())
            for archive in pkg.iter("archive"):
                host_os = archive.findtext("host-os")
                if host_os != "windows":
                    continue
                complete = archive.find("complete")
                if complete is None:
                    continue
                url_text = complete.findtext("url")
                if url_text:
                    full_url = url_text if url_text.startswith("http") else f"{REPOSITORY_BASE_URL}{url_text}"
                    candidates.append((parts, full_url))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]
    except Exception:
        pass
    return FALLBACK_CMDLINE_TOOLS_URL


def download_and_install_cmdline_tools(
    sdk_root: Path,
    on_progress: Callable[[str], None],
) -> Path:
    """Download Windows Android Command-Line Tools and extract to `<sdk_root>/cmdline-tools/latest`."""
    url = resolve_latest_cmdline_tools_url()
    on_progress(f"Downloading Android Command-Line Tools from {url} ...")

    sdk_root.mkdir(parents=True, exist_ok=True)
    target_latest = sdk_root / "cmdline-tools" / "latest"

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        zip_path = tmp_path / "cmdline-tools.zip"

        last_percent = -1
        with urllib.request.urlopen(url, timeout=60) as resp, zip_path.open("wb") as out_file:
            total_header = resp.headers.get("Content-Length")
            total_bytes = int(total_header) if total_header and total_header.isdigit() else 0
            downloaded = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out_file.write(chunk)
                downloaded += len(chunk)
                if total_bytes > 0:
                    pct = int((downloaded * 100) / total_bytes)
                    if pct // 10 > last_percent // 10:
                        last_percent = pct
                        mb_done = downloaded / (1024 * 1024)
                        mb_total = total_bytes / (1024 * 1024)
                        on_progress(f"Download progress: {pct}% ({mb_done:.1f} / {mb_total:.1f} MB)")

        on_progress("Extracting Command-Line Tools...")
        extract_dir = tmp_path / "extracted"
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        inner_dir = extract_dir / "cmdline-tools"
        if not inner_dir.is_dir():
            # Fallback if archive root differs
            subdirs = [d for d in extract_dir.iterdir() if d.is_dir()]
            if not subdirs:
                raise SdkInstallError("Downloaded archive did not contain cmdline-tools directory.")
            inner_dir = subdirs[0]

        if target_latest.exists():
            shutil.rmtree(target_latest)
        target_latest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(inner_dir), str(target_latest))

    on_progress(f"Installed Command-Line Tools to {target_latest}")
    return target_latest


def install_openjdk_17(on_line: Callable[[str], None]) -> None:
    """Install Microsoft OpenJDK 17 via winget on Windows."""
    winget = shutil.which("winget")
    if not winget:
        raise SdkInstallError("winget was not found. Please install OpenJDK 17 manually from adoptium.net.")
    on_line("Installing Microsoft OpenJDK 17 via winget...")
    rc = stream_command(
        [
            winget,
            "install",
            "--id",
            "Microsoft.OpenJDK.17",
            "-e",
            "--accept-source-agreements",
            "--accept-package-agreements",
        ],
        on_line=on_line,
    )
    if rc != 0:
        raise SdkInstallError(f"winget OpenJDK install exited with code {rc}")


def accept_sdk_licenses(env: SdkEnvironment, on_line: Callable[[str], None]) -> None:
    """Accept Android SDK licenses via `sdkmanager --licenses`."""
    if not env.sdkmanager_path or not env.sdkmanager_path.is_file():
        raise SdkInstallError("sdkmanager.bat not found.")
    if not env.has_java:
        raise SdkInstallError("Java JDK is required before running sdkmanager.")

    proc_env = build_sdk_env(env.sdk_root, env.java_path)
    on_line("Accepting Android SDK licenses...")
    rc = stream_command(
        [str(env.sdkmanager_path), f"--sdk_root={env.sdk_root}", "--licenses"],
        on_line=on_line,
        env=proc_env,
        input_text="y\n" * 25,
    )
    if rc != 0:
        raise SdkInstallError(f"License acceptance failed with exit code {rc}")


def install_sdk_packages(
    env: SdkEnvironment,
    packages: list[str],
    on_line: Callable[[str], None],
) -> None:
    """Install Android SDK components (platform-tools, emulator, platforms, system-images)."""
    if not env.sdkmanager_path or not env.sdkmanager_path.is_file():
        raise SdkInstallError("sdkmanager.bat not found.")
    if not env.has_java:
        raise SdkInstallError("Java JDK is required before running sdkmanager.")
    if not packages:
        return

    accept_sdk_licenses(env, on_line)
    proc_env = build_sdk_env(env.sdk_root, env.java_path)
    on_line(f"Installing SDK packages: {', '.join(packages)}")
    cmd = [str(env.sdkmanager_path), f"--sdk_root={env.sdk_root}", *packages]
    rc = stream_command(cmd, on_line=on_line, env=proc_env, input_text="y\n" * 5)
    if rc != 0:
        raise SdkInstallError(f"sdkmanager exited with code {rc}")
