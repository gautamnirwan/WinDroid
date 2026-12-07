"""Game keyboard & mouse keymapper engine (true multi-touch) and profile storage."""

from __future__ import annotations

import ctypes
import json
import math
import re
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .models import SdkEnvironment
from .process_utils import build_sdk_env, no_window_flags, run_command
from .sdk_discovery import portable_runtime_dir
from .ui.win_glass import find_emulator_hwnds, get_foreground_hwnd, get_window_rect


VK_MAP: dict[str, int] = {
    "LMB": 0x01,
    "RMB": 0x02,
    "MMB": 0x04,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "SHIFT": 0x10,
    "CTRL": 0x11,
    "ALT": 0x12,
    "ESC": 0x1B,
    "SPACE": 0x20,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "TILDE": 0xC0,  # ` / ~ key
    **{str(i): 0x30 + i for i in range(10)},
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
}

# Linux input event constants for virtio_input_multi_touch_1 (0..32767)
EV_SYN = 0
EV_ABS = 3
SYN_REPORT = 0
ABS_MT_SLOT = 0x2F         # 47
ABS_MT_POSITION_X = 0x35   # 53
ABS_MT_POSITION_Y = 0x36   # 54
ABS_MT_TRACKING_ID = 0x39  # 57
ABS_MT_PRESSURE = 0x3A     # 58
MT_MAX_COORD = 32767


@dataclass
class KeyBinding:
    """Single key/joystick/aim mapping positioned in normalized [0..1] screen coords."""

    id: str
    kind: str  # "tap", "wasd", "aim"
    label: str
    key: str  # e.g. "SPACE", "LMB", "WASD", "MOUSE"
    nx: float
    ny: float
    radius: float = 0.10
    sensitivity: float = 1.6


@dataclass
class KeymapProfile:
    """Saved keymap configuration for a game."""

    name: str
    bindings: list[KeyBinding] = field(default_factory=list)


def keymaps_dir() -> Path:
    """Store keymap profiles inside portable `runtime/keymaps` when available."""
    runtime = portable_runtime_dir()
    if runtime.is_dir():
        target = runtime / "keymaps"
    else:
        target = Path.home() / ".android" / "droiddesk_keymaps"
    target.mkdir(parents=True, exist_ok=True)
    return target


def default_presets() -> list[KeymapProfile]:
    """Built-in starter game control profiles."""
    return [
        KeymapProfile(
            name="BGMI_FreeFire_FPS",
            bindings=[
                KeyBinding("wasd_1", "wasd", "Move", "WASD", 0.16, 0.72, radius=0.10),
                KeyBinding("aim_1", "aim", "Aim Look (F2 / ~)", "MOUSE", 0.68, 0.45, sensitivity=1.7),
                KeyBinding("tap_fire", "tap", "Fire", "LMB", 0.87, 0.72),
                KeyBinding("tap_scope", "tap", "Scope", "RMB", 0.92, 0.45),
                KeyBinding("tap_jump", "tap", "Jump", "SPACE", 0.92, 0.62),
                KeyBinding("tap_reload", "tap", "Reload", "R", 0.76, 0.88),
                KeyBinding("tap_crouch", "tap", "Crouch", "C", 0.85, 0.88),
                KeyBinding("tap_prone", "tap", "Prone", "Z", 0.93, 0.88),
                KeyBinding("tap_use", "tap", "Loot / F", "F", 0.67, 0.56),
                KeyBinding("tap_bag", "tap", "Bag", "TAB", 0.12, 0.88),
                KeyBinding("tap_w1", "tap", "Gun 1", "1", 0.44, 0.89),
                KeyBinding("tap_w2", "tap", "Gun 2", "2", 0.56, 0.89),
            ],
        ),
        KeymapProfile(
            name="MOBA_Action",
            bindings=[
                KeyBinding("wasd_1", "wasd", "Move", "WASD", 0.16, 0.74, radius=0.10),
                KeyBinding("tap_atk", "tap", "Attack", "LMB", 0.89, 0.79),
                KeyBinding("tap_s1", "tap", "Skill 1", "Q", 0.76, 0.84),
                KeyBinding("tap_s2", "tap", "Skill 2", "E", 0.80, 0.68),
                KeyBinding("tap_ult", "tap", "Ultimate", "R", 0.88, 0.56),
                KeyBinding("tap_dash", "tap", "Dash", "SPACE", 0.70, 0.88),
            ],
        ),
        KeymapProfile(
            name="Racing_Arcade",
            bindings=[
                KeyBinding("tap_left", "tap", "Steer Left", "A", 0.15, 0.76),
                KeyBinding("tap_right", "tap", "Steer Right", "D", 0.32, 0.76),
                KeyBinding("tap_nitro", "tap", "Nitro", "W", 0.88, 0.64),
                KeyBinding("tap_brake", "tap", "Brake", "S", 0.75, 0.79),
                KeyBinding("tap_drift", "tap", "Drift", "SPACE", 0.88, 0.82),
            ],
        ),
    ]


