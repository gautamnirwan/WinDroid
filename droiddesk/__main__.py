"""CLI and GUI entry point for DroidDesk."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from .avd_manager import AvdManager
from .sdk_discovery import discover_environment


def print_diagnostics(sdk_root: Optional[Path] = None) -> int:
    """Print environment readiness and detected AVDs to stdout."""
    env = discover_environment(custom_sdk_root=sdk_root, check_virt=True)
    avds = AvdManager(env).list_avds()

    print("=== DroidDesk Environment Check ===")
    print(f"Java JDK:         {env.java_path or 'MISSING'} ({env.java_version or 'N/A'})")
    print(f"Android SDK Root: {env.sdk_root or 'MISSING'}")
    print(f"sdkmanager:       {env.sdkmanager_path or 'MISSING'}")
    print(f"avdmanager:       {env.avdmanager_path or 'MISSING'}")
    print(f"emulator:         {env.emulator_path or 'MISSING'}")
    print(f"adb:              {env.adb_path or 'MISSING'}")
    print(f"System Images:    {len(env.installed_system_images)}")
    for img in env.installed_system_images:
        print(f"  - {img}")
    print(f"Virtualization:   {env.virtualization_hint}")
    print(f"Configured AVDs:  {len(avds)}")
    for avd in avds:
        print(f"  - {avd.name} ({avd.display_target}, {avd.ram_mb} MB RAM)")
    print(f"Ready to run:     {'YES' if env.is_ready_to_run else 'NO (open GUI -> SDK & Setup)'}")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="DroidDesk — Android Emulator Manager for Windows")
    parser.add_argument("--check", action="store_true", help="Print SDK and AVD diagnostics without opening GUI")
    parser.add_argument("--tk", action="store_true", help="Launch fallback Tkinter UI instead of translucent glass UI")
    parser.add_argument("--sdk-root", type=Path, default=None, help="Optional custom Android SDK directory")
    args = parser.parse_args(argv)

    if args.check:
        return print_diagnostics(args.sdk_root)

    if args.tk:
        from .ui.app import DroidDeskApp

        app = DroidDeskApp()
        app.mainloop()
        return 0

    from .ui.glass_app import launch_glass_app

    launch_glass_app()
    return 0


if __name__ == "__main__":
    sys.exit(main())
