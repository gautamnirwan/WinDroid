"""Windows 11 DWM Acrylic / Mica translucent glass and fullscreen helpers via ctypes."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Optional


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.POINTER(ACCENT_POLICY)),
        ("SizeOfData", ctypes.c_size_t),
    ]


class MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


WCA_ACCENT_POLICY = 19
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38

DWMWCP_ROUND = 2
DWMSBT_TRANSIENTWINDOW = 3  # Acrylic backdrop on Windows 11 22H2+

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000

HWND_TOP = 0
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_NOOWNERZORDER = 0x0200
MONITOR_DEFAULTTONEAREST = 2

SW_MAXIMIZE = 3
SW_RESTORE = 9
SM_CXSCREEN = 0
SM_CYSCREEN = 1

_SAVED_FULLSCREEN_STATE: dict[int, tuple[int, tuple[int, int, int, int]]] = {}


def apply_pill_region(hwnd: int) -> bool:
    """Clip a Win32 window to a rounded pill region using its actual DPI-scaled pixel bounds."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32
        rect = wintypes.RECT()
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            return False
        width = max(100, rect.right - rect.left)
        height = max(32, rect.bottom - rect.top)
        rgn = gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, height, height)
        if not rgn:
            return False
        # Windows owns the HRGN after SetWindowRgn succeeds
        res = user32.SetWindowRgn(wintypes.HWND(hwnd), rgn, True)
        if not res:
            gdi32.DeleteObject(rgn)
            return False
        return True
    except Exception:
        return False


def get_primary_screen_info() -> dict[str, int]:
    """Return primary monitor logical & physical resolution on Windows."""
    if sys.platform != "win32":
        return {"physical_width": 1920, "physical_height": 1200, "logical_width": 1920, "logical_height": 1200}
    try:
        user32 = ctypes.windll.user32
        logical_w = int(user32.GetSystemMetrics(SM_CXSCREEN)) or 1920
        logical_h = int(user32.GetSystemMetrics(SM_CYSCREEN)) or 1200

        # Query physical pixel resolution via DEVMODEW without changing process DPI awareness
        class DEVMODEW(ctypes.Structure):
            _fields_ = [
                ("dmDeviceName", wintypes.WCHAR * 32),
                ("dmSpecVersion", wintypes.WORD),
                ("dmDriverVersion", wintypes.WORD),
                ("dmSize", wintypes.WORD),
                ("dmDriverExtra", wintypes.WORD),
                ("dmFields", wintypes.DWORD),
                ("dmPositionX", ctypes.c_long),
                ("dmPositionY", ctypes.c_long),
                ("dmDisplayOrientation", wintypes.DWORD),
                ("dmDisplayFixedOutput", wintypes.DWORD),
                ("dmColor", ctypes.c_short),
                ("dmDuplex", ctypes.c_short),
                ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short),
                ("dmCollate", ctypes.c_short),
                ("dmFormName", wintypes.WCHAR * 32),
                ("dmLogPixels", wintypes.WORD),
                ("dmBitsPerPel", wintypes.DWORD),
                ("dmPelsWidth", wintypes.DWORD),
                ("dmPelsHeight", wintypes.DWORD),
                ("dmDisplayFlags", wintypes.DWORD),
                ("dmDisplayFrequency", wintypes.DWORD),
            ]

        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        if user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
            phys_w = int(dm.dmPelsWidth) or logical_w
            phys_h = int(dm.dmPelsHeight) or logical_h
        else:
            phys_w, phys_h = logical_w, logical_h

        return {
            "physical_width": phys_w,
            "physical_height": phys_h,
            "logical_width": logical_w,
            "logical_height": logical_h,
        }
    except Exception:
        return {"physical_width": 1920, "physical_height": 1200, "logical_width": 1920, "logical_height": 1200}


def enable_translucent_glass(hwnd: int, tint_abgr: int = 0x9E140E0A) -> bool:
    """Apply Windows 11 rounded corners + translucent Acrylic blur behind the window."""
    if sys.platform != "win32" or not hwnd:
        return False

    applied = False
    try:
        dwmapi = ctypes.windll.dwmapi
        user32 = ctypes.windll.user32

        dark_val = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )

        corner_val = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(corner_val),
            ctypes.sizeof(corner_val),
        )

        margins = MARGINS(-1, -1, -1, -1)
        dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(margins))

        backdrop_val = ctypes.c_int(DWMSBT_TRANSIENTWINDOW)
        res = dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            DWMWA_SYSTEMBACKDROP_TYPE,
            ctypes.byref(backdrop_val),
            ctypes.sizeof(backdrop_val),
        )
        if res == 0:
            applied = True

        set_wca = getattr(user32, "SetWindowCompositionAttribute", None)
        if set_wca is not None:
            policy = ACCENT_POLICY(
                AccentState=ACCENT_ENABLE_ACRYLICBLURBEHIND,
                AccentFlags=2,
                GradientColor=tint_abgr,
                AnimationId=0,
            )
            data = WINDOWCOMPOSITIONATTRIBDATA(
                Attribute=WCA_ACCENT_POLICY,
                Data=ctypes.pointer(policy),
                SizeOfData=ctypes.sizeof(policy),
            )
            if set_wca(wintypes.HWND(hwnd), ctypes.byref(data)):
                applied = True
    except Exception:
        return applied

    return applied


def toggle_win32_maximize(hwnd: int) -> bool:
    """Toggle native maximize/restore for a Win32 window handle (works with frameless windows)."""
    if sys.platform != "win32" or not hwnd:
        return False
    user32 = ctypes.windll.user32
    is_max = bool(user32.IsZoomed(wintypes.HWND(hwnd)))
    user32.ShowWindow(wintypes.HWND(hwnd), SW_RESTORE if is_max else SW_MAXIMIZE)
    return not is_max