def ensure_default_profiles(directory: Optional[Path] = None) -> None:
    target = directory or keymaps_dir()
    target.mkdir(parents=True, exist_ok=True)
    if not any(target.glob("*.json")):
        for preset in default_presets():
            save_profile(preset, target)


def list_profiles(directory: Optional[Path] = None) -> list[KeymapProfile]:
    target = directory or keymaps_dir()
    ensure_default_profiles(target)
    profiles: list[KeymapProfile] = []
    for path in sorted(target.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            bindings = [KeyBinding(**item) for item in raw.get("bindings", [])]
            profiles.append(KeymapProfile(name=raw.get("name", path.stem), bindings=bindings))
        except Exception:
            continue
    return profiles


def save_profile(profile: KeymapProfile, directory: Optional[Path] = None) -> Path:
    target = directory or keymaps_dir()
    target.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in profile.name.strip()) or "Custom"
    profile.name = safe_name
    out_path = target / f"{safe_name}.json"
    payload = {
        "name": profile.name,
        "bindings": [asdict(b) for b in profile.bindings],
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path


def delete_profile(name: str, directory: Optional[Path] = None) -> bool:
    target = directory or keymaps_dir()
    path = target / f"{name}.json"
    if path.is_file():
        path.unlink()
        return True
    return False


def norm_to_screen(nx: float, ny: float, width: int, height: int) -> tuple[int, int]:
    """Clamp normalized `[0..1]` coordinates and convert to integer screen/touch coords."""
    cx = max(0.0, min(1.0, float(nx)))
    cy = max(0.0, min(1.0, float(ny)))
    return int(round(cx * max(1, width - 1))), int(round(cy * max(1, height - 1)))


def compute_wasd_target(
    pressed_dirs: set[str],
    center_x: int,
    center_y: int,
    radius_px: int,
) -> Optional[tuple[int, int]]:
    """Return target `(x, y)` around joystick center for currently pressed W/A/S/D keys."""
    dx = 0.0
    dy = 0.0
    if "W" in pressed_dirs:
        dy -= 1.0
    if "S" in pressed_dirs:
        dy += 1.0
    if "A" in pressed_dirs:
        dx -= 1.0
    if "D" in pressed_dirs:
        dx += 1.0

    if dx == 0.0 and dy == 0.0:
        return None
    length = math.hypot(dx, dy)
    dx /= length
    dy /= length
    return (
        center_x + int(round(dx * radius_px)),
        center_y + int(round(dy * radius_px)),
    )


def build_mt_down_commands(dev_path: str, slot: int, tracking_id: int, mt_x: int, mt_y: int) -> list[str]:
    """Build Linux Protocol-B multi-touch DOWN `sendevent` commands for a slot."""
    return [
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_SLOT} {slot}",
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_TRACKING_ID} {tracking_id}",
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_POSITION_X} {mt_x}",
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_POSITION_Y} {mt_y}",
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_PRESSURE} 512",
        f"sendevent {dev_path} {EV_SYN} {SYN_REPORT} 0",
    ]


