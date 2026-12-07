"""Subprocess and environment helpers for DroidDesk."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional


def no_window_flags() -> int:
    """Return CREATE_NO_WINDOW on Windows to avoid flashing console popups."""
    if sys.platform == "win32":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return 0


def build_sdk_env(
    sdk_root: Optional[Path] = None,
    java_path: Optional[Path] = None,
) -> dict[str, str]:
    """Build an environment dict with ANDROID_HOME, JAVA_HOME, and updated PATH."""
    env = os.environ.copy()
    extra_path_entries: list[str] = []

    if java_path is not None:
        # java_path may be .../bin/java.exe -> JAVA_HOME is parent of bin
        java_home = java_path.parent.parent if java_path.parent.name.lower() == "bin" else java_path.parent
        env["JAVA_HOME"] = str(java_home)
        extra_path_entries.append(str(java_home / "bin"))

    if sdk_root is not None:
        sdk_str = str(sdk_root)
        env["ANDROID_HOME"] = sdk_str
        env["ANDROID_SDK_ROOT"] = sdk_str
        for sub in (
            sdk_root / "platform-tools",
            sdk_root / "emulator",
            sdk_root / "cmdline-tools" / "latest" / "bin",
        ):
            if sub.exists():
                extra_path_entries.append(str(sub))

    if extra_path_entries:
        existing_path = env.get("PATH", "")
        env["PATH"] = os.pathsep.join(extra_path_entries + ([existing_path] if existing_path else []))

    return env


def prepare_command(cmd: list[str]) -> list[str] | str:
    """On Windows, quote `;` / `=` / space args when invoking `.bat`/`.cmd` scripts."""
    if sys.platform == "win32" and cmd and cmd[0].lower().endswith((".bat", ".cmd")):
        parts: list[str] = []
        for arg in cmd:
            if not arg or any(ch in arg for ch in ' \t";=&|^<>(),'):
                escaped = arg.replace('"', '\\"')
                parts.append(f'"{escaped}"')
            else:
                parts.append(arg)
        return " ".join(parts)
    return cmd


def run_command(
    cmd: list[str],
    env: Optional[dict[str, str]] = None,
    input_text: Optional[str] = None,
    timeout: Optional[int] = 60,
    cwd: Optional[Path] = None,
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess synchronously with UTF-8 output and no flashing console."""
    return subprocess.run(
        prepare_command(cmd),
        env=env,
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
        creationflags=no_window_flags(),
    )


def stream_command(
    cmd: list[str],
    on_line: Callable[[str], None],
    env: Optional[dict[str, str]] = None,
    input_text: Optional[str] = None,
    cwd: Optional[Path] = None,
) -> int:
    """Run a subprocess and stream merged stdout/stderr lines to on_line."""
    proc = subprocess.Popen(
        prepare_command(cmd),
        env=env,
        stdin=subprocess.PIPE if input_text is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd) if cwd else None,
        creationflags=no_window_flags(),
    )
    if input_text is not None and proc.stdin is not None:
        try:
            proc.stdin.write(input_text)
            proc.stdin.close()
        except OSError:
            pass

    if proc.stdout is not None:
        for line in proc.stdout:
            cleaned = line.rstrip("\r\n")
            if cleaned:
                on_line(cleaned)
        proc.stdout.close()

    return proc.wait()