def disable_emulator_always_on_top_setting() -> None:
    """Ensure Android Emulator doesn't pin itself always-on-top or hijack Alt+Tab/Win shortcuts."""
    if sys.platform != "win32":
        return
    try:
        import winreg

        key_path = r"Software\Android Open Source Project\Emulator\set"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, "alwaysOnTop", 0, winreg.REG_SZ, "false")
            winreg.SetValueEx(key, "forwardShortcutsToDevice", 0, winreg.REG_SZ, "false")
    except OSError:
        pass


def clear_topmost(hwnd: int) -> None:
    """Remove WS_EX_TOPMOST from a window so other laptop apps can appear in front of it."""
    if sys.platform != "win32" or not hwnd:
        return
    ctypes.windll.user32.SetWindowPos(
        wintypes.HWND(hwnd),
        HWND_NOTOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
    )


def toggle_hwnd_fullscreen(
    hwnd: int,
    force_fullscreen: Optional[bool] = None,
    cover_taskbar: bool = False,
) -> bool:
    """Toggle borderless fullscreen on any Win32 window handle.

    When `cover_taskbar` is False (default), fits to `rcWork` (and leaves 2px at the bottom
    if Windows Taskbar auto-hide is enabled) so other laptop apps and taskbar stay reachable.
    """
    if sys.platform != "win32" or not hwnd:
        return False

    user32 = ctypes.windll.user32
    currently_fs = hwnd in _SAVED_FULLSCREEN_STATE
    target_fs = (not currently_fs) if force_fullscreen is None else force_fullscreen

    if target_fs and not currently_fs:
        style = user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_STYLE)
        rect = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
        _SAVED_FULLSCREEN_STATE[hwnd] = (style, (rect.left, rect.top, rect.right, rect.bottom))

        monitor = user32.MonitorFromWindow(wintypes.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(monitor, ctypes.byref(mi))

        new_style = (style & ~(WS_CAPTION | WS_THICKFRAME)) | WS_POPUP | WS_VISIBLE
        user32.SetWindowLongW(wintypes.HWND(hwnd), GWL_STYLE, new_style)
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_NOTOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED | SWP_SHOWWINDOW | SWP_NOOWNERZORDER,
        )
        area = mi.rcMonitor if cover_taskbar else mi.rcWork
        width = area.right - area.left
        height = area.bottom - area.top
        # If auto-hide taskbar is active (rcWork == rcMonitor), leave 2px at bottom so taskbar still pops up
        if not cover_taskbar and mi.rcWork.bottom == mi.rcMonitor.bottom:
            height = max(300, height - 2)
        user32.MoveWindow(wintypes.HWND(hwnd), area.left, area.top, width, height, True)
        return True

    if target_fs and currently_fs:
        # Re-apply bounds in case Qt resisted or restored size
        monitor = user32.MonitorFromWindow(wintypes.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(monitor, ctypes.byref(mi))
        area = mi.rcMonitor if cover_taskbar else mi.rcWork
        width = area.right - area.left
        height = area.bottom - area.top
        if not cover_taskbar and mi.rcWork.bottom == mi.rcMonitor.bottom:
            height = max(300, height - 2)
        user32.MoveWindow(wintypes.HWND(hwnd), area.left, area.top, width, height, True)
        return True

    if not target_fs and currently_fs:
        orig_style, (left, top, right, bottom) = _SAVED_FULLSCREEN_STATE.pop(hwnd)
        user32.SetWindowLongW(wintypes.HWND(hwnd), GWL_STYLE, orig_style)
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_NOTOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED | SWP_SHOWWINDOW | SWP_NOOWNERZORDER,
        )
        user32.MoveWindow(
            wintypes.HWND(hwnd),
            left,
            top,
            max(400, right - left),
            max(300, bottom - top),
            True,
        )
        return False

    return currently_fs


def minimize_hwnd(hwnd: int) -> None:
    """Minimize a Win32 window to the Windows taskbar."""
    if sys.platform == "win32" and hwnd:
        SW_MINIMIZE = 6
        ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), SW_MINIMIZE)


def get_foreground_hwnd() -> int:
    """Return the currently focused top-level Win32 window handle."""
    if sys.platform != "win32":
        return 0
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def get_window_rect(hwnd: int) -> Optional[tuple[int, int, int, int]]:
    """Return (left, top, right, bottom) for a Win32 window handle."""
    if sys.platform != "win32" or not hwnd:
        return None
    rect = wintypes.RECT()
    if ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
        return (rect.left, rect.top, rect.right, rect.bottom)
    return None


def move_hwnd(hwnd: int, left: int, top: int, width: int, height: int) -> None:
    """Position and size a Win32 window handle."""
    if sys.platform == "win32" and hwnd:
        ctypes.windll.user32.MoveWindow(wintypes.HWND(hwnd), left, top, max(200, width), max(150, height), True)


def focus_hwnd(hwnd: int) -> None:
    """Bring a Win32 window handle to the foreground."""
    if sys.platform == "win32" and hwnd:
        ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(hwnd))


def find_emulator_hwnds(avd_name: Optional[str] = None) -> list[int]:
    """Find visible top-level Android Emulator window handles on Windows."""
    if sys.platform != "win32":
        return []

    user32 = ctypes.windll.user32
    found: list[int] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(wintypes.HWND(hwnd)):
            return True
        length = user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(wintypes.HWND(hwnd), buf, length + 1)
        title = buf.value
        if "Android Emulator" in title:
            if avd_name is None or avd_name in title:
                found.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(_callback), 0)
    return found
