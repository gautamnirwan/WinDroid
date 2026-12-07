"""Translucent glass desktop application host using pywebview + Windows 11 Acrylic."""

from __future__ import annotations

import base64
import sys
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import webview

from .. import __version__
from ..adb_client import AdbClient
from ..avd_manager import AvdManager
from ..keymapper import (
    KeyBinding,
    KeymapProfile,
    KeymapperEngine,
    delete_profile as delete_keymap_profile,
    list_profiles as list_keymap_profiles,
    save_profile as save_keymap_profile,
)
from ..models import LaunchOptions, SdkEnvironment
from ..sdk_discovery import default_sdk_install_dir, discover_environment
from ..sdk_installer import (
    download_and_install_cmdline_tools,
    install_openjdk_17,
    install_sdk_packages,
)
from .win_glass import (
    apply_pill_region,
    clear_topmost,
    disable_emulator_always_on_top_setting,
    enable_translucent_glass,
    find_emulator_hwnds,
    focus_hwnd,
    get_foreground_hwnd,
    get_primary_screen_info,
    get_window_rect,
    minimize_hwnd,
    move_hwnd,
    toggle_hwnd_fullscreen,
    toggle_win32_maximize,
)


def _web_dir() -> Path:
    """Resolve UI assets directory both from source and inside a PyInstaller bundle."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        bundled = Path(base) / "droiddesk" / "ui" / "web"
        if bundled.is_dir():
            return bundled
    return Path(__file__).resolve().parent / "web"


class GlassApi:
    """Python backend API exposed to the translucent glass WebView2 frontend."""

    def __init__(self) -> None:
        self._window: Optional[webview.Window] = None
        self._controls_bar: Optional[webview.Window] = None
        self._overlay_win: Optional[webview.Window] = None
        self._overlay_open = False
        self._maximized = False
        self._lock = threading.Lock()
        self._logs: list[str] = []
        self._sdk_env = SdkEnvironment()
        self._active_serial: Optional[str] = None
        self._fullscreen_emu_hwnd: Optional[int] = None
        self._bar_visible = False
        self._watcher_running = False
        self._bar_size = (840, 46)
        self._keymapper = KeymapperEngine(on_status=self.log)

    def attach_windows(
        self,
        window: webview.Window,
        controls_bar: webview.Window,
        overlay_win: webview.Window,
    ) -> None:
        self._window = window
        self._controls_bar = controls_bar
        self._overlay_win = overlay_win

    def _controls_bar_hwnd(self) -> int:
        if self._controls_bar is None:
            return 0
        native = getattr(self._controls_bar, "native", None)
        if native is not None and hasattr(native, "Handle"):
            return int(native.Handle.ToInt64())
        return 0

    def _show_controls_bar(self) -> None:
        if self._controls_bar is not None and not self._bar_visible:
            try:
                self._controls_bar.show()
                _apply_glass_on_show(self._controls_bar)
                hwnd = self._controls_bar_hwnd()
                if hwnd:
                    apply_pill_region(hwnd)
                self._bar_visible = True
            except Exception:
                pass

    def _hide_controls_bar(self) -> None:
        if self._controls_bar is not None and self._bar_visible:
            try:
                self._controls_bar.hide()
                self._bar_visible = False
            except Exception:
                pass

    def _ensure_focus_watcher(self) -> None:
        if self._watcher_running:
            return
        self._watcher_running = True

        def _loop() -> None:
            while self._watcher_running and self._controls_bar is not None:
                target_hwnd = self._fullscreen_emu_hwnd
                if target_hwnd:
                    active_hwnds = find_emulator_hwnds(None)
                    if target_hwnd not in active_hwnds:
                        self._fullscreen_emu_hwnd = None
                        self._hide_controls_bar()
                    else:
                        clear_topmost(target_hwnd)
                        if self._overlay_open:
                            self._hide_controls_bar()
                        else:
                            fg = get_foreground_hwnd()
                            bar_hwnd = self._controls_bar_hwnd()
                            if fg == target_hwnd or (bar_hwnd and fg == bar_hwnd):
                                self._show_controls_bar()
                            else:
                                self._hide_controls_bar()
                time.sleep(0.25)

        threading.Thread(target=_loop, daemon=True).start()

    def _resolve_active_serial(self) -> Optional[str]:
        if self._active_serial:
            return self._active_serial
        if self._sdk_env.has_adb:
            try:
                devs = AdbClient(self._sdk_env).list_devices()
                if devs:
                    self._active_serial = devs[0].serial
                    return self._active_serial
            except Exception:
                pass
        return None

    def log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self._logs.append(f"[{stamp}] {message}")

    def get_logs(self, offset: int = 0) -> dict[str, Any]:
        with self._lock:
            chunk = self._logs[offset:]
            return {"lines": chunk, "next_offset": len(self._logs)}

    def clear_logs(self) -> dict[str, Any]:
        with self._lock:
            self._logs.clear()
        return {"ok": True}

    # ------------------------------------------------------------------ Window controls

    def _window_hwnd(self) -> int:
        if self._window is None:
            return 0
        native = getattr(self._window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            return int(native.Handle.ToInt64())
        return 0

    def window_minimize(self) -> None:
        if self._window:
            self._window.minimize()

    def window_toggle_maximize(self) -> None:
        hwnd = self._window_hwnd()
        if hwnd and toggle_win32_maximize(hwnd):
            self._maximized = True
        elif hwnd:
            self._maximized = False
        elif self._window:
            if self._maximized:
                self._window.restore()
            else:
                self._window.maximize()
            self._maximized = not self._maximized

    def window_toggle_fullscreen(self) -> dict[str, Any]:
        hwnd = self._window_hwnd()
        if hwnd:
            is_fs = toggle_hwnd_fullscreen(hwnd)
            return {"ok": True, "fullscreen": is_fs}
        if self._window:
            self._window.toggle_fullscreen()
            return {"ok": True, "fullscreen": True}
        return {"ok": False}

    def toggle_emulator_fullscreen(self, avd_name: Optional[str] = None) -> dict[str, Any]:
        hwnds = find_emulator_hwnds(avd_name)
        if not hwnds and avd_name:
            hwnds = find_emulator_hwnds(None)
        if not hwnds:
            return {"ok": False, "error": "No running Android Emulator window found."}
        is_fs = toggle_hwnd_fullscreen(hwnds[0], cover_taskbar=False)
        if is_fs:
            self._fullscreen_emu_hwnd = hwnds[0]
            self._show_controls_bar()
            self._ensure_focus_watcher()
        else:
            self._fullscreen_emu_hwnd = None
            self._hide_controls_bar()
        self.log(f"Emulator window fullscreen: {'ON' if is_fs else 'OFF'}")
        return {"ok": True, "fullscreen": is_fs}

    def minimize_emulator(self) -> dict[str, Any]:
        hwnds = find_emulator_hwnds(None)
        self._hide_controls_bar()
        for hwnd in hwnds:
            minimize_hwnd(hwnd)
        return {"ok": True}

    def enter_emulator_fullscreen(self, avd_name: Optional[str] = None) -> dict[str, Any]:
        hwnds = find_emulator_hwnds(avd_name)
        if not hwnds and avd_name:
            hwnds = find_emulator_hwnds(None)
        if not hwnds:
            return {"ok": False, "error": "No running Android Emulator window found."}
        clear_topmost(hwnds[0])
        toggle_hwnd_fullscreen(hwnds[0], force_fullscreen=True, cover_taskbar=False)
        self._fullscreen_emu_hwnd = hwnds[0]
        self._show_controls_bar()
        self._ensure_focus_watcher()
        self.log("Switched emulator to laptop fullscreen.")
        return {"ok": True, "fullscreen": True}

    def exit_emulator_fullscreen(self) -> dict[str, Any]:
        hwnds = find_emulator_hwnds(None)
        for hwnd in hwnds:
            toggle_hwnd_fullscreen(hwnd, force_fullscreen=False)
        if hwnds:
            self._fullscreen_emu_hwnd = hwnds[0]
            self._show_controls_bar()
            self._ensure_focus_watcher()
        else:
            self._fullscreen_emu_hwnd = None
            self._hide_controls_bar()
        self.log("Switched emulator to movable window.")
        return {"ok": True, "fullscreen": False}

    def active_send_key(self, key: str) -> dict[str, Any]:
        serial = self._resolve_active_serial()
        if not serial:
            return {"ok": False, "error": "No active emulator"}
        return self.send_key(serial, key)

    def active_set_rotation(self, landscape: bool) -> dict[str, Any]:
        serial = self._resolve_active_serial()
        if not serial:
            return {"ok": False, "error": "No active emulator"}
        return self.set_rotation(serial, landscape)

    def stop_active_emulator(self) -> dict[str, Any]:
        serial = self._resolve_active_serial()
        self._keymapper.stop()
        self._hide_controls_bar()
        if not serial:
            return {"ok": False}
        return self.stop_device(serial)

    def restart_active_emulator(self) -> dict[str, Any]:
        serial = self._resolve_active_serial()
        if not serial:
            return {"ok": False, "error": "No active emulator"}
        return self.restart_device(serial)

    def shutdown_active_emulator(self) -> dict[str, Any]:
        serial = self._resolve_active_serial()
        self._keymapper.stop()
        self._hide_controls_bar()
        if not serial:
            return {"ok": False, "error": "No active emulator"}
        return self.shutdown_device(serial)

    def restart_device(self, serial: str) -> dict[str, Any]:
        try:
            AdbClient(self._sdk_env).reboot_device(serial)
            self.log(f"Restarting tablet ({serial})...")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def shutdown_device(self, serial: str) -> dict[str, Any]:
        try:
            self._keymapper.stop()
            AdbClient(self._sdk_env).shutdown_device(serial)
            self.log(f"Shutting down tablet ({serial})...")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def cleanup_controls_bar(self) -> None:
        self._watcher_running = False
        self._fullscreen_emu_hwnd = None
        self._overlay_open = False
        self._keymapper.stop()
        if self._overlay_win:
            try:
                self._overlay_win.destroy()
            except Exception:
                pass
            self._overlay_win = None
        if self._controls_bar:
            try:
                self._controls_bar.destroy()
            except Exception:
                pass
            self._controls_bar = None

    def window_close(self) -> None:
        self.cleanup_controls_bar()
        if self._window:
            self._window.destroy()

    # ------------------------------------------------------------------ Environment & AVDs

    def get_state(self, custom_sdk: Optional[str] = None) -> dict[str, Any]:
        sdk_path = Path(custom_sdk) if custom_sdk else None
        env = discover_environment(custom_sdk_root=sdk_path, check_virt=True)
        self._sdk_env = env

        avds = AvdManager(env).list_avds()
        webcams = AvdManager(env).list_webcams()
        devices = []
        if env.has_adb:
            try:
                devices = AdbClient(env).list_devices()
                if devices:
                    self._active_serial = devices[0].serial
            except Exception as exc:
                self.log(f"ADB warning: {exc}")

        env_dict = {
            "java_path": str(env.java_path) if env.java_path else None,
            "java_version": env.java_version,
            "sdk_root": str(env.sdk_root or default_sdk_install_dir()),
            "adb_path": str(env.adb_path) if env.adb_path else None,
            "emulator_path": str(env.emulator_path) if env.emulator_path else None,
            "sdkmanager_path": str(env.sdkmanager_path) if env.sdkmanager_path else None,
            "avdmanager_path": str(env.avdmanager_path) if env.avdmanager_path else None,
            "installed_system_images": env.installed_system_images,
            "virtualization_hint": env.virtualization_hint,
            "has_java": env.has_java,
            "has_sdk_tools": env.has_sdk_tools,
            "has_adb": env.has_adb,
            "has_emulator": env.has_emulator,
            "is_ready_to_run": env.is_ready_to_run,
        }

        avd_dicts = [
            {
                **asdict(avd),
                "ini_path": str(avd.ini_path) if avd.ini_path else None,
                "avd_dir": str(avd.avd_dir) if avd.avd_dir else None,
                "display_target": avd.display_target,
            }
            for avd in avds
        ]
        dev_dicts = [asdict(dev) for dev in devices]
        return {"env": env_dict, "avds": avd_dicts, "devices": dev_dicts, "webcams": webcams}

    def create_avd(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            self.log(f"Creating AVD '{payload['name']}'...")
            avd = AvdManager(self._sdk_env).create_avd(
                name=payload["name"],
                system_image=payload["system_image"],
                device_id=payload.get("device_id", "pixel_8"),
                ram_mb=int(payload.get("ram_mb", 4096)),
                disk_size=payload.get("disk_size", "8G"),
            )
            self.log(f"Created AVD '{avd.name}'.")
            return {"ok": True, "name": avd.name}
        except Exception as exc:
            self.log(f"ERROR creating AVD: {exc}")
            return {"ok": False, "error": str(exc)}

    def update_avd_hardware(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = payload.get("name", "").strip()
        if not name:
            return {"ok": False, "error": "Missing device name."}
        if find_emulator_hwnds(name):
            return {"ok": False, "error": "Shut down the running tablet first before changing RAM/Storage so your data stays safe."}
        try:
            self.log(f"Updating hardware for '{name}' (preserving apps & logins)...")
            avd = AvdManager(self._sdk_env).update_hardware(
                name=name,
                ram_mb=int(payload.get("ram_mb", 4096)),
                cpu_cores=int(payload.get("cpu_cores", 4)),
                disk_size=str(payload.get("disk_size", "12G")),
            )
            self.log(f"Updated '{avd.name}': {avd.ram_mb} MB RAM, {avd.cpu_cores} CPU cores, {avd.disk_size} storage (data preserved).")
            return {"ok": True}
        except Exception as exc:
            self.log(f"ERROR updating hardware: {exc}")
            return {"ok": False, "error": str(exc)}

    def delete_avd(self, name: str) -> dict[str, Any]:
        try:
            AvdManager(self._sdk_env).delete_avd(name)
            self.log(f"Deleted AVD '{name}'.")
            return {"ok": True}
        except Exception as exc:
            self.log(f"ERROR deleting AVD: {exc}")
            return {"ok": False, "error": str(exc)}

    def launch_avd(self, name: str, opts: dict[str, Any]) -> dict[str, Any]:
        try:
            cinema = bool(opts.get("fullscreen_cinema", False))
            options = LaunchOptions(
                gpu_mode=opts.get("gpu_mode", "auto"),
                cold_boot=bool(opts.get("cold_boot", False)),
                wipe_data=bool(opts.get("wipe_data", False)),
                no_audio=bool(opts.get("no_audio", False)),
                enable_mic=bool(opts.get("enable_mic", True)),
                camera_front=opts.get("camera_front", "webcam0"),
                camera_back=opts.get("camera_back", "webcam0"),
                no_skin=bool(opts.get("no_skin", False)) or cinema,
                fullscreen_cinema=cinema,
            )
            disable_emulator_always_on_top_setting()
            self.log(f"Launching '{name}' (GPU: {options.gpu_mode}, Cinema Fullscreen: {cinema})...")
            proc = AvdManager(self._sdk_env).launch_avd(name, options)

            def _stream() -> None:
                if proc.stdout is not None:
                    for line in proc.stdout:
                        cleaned = line.rstrip("\r\n")
                        if cleaned:
                            self.log(f"[emu:{name}] {cleaned}")
                    proc.stdout.close()
                rc = proc.wait()
                self._fullscreen_emu_hwnd = None
                self._hide_controls_bar()
                self.log(f"Emulator '{name}' exited (code {rc}).")

            threading.Thread(target=_stream, daemon=True).start()

            def _post_boot_input_setup() -> None:
                if not self._sdk_env.has_adb:
                    return
                deadline = time.time() + 60.0
                client = AdbClient(self._sdk_env)
                while time.time() < deadline and proc.poll() is None:
                    try:
                        for dev in client.list_devices():
                            if dev.boot_completed:
                                client.enable_soft_keyboard_with_hardware(dev.serial)
                                return
                    except Exception:
                        pass
                    time.sleep(2.0)

            threading.Thread(target=_post_boot_input_setup, daemon=True).start()

            def _setup_emulator_window() -> None:
                deadline = time.time() + 30.0
                while time.time() < deadline and proc.poll() is None:
                    hwnds = find_emulator_hwnds(name)
                    if hwnds:
                        time.sleep(1.5)
                        clear_topmost(hwnds[0])
                        self._fullscreen_emu_hwnd = hwnds[0]
                        if cinema:
                            toggle_hwnd_fullscreen(hwnds[0], force_fullscreen=True, cover_taskbar=False)
                            self.log(f"Switched '{name}' to taskbar-friendly fullscreen (non-topmost).")
                        else:
                            self.log(f"Opened '{name}' in windowed mode with floating control bar.")
                        self._show_controls_bar()
                        self._ensure_focus_watcher()
                        return
                    time.sleep(0.5)

            threading.Thread(target=_setup_emulator_window, daemon=True).start()

            return {"ok": True}
        except Exception as exc:
            self.log(f"ERROR launching '{name}': {exc}")
            return {"ok": False, "error": str(exc)}

    def stop_device(self, serial: str) -> dict[str, Any]:
        try:
            AdbClient(self._sdk_env).kill_emulator(serial)
            self.log(f"Stopped {serial}.")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------------ APKs & Apps

    def pick_apk_files(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "paths": []}
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=("Android APK (*.apk)", "All files (*.*)"),
        )
        return {"ok": True, "paths": list(result) if result else []}

    def install_apks(self, serial: str, paths: list[str], grant_permissions: bool = True) -> dict[str, Any]:
        try:
            client = AdbClient(self._sdk_env)
            apk_paths = [Path(p) for p in paths]
            self.log(f"Installing {len(apk_paths)} APK(s) on {serial}...")
            if len(apk_paths) == 1:
                out = client.install_apk(serial, apk_paths[0], grant_permissions=grant_permissions)
            else:
                out = client.install_multiple_apks(serial, apk_paths, grant_permissions=grant_permissions)
            self.log(f"APK install result: {out}")
            return {"ok": True, "output": out}
        except Exception as exc:
            self.log(f"ERROR installing APK: {exc}")
            return {"ok": False, "error": str(exc)}

    def list_apps(self, serial: str, include_system: bool = False) -> dict[str, Any]:
        try:
            apps = AdbClient(self._sdk_env).list_packages(serial, include_system=include_system)
            return {"ok": True, "apps": [asdict(a) for a in apps]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def launch_app(self, serial: str, pkg: str) -> dict[str, Any]:
        try:
            out = AdbClient(self._sdk_env).launch_package(serial, pkg)
            self.log(f"Launched {pkg}: {out}")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def force_stop_app(self, serial: str, pkg: str) -> dict[str, Any]:
        try:
            AdbClient(self._sdk_env).force_stop(serial, pkg)
            self.log(f"Force stopped {pkg}.")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def clear_app_data(self, serial: str, pkg: str) -> dict[str, Any]:
        try:
            out = AdbClient(self._sdk_env).clear_data(serial, pkg)
            self.log(f"Cleared data for {pkg}: {out}")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def uninstall_app(self, serial: str, pkg: str) -> dict[str, Any]:
        try:
            out = AdbClient(self._sdk_env).uninstall_package(serial, pkg)
            self.log(f"Uninstalled {pkg}: {out}")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------------ Device Controls

    def send_key(self, serial: str, key: str) -> dict[str, Any]:
        try:
            AdbClient(self._sdk_env).send_keyevent(serial, key)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def set_rotation(self, serial: str, landscape: bool) -> dict[str, Any]:
        try:
            AdbClient(self._sdk_env).set_rotation(serial, landscape)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def send_text(self, serial: str, text: str) -> dict[str, Any]:
        try:
            AdbClient(self._sdk_env).input_text(serial, text)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def open_url(self, serial: str, url: str) -> dict[str, Any]:
        try:
            AdbClient(self._sdk_env).open_url(serial, url)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def push_file_dialog(self, serial: str) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": ""}
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False)
        if not chosen:
            return {"ok": False, "error": ""}
        try:
            out = AdbClient(self._sdk_env).push_file(serial, Path(chosen[0]))
            self.log(f"Pushed file: {out}")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def capture_screenshot(self, serial: str) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": ""}
        default_name = f"android_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=default_name,
            file_types=("PNG Image (*.png)",),
        )
        if not chosen:
            return {"ok": False, "error": ""}
        save_path = Path(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
        try:
            AdbClient(self._sdk_env).take_screenshot(serial, save_path)
            encoded = base64.b64encode(save_path.read_bytes()).decode("ascii")
            self.log(f"Saved screenshot to {save_path}")
            return {"ok": True, "path": str(save_path), "data_url": f"data:image/png;base64,{encoded}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------------ Game Keymapper

    def get_keymaps(self) -> dict[str, Any]:
        profiles = list_keymap_profiles()
        return {
            "ok": True,
            "armed": self._keymapper.is_armed,
            "aim_active": self._keymapper.is_aim_active,
            "profiles": [
                {"name": p.name, "bindings": [asdict(b) for b in p.bindings]}
                for p in profiles
            ],
        }

    def save_keymap(self, profile_dict: dict[str, Any]) -> dict[str, Any]:
        try:
            bindings = [KeyBinding(**item) for item in profile_dict.get("bindings", [])]
            prof = KeymapProfile(name=profile_dict["name"], bindings=bindings)
            save_keymap_profile(prof)
            self.log(f"Saved keymap profile '{prof.name}'.")
            return {"ok": True, "name": prof.name}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def delete_keymap(self, name: str) -> dict[str, Any]:
        ok = delete_keymap_profile(name)
        return {"ok": ok}

    def start_keymapper(self, serial: str, profile_dict: dict[str, Any]) -> dict[str, Any]:
        try:
            bindings = [KeyBinding(**item) for item in profile_dict.get("bindings", [])]
            prof = KeymapProfile(name=profile_dict.get("name", "Active"), bindings=bindings)
            screen_size = AdbClient(self._sdk_env).get_screen_size(serial)
            self._keymapper.start(self._sdk_env, serial, prof, screen_size=screen_size)
            return {"ok": True, "armed": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def stop_keymapper(self) -> dict[str, Any]:
        self._keymapper.stop()
        return {"ok": True, "armed": False}

    def toggle_keymapper(self) -> dict[str, Any]:
        if not self._keymapper._running:
            serial = self._resolve_active_serial()
            profiles = list_keymap_profiles()
            if not serial or not profiles:
                return {"ok": False, "error": "Boot tablet & save a keymap first."}
            screen_size = AdbClient(self._sdk_env).get_screen_size(serial)
            self._keymapper.start(self._sdk_env, serial, profiles[0], screen_size=screen_size)
            return {"ok": True, "armed": True}
        armed = self._keymapper.toggle_armed()
        return {"ok": True, "armed": armed}

    def _overlay_hwnd(self) -> int:
        if self._overlay_win is None:
            return 0
        native = getattr(self._overlay_win, "native", None)
        if native is not None and hasattr(native, "Handle"):
            return int(native.Handle.ToInt64())
        return 0

    def open_keymap_overlay(self) -> dict[str, Any]:
        """Show the transparent keymap editor directly over the running Android Emulator window."""
        if self._overlay_win is None:
            return {"ok": False, "error": "Overlay window unavailable."}
        hwnds = find_emulator_hwnds(None)
        if not hwnds:
            return {"ok": False, "error": "Launch Android_17_Tablet first so the overlay can align over your game."}
        rect = get_window_rect(hwnds[0])
        self._keymapper.stop()
        self._overlay_open = True
        self._hide_controls_bar()
        self._overlay_win.show()
        oh = self._overlay_hwnd()
        if oh and rect:
            move_hwnd(oh, rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1])
            focus_hwnd(oh)
        return {"ok": True}

    def close_keymap_overlay(self) -> dict[str, Any]:
        self._overlay_open = False
        if self._overlay_win is not None:
            try:
                self._overlay_win.hide()
            except Exception:
                pass
        hwnds = find_emulator_hwnds(None)
        if hwnds:
            focus_hwnd(hwnds[0])
            self._show_controls_bar()
        return {"ok": True}

    def save_and_arm_from_overlay(self, profile_dict: dict[str, Any]) -> dict[str, Any]:
        saved = self.save_keymap(profile_dict)
        if not saved.get("ok"):
            return saved
        serial = self._resolve_active_serial()
        self.close_keymap_overlay()
        if not serial:
            return {"ok": False, "error": "No running emulator found."}
        res = self.start_keymapper(serial, profile_dict)
        hwnds = find_emulator_hwnds(None)
        if hwnds:
            focus_hwnd(hwnds[0])
        return res

    def capture_game_frame(self, serial: str) -> dict[str, Any]:
        import tempfile

        try:
            with tempfile.TemporaryDirectory() as tmp:
                out_png = Path(tmp) / "frame.png"
                AdbClient(self._sdk_env).take_screenshot(serial, out_png)
                encoded = base64.b64encode(out_png.read_bytes()).decode("ascii")
            return {"ok": True, "data_url": f"data:image/png;base64,{encoded}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # ------------------------------------------------------------------ SDK Setup

    def pick_sdk_folder(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "path": ""}
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return {"ok": True, "path": chosen[0] if chosen else ""}

    def install_java(self) -> dict[str, Any]:
        try:
            install_openjdk_17(self.log)
            return {"ok": True}
        except Exception as exc:
            self.log(f"ERROR installing Java: {exc}")
            return {"ok": False, "error": str(exc)}

    def install_cmdline_tools(self, sdk_root: str) -> dict[str, Any]:
        try:
            target = Path(sdk_root) if sdk_root else default_sdk_install_dir()
            download_and_install_cmdline_tools(target, self.log)
            return {"ok": True}
        except Exception as exc:
            self.log(f"ERROR installing cmdline-tools: {exc}")
            return {"ok": False, "error": str(exc)}

    def install_emulator_stack(self, sdk_root: str, api_level: str, variant: str) -> dict[str, Any]:
        try:
            target = Path(sdk_root) if sdk_root else default_sdk_install_dir()
            env = discover_environment(custom_sdk_root=target, check_virt=False)
            packages = [
                "platform-tools",
                "emulator",
                f"platforms;{api_level}",
                f"system-images;{api_level};{variant};x86_64",
            ]
            install_sdk_packages(env, packages, self.log)
            return {"ok": True}
        except Exception as exc:
            self.log(f"ERROR installing SDK packages: {exc}")
            return {"ok": False, "error": str(exc)}


def _apply_glass_on_show(window: webview.Window) -> None:
    """Apply Windows 11 Acrylic translucency once the native WinForms window exists."""
    try:
        native = getattr(window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            hwnd = int(native.Handle.ToInt64())
            enable_translucent_glass(hwnd)
    except Exception:
        pass


def launch_glass_app() -> None:
    """Create and run the translucent glass DroidDesk desktop window."""
    api = GlassApi()
    web_root = _web_dir()
    index_html = web_root / "index.html"
    controls_html = web_root / "floating_controls.html"
    overlay_html = web_root / "keymap_overlay.html"

    scr = get_primary_screen_info()
    bar_width, bar_height = 840, 46
    bar_x = max(20, (scr["logical_width"] - bar_width) // 2)

    window = webview.create_window(
        title=f"DroidDesk v{__version__}",
        url=index_html.as_uri(),
        js_api=api,
        width=1120,
        height=780,
        min_size=(920, 640),
        frameless=True,
        transparent=True,
        easy_drag=False,
    )
    controls_bar = webview.create_window(
        title="DroidDesk Floating Controls",
        url=controls_html.as_uri(),
        js_api=api,
        width=bar_width,
        height=bar_height,
        min_size=(300, 42),
        x=bar_x,
        y=8,
        frameless=True,
        transparent=True,
        on_top=True,
        hidden=True,
        resizable=False,
        easy_drag=False,
    )
    overlay_win = webview.create_window(
        title="DroidDesk On-Screen Keymapper",
        url=overlay_html.as_uri(),
        js_api=api,
        width=scr["logical_width"],
        height=scr["logical_height"],
        x=0,
        y=0,
        frameless=True,
        transparent=True,
        on_top=True,
        hidden=True,
        resizable=False,
        easy_drag=False,
    )
    api._bar_size = (bar_width, bar_height)
    api.attach_windows(window, controls_bar, overlay_win)
    window.events.shown += lambda: _apply_glass_on_show(window)
    window.events.closing += lambda: api.cleanup_controls_bar()
    webview.start(gui="edgechromium")