def build_mt_move_commands(dev_path: str, slot: int, mt_x: int, mt_y: int) -> list[str]:
    """Build Linux Protocol-B multi-touch MOVE `sendevent` commands for an active slot."""
    return [
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_SLOT} {slot}",
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_POSITION_X} {mt_x}",
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_POSITION_Y} {mt_y}",
        f"sendevent {dev_path} {EV_SYN} {SYN_REPORT} 0",
    ]


def build_mt_up_commands(dev_path: str, slot: int) -> list[str]:
    """Build Linux Protocol-B multi-touch UP `sendevent` commands for a slot."""
    return [
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_SLOT} {slot}",
        f"sendevent {dev_path} {EV_ABS} {ABS_MT_TRACKING_ID} -1",
        f"sendevent {dev_path} {EV_SYN} {SYN_REPORT} 0",
    ]


def parse_primary_touch_device(getevent_output: str) -> Optional[str]:
    """Find the `/dev/input/eventX` path for `virtio_input_multi_touch_1`."""
    for block in getevent_output.split("add device "):
        if re.search(r'"virtio_input_multi_touch_1"', block):
            m = re.search(r"(/dev/input/event\d+)", block)
            if m:
                return m.group(1)
    return None


class PersistentMultiTouch:
    """Simultaneous 10-finger touch injector via `sendevent` (or `motionevent` fallback)."""

    def __init__(self, sdk_env: SdkEnvironment, serial: str) -> None:
        self.sdk_env = sdk_env
        self.serial = serial
        self._proc: Optional[subprocess.Popen[str]] = None
        self._lock = threading.Lock()
        self._touch_dev: Optional[str] = self._detect_touch_device()
        self._next_tracking_id = 100

    def _detect_touch_device(self) -> Optional[str]:
        if not self.sdk_env.has_adb or self.sdk_env.adb_path is None:
            return None
        try:
            env = build_sdk_env(self.sdk_env.sdk_root, self.sdk_env.java_path)
            proc = run_command(
                [str(self.sdk_env.adb_path), "-s", self.serial, "shell", "getevent", "-p"],
                env=env,
                timeout=6,
            )
            return parse_primary_touch_device(proc.stdout)
        except Exception:
            return None

    def _ensure_proc(self) -> Optional[subprocess.Popen[str]]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        if not self.sdk_env.has_adb or self.sdk_env.adb_path is None:
            return None
        env = build_sdk_env(self.sdk_env.sdk_root, self.sdk_env.java_path)
        self._proc = subprocess.Popen(
            [str(self.sdk_env.adb_path), "-s", self.serial, "shell"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            creationflags=no_window_flags(),
        )
        return self._proc

    def _write_batch(self, lines: list[str]) -> None:
        with self._lock:
            proc = self._ensure_proc()
            if proc is None or proc.stdin is None:
                return
            try:
                proc.stdin.write("; ".join(lines) + "\n")
                proc.stdin.flush()
            except OSError:
                self.close()

    def down(self, slot: int, nx: float, ny: float, screen_w: int, screen_h: int) -> None:
        if self._touch_dev:
            self._next_tracking_id += 1
            mx, my = norm_to_screen(nx, ny, MT_MAX_COORD + 1, MT_MAX_COORD + 1)
            self._write_batch(build_mt_down_commands(self._touch_dev, slot, self._next_tracking_id, mx, my))
        else:
            px, py = norm_to_screen(nx, ny, screen_w, screen_h)
            self._write_batch([f"input touchscreen motionevent DOWN {px} {py}"])

    def move(self, slot: int, nx: float, ny: float, screen_w: int, screen_h: int) -> None:
        if self._touch_dev:
            mx, my = norm_to_screen(nx, ny, MT_MAX_COORD + 1, MT_MAX_COORD + 1)
            self._write_batch(build_mt_move_commands(self._touch_dev, slot, mx, my))
        else:
            px, py = norm_to_screen(nx, ny, screen_w, screen_h)
            self._write_batch([f"input touchscreen motionevent MOVE {px} {py}"])

    def up(self, slot: int, nx: float, ny: float, screen_w: int, screen_h: int) -> None:
        if self._touch_dev:
            self._write_batch(build_mt_up_commands(self._touch_dev, slot))
        else:
            px, py = norm_to_screen(nx, ny, screen_w, screen_h)
            self._write_batch([f"input touchscreen motionevent UP {px} {py}"])

    def close(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
                self._proc.terminate()
            except OSError:
                pass
            self._proc = None


def _is_vk_down(vk: int) -> bool:
    if sys.platform != "win32":
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


class KeymapperEngine:
    """Polls Windows keyboard & mouse input and translates them into Android multi-touch."""

    def __init__(self, on_status: Optional[Callable[[str], None]] = None) -> None:
        self._on_status = on_status
        self._running = False
        self._armed = False
        self._aim_active = False
        self._thread: Optional[threading.Thread] = None
        self._touch: Optional[PersistentMultiTouch] = None
        self._profile = KeymapProfile("Empty", [])
        self._screen_w = 1920
        self._screen_h = 1200

    @property
    def is_armed(self) -> bool:
        return self._armed

    @property
    def is_aim_active(self) -> bool:
        return self._aim_active

    def start(
        self,
        sdk_env: SdkEnvironment,
        serial: str,
        profile: KeymapProfile,
        screen_size: tuple[int, int] = (1920, 1200),
    ) -> None:
        self.stop()
        self._profile = profile
        self._screen_w, self._screen_h = screen_size
        self._touch = PersistentMultiTouch(sdk_env, serial)
        self._running = True
        self._armed = True
        self._aim_active = False
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        if self._on_status:
            self._on_status(f"Keymapper ARMED ({profile.name}) — F1: Pause/Resume, F2 or ~: Mouse Aim")

    def toggle_armed(self) -> bool:
        self._armed = not self._armed
        if not self._armed:
            self._aim_active = False
        if self._on_status:
            self._on_status("Keymapper ARMED" if self._armed else "Keymapper PAUSED")
        return self._armed

    def stop(self) -> None:
        self._running = False
        self._armed = False
        self._aim_active = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self._touch is not None:
            self._touch.close()
            self._touch = None
        if self._on_status:
            self._on_status("Keymapper STOPPED")

    def _run_loop(self) -> None:
        prev_f1 = False
        prev_aim_toggle = False
        # Slot 0 = WASD, Slot 1 = Mouse Aim, Slots 2..9 = Tap/Hold buttons
        held_taps: dict[str, tuple[int, float, float]] = {}
        wasd_active_norm: Optional[tuple[float, float]] = None
        aim_norm: Optional[tuple[float, float]] = None

        while self._running:
            f1_now = _is_vk_down(VK_MAP["F1"])
            if f1_now and not prev_f1:
                self.toggle_armed()
            prev_f1 = f1_now

            aim_toggle_now = _is_vk_down(VK_MAP["F2"]) or _is_vk_down(VK_MAP["TILDE"])
            if aim_toggle_now and not prev_aim_toggle and self._armed:
                self._aim_active = not self._aim_active
                aim_norm = None
                if self._on_status:
                    self._on_status(f"Mouse Aim {'ON' if self._aim_active else 'OFF'}")
            prev_aim_toggle = aim_toggle_now

            emu_hwnds = find_emulator_hwnds(None)
            fg = get_foreground_hwnd()
            emu_focused = bool(emu_hwnds) and fg in emu_hwnds

            if not self._armed or not emu_focused or self._touch is None:
                if wasd_active_norm is not None and self._touch is not None:
                    self._touch.up(0, *wasd_active_norm, self._screen_w, self._screen_h)
                    wasd_active_norm = None
                if aim_norm is not None and self._touch is not None:
                    self._touch.up(1, *aim_norm, self._screen_w, self._screen_h)
                    aim_norm = None
                for bid, (slot, nx, ny) in list(held_taps.items()):
                    if self._touch is not None:
                        self._touch.up(slot, nx, ny, self._screen_w, self._screen_h)
                    held_taps.pop(bid, None)
                time.sleep(0.03)
                continue

            # 1) Slot 0: WASD Joystick
            wasd_binding = next((b for b in self._profile.bindings if b.kind == "wasd"), None)
            if wasd_binding is not None:
                cx, cy = norm_to_screen(wasd_binding.nx, wasd_binding.ny, 10000, 10000)
                rad = max(300, int(round(wasd_binding.radius * 10000)))
                pressed = {k for k in ("W", "A", "S", "D") if _is_vk_down(VK_MAP[k])}
                target = compute_wasd_target(pressed, cx, cy, rad)
                if target is not None:
                    tx_n = target[0] / 10000.0
                    ty_n = target[1] / 10000.0
                    if wasd_active_norm is None:
                        self._touch.down(0, wasd_binding.nx, wasd_binding.ny, self._screen_w, self._screen_h)
                    if (tx_n, ty_n) != wasd_active_norm:
                        self._touch.move(0, tx_n, ty_n, self._screen_w, self._screen_h)
                    wasd_active_norm = (tx_n, ty_n)
                elif wasd_active_norm is not None:
                    self._touch.up(0, *wasd_active_norm, self._screen_w, self._screen_h)
                    wasd_active_norm = None

            # 2) Slots 2..9: Simultaneous Tap/Hold buttons (LMB Fire, RMB Scope, SPACE Jump, etc.)
            tap_bindings = [b for b in self._profile.bindings if b.kind == "tap"]
            for idx, binding in enumerate(tap_bindings[:8]):
                slot = 2 + idx
                # Only bind LMB/RMB when aim mode is active OR always for keyboard keys
                vk = VK_MAP.get(binding.key.upper())
                if vk is None:
                    continue
                if binding.key.upper() in ("LMB", "RMB") and not self._aim_active:
                    if binding.id in held_taps:
                        s_id, nx, ny = held_taps.pop(binding.id)
                        self._touch.up(s_id, nx, ny, self._screen_w, self._screen_h)
                    continue
                down_now = _is_vk_down(vk)
                if down_now and binding.id not in held_taps:
                    self._touch.down(slot, binding.nx, binding.ny, self._screen_w, self._screen_h)
                    held_taps[binding.id] = (slot, binding.nx, binding.ny)
                elif not down_now and binding.id in held_taps:
                    s_id, nx, ny = held_taps.pop(binding.id)
                    self._touch.up(s_id, nx, ny, self._screen_w, self._screen_h)

            # 3) Slot 1: Mouse Aim Look (when F2 or ~ is active)
            aim_binding = next((b for b in self._profile.bindings if b.kind == "aim"), None)
            if self._aim_active and aim_binding is not None and sys.platform == "win32":
                rect = get_window_rect(fg)
                if rect is not None:
                    win_cx = (rect[0] + rect[2]) // 2
                    win_cy = (rect[1] + rect[3]) // 2
                    pt = wintypes.POINT()
                    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
                    dx = pt.x - win_cx
                    dy = pt.y - win_cy

                    if aim_norm is None:
                        aim_norm = (aim_binding.nx, aim_binding.ny)
                        self._touch.down(1, *aim_norm, self._screen_w, self._screen_h)
                        ctypes.windll.user32.SetCursorPos(win_cx, win_cy)
                    elif dx != 0 or dy != 0:
                        step_x = (dx * aim_binding.sensitivity) / max(640, rect[2] - rect[0])
                        step_y = (dy * aim_binding.sensitivity) / max(480, rect[3] - rect[1])
                        nx = max(0.05, min(0.95, aim_norm[0] + step_x))
                        ny = max(0.05, min(0.95, aim_norm[1] + step_y))
                        aim_norm = (nx, ny)
                        self._touch.move(1, nx, ny, self._screen_w, self._screen_h)
                        ctypes.windll.user32.SetCursorPos(win_cx, win_cy)
                        if nx <= 0.08 or nx >= 0.92 or ny <= 0.08 or ny >= 0.92:
                            self._touch.up(1, nx, ny, self._screen_w, self._screen_h)
                            aim_norm = (aim_binding.nx, aim_binding.ny)
                            self._touch.down(1, *aim_norm, self._screen_w, self._screen_h)
            elif aim_norm is not None:
                self._touch.up(1, *aim_norm, self._screen_w, self._screen_h)
                aim_norm = None

            time.sleep(0.012)
