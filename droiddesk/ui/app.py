"""Main Tkinter desktop UI for DroidDesk — Windows Android Emulator Manager."""

from __future__ import annotations

import os
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Callable, Optional

from .. import __version__
from ..adb_client import AdbClient
from ..avd_manager import DEVICE_PROFILES, AvdManager
from ..models import AvdDevice, ConnectedDevice, InstalledApp, LaunchOptions, SdkEnvironment
from ..sdk_discovery import default_sdk_install_dir, discover_environment
from ..sdk_installer import (
    download_and_install_cmdline_tools,
    install_openjdk_17,
    install_sdk_packages,
)
from .theme import PALETTE, apply_dark_theme


class CreateAvdDialog(tk.Toplevel):
    """Modal dialog for creating a new Android Virtual Device."""

    def __init__(self, parent: tk.Misc, system_images: list[str]) -> None:
        super().__init__(parent)
        self.title("Create Virtual Device")
        self.configure(bg=PALETTE["bg"])
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.result: Optional[dict[str, Any]] = None

        frame = ttk.Frame(self, padding=18)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Device Name:", style="TLabel").grid(row=0, column=0, sticky="w", pady=6)
        self.name_var = tk.StringVar(value="Android_17_Tablet")
        ttk.Entry(frame, textvariable=self.name_var, width=36).grid(row=0, column=1, sticky="ew", pady=6, padx=(10, 0))

        ttk.Label(frame, text="Hardware Profile:", style="TLabel").grid(row=1, column=0, sticky="w", pady=6)
        default_profile = next(iter(DEVICE_PROFILES.keys()), "Pixel Tablet")
        self.profile_var = tk.StringVar(value=default_profile)
        ttk.Combobox(
            frame,
            textvariable=self.profile_var,
            values=list(DEVICE_PROFILES.keys()),
            state="readonly",
            width=34,
        ).grid(row=1, column=1, sticky="ew", pady=6, padx=(10, 0))

        ttk.Label(frame, text="System Image:", style="TLabel").grid(row=2, column=0, sticky="w", pady=6)
        self.image_var = tk.StringVar(value=system_images[0] if system_images else "")
        ttk.Combobox(
            frame,
            textvariable=self.image_var,
            values=system_images,
            state="readonly" if system_images else "normal",
            width=34,
        ).grid(row=2, column=1, sticky="ew", pady=6, padx=(10, 0))

        ttk.Label(frame, text="RAM (MB):", style="TLabel").grid(row=3, column=0, sticky="w", pady=6)
        self.ram_var = tk.StringVar(value="4096")
        ttk.Combobox(
            frame,
            textvariable=self.ram_var,
            values=["2048", "3072", "4096", "6144", "8192"],
            width=34,
        ).grid(row=3, column=1, sticky="ew", pady=6, padx=(10, 0))

        ttk.Label(frame, text="Internal Storage:", style="TLabel").grid(row=4, column=0, sticky="w", pady=6)
        self.disk_var = tk.StringVar(value="8G")
        ttk.Combobox(
            frame,
            textvariable=self.disk_var,
            values=["6G", "8G", "12G", "16G", "32G"],
            width=34,
        ).grid(row=4, column=1, sticky="ew", pady=6, padx=(10, 0))

        btns = ttk.Frame(frame)
        btns.grid(row=5, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Create Device", style="Accent.TButton", command=self._on_submit).pack(side="right")

        self.bind("<Return>", lambda _e: self._on_submit())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _on_submit(self) -> None:
        name = self.name_var.get().strip()
        image = self.image_var.get().strip()
        if not name:
            messagebox.showwarning("Missing Name", "Please enter a name for the virtual device.", parent=self)
            return
        if not image:
            messagebox.showwarning(
                "Missing System Image",
                "No Android system image selected. Install one in the SDK & Setup tab first.",
                parent=self,
            )
            return
        try:
            ram_mb = max(1024, int(self.ram_var.get().strip()))
        except ValueError:
            messagebox.showwarning("Invalid RAM", "RAM must be a number in MB (e.g. 4096).", parent=self)
            return

        self.result = {
            "name": name,
            "device_id": DEVICE_PROFILES.get(self.profile_var.get(), "pixel_7"),
            "system_image": image,
            "ram_mb": ram_mb,
            "disk_size": self.disk_var.get().strip() or "8G",
        }
        self.destroy()


class DroidDeskApp(tk.Tk):
    """Main window for managing Windows Android Emulators, APKs, and SDK setup."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"DroidDesk v{__version__} — Android Emulator for Windows")
        self.geometry("1040x740")
        self.minsize(900, 640)
        apply_dark_theme(self)

        self.sdk_env = SdkEnvironment()
        self.custom_sdk_var = tk.StringVar(value=str(default_sdk_install_dir()))
        self.status_badge_var = tk.StringVar(value="Checking environment...")
        self.active_serial_var = tk.StringVar(value="No running emulator")

        self.avds: list[AvdDevice] = []
        self.running_devices: list[ConnectedDevice] = []
        self.installed_apps: list[InstalledApp] = []
        self._busy = False
        self._initial_scan_done = False

        self._build_ui()
        self.after(100, self.refresh_all)

    # ------------------------------------------------------------------ UI setup

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=14)
        outer.pack(fill="both", expand=True)

        # Header
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 10))

        title_box = ttk.Frame(header)
        title_box.pack(side="left")
        ttk.Label(title_box, text="DroidDesk Android Emulator", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            title_box,
            text="Run real Android APKs on Windows via Android SDK Emulator & ADB",
            style="Muted.TLabel",
        ).pack(anchor="w")

        right_hdr = ttk.Frame(header)
        right_hdr.pack(side="right")

        ttk.Label(right_hdr, text="Active Device:", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.device_combo = ttk.Combobox(
            right_hdr,
            textvariable=self.active_serial_var,
            state="readonly",
            width=26,
        )
        self.device_combo.pack(side="left", padx=(0, 8))
        self.device_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_installed_apps())

        ttk.Button(right_hdr, text="Refresh", command=self.refresh_all).pack(side="left", padx=(0, 8))
        self.status_label = tk.Label(
            right_hdr,
            textvariable=self.status_badge_var,
            bg=PALETTE["surface_alt"],
            fg=PALETTE["warning"],
            font=("Segoe UI Semibold", 9),
            padx=10,
            pady=5,
        )
        self.status_label.pack(side="left")

        # Main Notebook
        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(fill="both", expand=True)

        self.tab_devices = ttk.Frame(self.notebook, padding=10)
        self.tab_apps = ttk.Frame(self.notebook, padding=10)
        self.tab_controls = ttk.Frame(self.notebook, padding=10)
        self.tab_setup = ttk.Frame(self.notebook, padding=10)

        self.notebook.add(self.tab_devices, text="  Devices & Emulator  ")
        self.notebook.add(self.tab_apps, text="  Apps & APKs  ")
        self.notebook.add(self.tab_controls, text="  Controls & Tools  ")
        self.notebook.add(self.tab_setup, text="  SDK & Setup  ")

        self._build_devices_tab()
        self._build_apps_tab()
        self._build_controls_tab()
        self._build_setup_tab()

        # Activity Log at bottom
        log_card = ttk.Frame(outer, style="Card.TFrame", padding=10)
        log_card.pack(fill="x", pady=(10, 0))

        log_hdr = ttk.Frame(log_card, style="Card.TFrame")
        log_hdr.pack(fill="x", pady=(0, 4))
        ttk.Label(log_hdr, text="Activity Log", style="Section.TLabel").pack(side="left")
        ttk.Button(log_hdr, text="Clear Log", command=self._clear_log).pack(side="right")

        self.log_text = scrolledtext.ScrolledText(
            log_card,
            height=7,
            bg="#0b0f14",
            fg="#c9d1d9",
            insertbackground=PALETTE["text"],
            font=("Consolas", 9),
            relief="flat",
            state="disabled",
        )
        self.log_text.pack(fill="x")

    def _build_devices_tab(self) -> None:
        top_bar = ttk.Frame(self.tab_devices)
        top_bar.pack(fill="x", pady=(0, 8))

        ttk.Button(top_bar, text="Launch Emulator", style="Accent.TButton", command=self.launch_selected_avd).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(top_bar, text="Stop Running Device", style="Danger.TButton", command=self.stop_active_device).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(top_bar, text="+ New Virtual Device", command=self.open_create_avd_dialog).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(top_bar, text="Delete Selected AVD", command=self.delete_selected_avd).pack(side="left")

        # AVD Treeview
        cols = ("name", "target", "abi", "ram", "disk", "status")
        self.avd_tree = ttk.Treeview(self.tab_devices, columns=cols, show="headings", height=9)
        headings = {
            "name": ("Device Name", 220),
            "target": ("Android Version", 220),
            "abi": ("ABI", 90),
            "ram": ("RAM", 90),
            "disk": ("Storage", 90),
            "status": ("Status", 180),
        }
        for col, (label, width) in headings.items():
            self.avd_tree.heading(col, text=label)
            self.avd_tree.column(col, width=width, anchor="w")
        self.avd_tree.pack(fill="both", expand=True, pady=(0, 10))
        self.avd_tree.bind("<Double-1>", lambda _e: self.launch_selected_avd())

        # Launch Options Card
        opts_card = ttk.Frame(self.tab_devices, style="Card.TFrame", padding=12)
        opts_card.pack(fill="x")
        ttk.Label(opts_card, text="Launch Options", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        row = ttk.Frame(opts_card, style="Card.TFrame")
        row.pack(fill="x")

        ttk.Label(row, text="GPU Acceleration:", style="Card.TLabel").pack(side="left")
        self.gpu_var = tk.StringVar(value="auto")
        ttk.Combobox(
            row,
            textvariable=self.gpu_var,
            values=["auto", "host", "swiftshader_indirect", "off"],
            state="readonly",
            width=20,
        ).pack(side="left", padx=(6, 16))

        self.cold_boot_var = tk.BooleanVar(value=False)
        self.wipe_data_var = tk.BooleanVar(value=False)
        self.no_audio_var = tk.BooleanVar(value=False)

        ttk.Checkbutton(row, text="Cold Boot", variable=self.cold_boot_var, style="Card.TCheckbutton").pack(
            side="left", padx=(0, 14)
        )
        ttk.Checkbutton(row, text="Wipe User Data", variable=self.wipe_data_var, style="Card.TCheckbutton").pack(
            side="left", padx=(0, 14)
        )
        ttk.Checkbutton(row, text="Mute Audio", variable=self.no_audio_var, style="Card.TCheckbutton").pack(
            side="left"
        )

    def _build_apps_tab(self) -> None:
        # APK Installer Card
        install_card = ttk.Frame(self.tab_apps, style="Card.TFrame", padding=12)
        install_card.pack(fill="x", pady=(0, 10))

        ttk.Label(install_card, text="Install Android App (.apk)", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        apk_row = ttk.Frame(install_card, style="Card.TFrame")
        apk_row.pack(fill="x")

        self.apk_path_var = tk.StringVar()
        ttk.Entry(apk_row, textvariable=self.apk_path_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(apk_row, text="Browse APK...", command=self._browse_apk).pack(side="left", padx=(0, 8))
        ttk.Button(apk_row, text="Install APK", style="Accent.TButton", command=self.install_selected_apk).pack(
            side="left"
        )

        self.grant_perms_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            install_card,
            text="Automatically grant runtime permissions (-g)",
            variable=self.grant_perms_var,
            style="Card.TCheckbutton",
        ).pack(anchor="w", pady=(6, 0))

        # Installed Apps Bar
        list_bar = ttk.Frame(self.tab_apps)
        list_bar.pack(fill="x", pady=(0, 6))

        ttk.Label(list_bar, text="Filter:", style="TLabel").pack(side="left", padx=(0, 6))
        self.app_filter_var = tk.StringVar()
        self.app_filter_var.trace_add("write", lambda *_args: self._render_apps_tree())
        ttk.Entry(list_bar, textvariable=self.app_filter_var, width=28).pack(side="left", padx=(0, 12))

        self.show_system_apps_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            list_bar,
            text="Show System Apps",
            variable=self.show_system_apps_var,
            command=self.refresh_installed_apps,
        ).pack(side="left", padx=(0, 12))

        ttk.Button(list_bar, text="Refresh Apps", command=self.refresh_installed_apps).pack(side="left")

        ttk.Button(list_bar, text="Uninstall", style="Danger.TButton", command=self.uninstall_selected_app).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(list_bar, text="Clear Data", command=self.clear_selected_app_data).pack(side="right", padx=(6, 0))
        ttk.Button(list_bar, text="Force Stop", command=self.force_stop_selected_app).pack(side="right", padx=(6, 0))
        ttk.Button(list_bar, text="Launch App", style="Accent.TButton", command=self.launch_selected_app).pack(
            side="right"
        )

        self.apps_tree = ttk.Treeview(self.tab_apps, columns=("package", "type"), show="headings")
        self.apps_tree.heading("package", text="Package Name")
        self.apps_tree.heading("type", text="Category")
        self.apps_tree.column("package", width=680, anchor="w")
        self.apps_tree.column("type", width=160, anchor="w")
        self.apps_tree.pack(fill="both", expand=True)
        self.apps_tree.bind("<Double-1>", lambda _e: self.launch_selected_app())

    def _build_controls_tab(self) -> None:
        nav_card = ttk.Frame(self.tab_controls, style="Card.TFrame", padding=14)
        nav_card.pack(fill="x", pady=(0, 10))
        ttk.Label(nav_card, text="Hardware & Navigation Keys", style="Section.TLabel").pack(anchor="w", pady=(0, 10))

        btn_row = ttk.Frame(nav_card, style="Card.TFrame")
        btn_row.pack(fill="x")
        buttons = [
            ("Back", lambda: self._send_key("back")),
            ("Home", lambda: self._send_key("home")),
            ("Recents", lambda: self._send_key("recents")),
            ("Power", lambda: self._send_key("power")),
            ("Vol +", lambda: self._send_key("volume_up")),
            ("Vol -", lambda: self._send_key("volume_down")),
            ("Portrait", lambda: self._set_rotation(False)),
            ("Landscape", lambda: self._set_rotation(True)),
        ]
        for label, cb in buttons:
            ttk.Button(btn_row, text=label, command=cb).pack(side="left", padx=(0, 8))

        # Text & URL input card
        input_card = ttk.Frame(self.tab_controls, style="Card.TFrame", padding=14)
        input_card.pack(fill="x", pady=(0, 10))
        ttk.Label(input_card, text="Send Text or Open URL on Device", style="Section.TLabel").pack(
            anchor="w", pady=(0, 10)
        )

        text_row = ttk.Frame(input_card, style="Card.TFrame")
        text_row.pack(fill="x", pady=(0, 8))
        ttk.Label(text_row, text="Type Text:", style="Card.TLabel", width=12).pack(side="left")
        self.send_text_var = tk.StringVar()
        ttk.Entry(text_row, textvariable=self.send_text_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(text_row, text="Send Input", command=self._send_text).pack(side="left")

        url_row = ttk.Frame(input_card, style="Card.TFrame")
        url_row.pack(fill="x")
        ttk.Label(url_row, text="Open URL:", style="Card.TLabel", width=12).pack(side="left")
        self.open_url_var = tk.StringVar(value="https://")
        ttk.Entry(url_row, textvariable=self.open_url_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(url_row, text="Open in Browser", command=self._open_url).pack(side="left")

        # File & Screenshot card
        tools_card = ttk.Frame(self.tab_controls, style="Card.TFrame", padding=14)
        tools_card.pack(fill="x")
        ttk.Label(tools_card, text="Files & Screen Capture", style="Section.TLabel").pack(anchor="w", pady=(0, 10))

        tools_row = ttk.Frame(tools_card, style="Card.TFrame")
        tools_row.pack(fill="x")
        ttk.Button(tools_row, text="Capture Screenshot (.png)", style="Accent.TButton", command=self._take_screenshot).pack(
            side="left", padx=(0, 10)
        )
        ttk.Button(tools_row, text="Push File to /sdcard/Download...", command=self._push_file).pack(side="left")

    def _build_setup_tab(self) -> None:
        # SDK Location Bar
        path_card = ttk.Frame(self.tab_setup, style="Card.TFrame", padding=12)
        path_card.pack(fill="x", pady=(0, 10))

        ttk.Label(path_card, text="Android SDK Directory", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        path_row = ttk.Frame(path_card, style="Card.TFrame")
        path_row.pack(fill="x")
        ttk.Entry(path_row, textvariable=self.custom_sdk_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(path_row, text="Browse...", command=self._browse_sdk_dir).pack(side="left", padx=(0, 8))
        ttk.Button(path_row, text="Re-Scan", command=self.refresh_all).pack(side="left")

        # Status Grid
        status_card = ttk.Frame(self.tab_setup, style="Card.TFrame", padding=12)
        status_card.pack(fill="x", pady=(0, 10))
        ttk.Label(status_card, text="Environment Checklist", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        self.setup_status_vars: dict[str, tk.StringVar] = {
            "java": tk.StringVar(value="Checking..."),
            "cmdline": tk.StringVar(value="Checking..."),
            "emulator": tk.StringVar(value="Checking..."),
            "adb": tk.StringVar(value="Checking..."),
            "images": tk.StringVar(value="Checking..."),
            "virt": tk.StringVar(value="Checking..."),
        }
        labels = [
            ("java", "Java JDK (17+):"),
            ("cmdline", "SDK Command-Line Tools:"),
            ("emulator", "Android Emulator:"),
            ("adb", "ADB Platform-Tools:"),
            ("images", "System Images:"),
            ("virt", "Hardware Virtualization:"),
        ]
        grid = ttk.Frame(status_card, style="Card.TFrame")
        grid.pack(fill="x")
        for idx, (key, title) in enumerate(labels):
            ttk.Label(grid, text=title, style="Card.TLabel", width=24).grid(row=idx, column=0, sticky="w", pady=3)
            ttk.Label(grid, textvariable=self.setup_status_vars[key], style="CardMuted.TLabel").grid(
                row=idx, column=1, sticky="w", pady=3
            )

        # One-Click Installer Card
        install_card = ttk.Frame(self.tab_setup, style="Card.TFrame", padding=12)
        install_card.pack(fill="x")
        ttk.Label(install_card, text="One-Click SDK & System Image Installer", style="Section.TLabel").pack(
            anchor="w", pady=(0, 8)
        )

        opts = ttk.Frame(install_card, style="Card.TFrame")
        opts.pack(fill="x", pady=(0, 10))

        ttk.Label(opts, text="Android Version:", style="Card.TLabel").pack(side="left")
        self.install_api_var = tk.StringVar(value="android-34 (Android 14)")
        ttk.Combobox(
            opts,
            textvariable=self.install_api_var,
            values=["android-35 (Android 15)", "android-34 (Android 14)", "android-33 (Android 13)"],
            state="readonly",
            width=24,
        ).pack(side="left", padx=(6, 16))

        ttk.Label(opts, text="Image Variant:", style="Card.TLabel").pack(side="left")
        self.install_variant_var = tk.StringVar(value="google_apis_playstore")
        ttk.Combobox(
            opts,
            textvariable=self.install_variant_var,
            values=["google_apis_playstore", "google_apis"],
            state="readonly",
            width=22,
        ).pack(side="left", padx=(6, 0))

        actions = ttk.Frame(install_card, style="Card.TFrame")
        actions.pack(fill="x")
        ttk.Button(actions, text="1. Install OpenJDK 17 (winget)", command=self._install_java).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(actions, text="2. Download SDK Command-Line Tools", command=self._install_cmdline_tools).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(
            actions,
            text="3. Install Emulator + System Image",
            style="Accent.TButton",
            command=self._install_emulator_and_image,
        ).pack(side="left")

    # ------------------------------------------------------------------ Helpers

    def log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{timestamp}] {message}\n"

        def _append() -> None:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", line)
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        self.after(0, _append)

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _run_async(
        self,
        label: str,
        work_fn: Callable[[], Any],
        on_success: Optional[Callable[[Any], None]] = None,
        allow_concurrent: bool = False,
    ) -> None:
        if self._busy and not allow_concurrent:
            messagebox.showinfo("Busy", "Another operation is currently running. Check the Activity Log.", parent=self)
            return

        if not allow_concurrent:
            self._busy = True

        def _worker() -> None:
            try:
                result = work_fn()
                if on_success is not None:
                    self.after(0, lambda: on_success(result))
            except Exception as exc:
                self.log(f"ERROR ({label}): {exc}")
                self.after(0, lambda err=str(exc): messagebox.showerror(label, err, parent=self))
            finally:
                if not allow_concurrent:
                    self.after(0, self._clear_busy)

        threading.Thread(target=_worker, daemon=True).start()

    def _clear_busy(self) -> None:
        self._busy = False

    def _selected_serial(self) -> Optional[str]:
        val = self.active_serial_var.get()
        if not val or val.startswith("No running"):
            return None
        return val.split(" ", 1)[0].strip()

    def _require_serial(self) -> Optional[str]:
        serial = self._selected_serial()
        if not serial:
            messagebox.showwarning(
                "No Running Device",
                "Launch an Android emulator (or connect a device) first.",
                parent=self,
            )
            return None
        return serial

    # ------------------------------------------------------------------ Refresh / Discovery

    def refresh_all(self) -> None:
        custom_path_str = self.custom_sdk_var.get().strip()
        custom_path = Path(custom_path_str) if custom_path_str else None

        def _scan() -> tuple[SdkEnvironment, list[AvdDevice], list[ConnectedDevice]]:
            env = discover_environment(custom_sdk_root=custom_path, check_virt=True)
            avds = AvdManager(env).list_avds()
            devices: list[ConnectedDevice] = []
            if env.has_adb:
                try:
                    devices = AdbClient(env).list_devices()
                except Exception as exc:
                    self.log(f"ADB device check warning: {exc}")
            return env, avds, devices

        def _apply(payload: tuple[SdkEnvironment, list[AvdDevice], list[ConnectedDevice]]) -> None:
            env, avds, devices = payload
            self.sdk_env = env
            self.avds = avds
            self.running_devices = devices

            if env.sdk_root:
                self.custom_sdk_var.set(str(env.sdk_root))

            self._update_status_displays()
            self._render_avds_tree()
            self._update_device_selector()
            if not self._initial_scan_done:
                self._initial_scan_done = True
                if not env.is_ready_to_run and not avds:
                    self.notebook.select(self.tab_setup)
            if self._selected_serial():
                self.refresh_installed_apps()

        self._run_async("Environment Scan", _scan, _apply, allow_concurrent=True)

    def _update_status_displays(self) -> None:
        env = self.sdk_env
        if env.is_ready_to_run:
            self.status_badge_var.set("Ready")
            self.status_label.configure(fg=PALETTE["accent"])
        else:
            self.status_badge_var.set("Setup Needed")
            self.status_label.configure(fg=PALETTE["warning"])

        self.setup_status_vars["java"].set(
            f"Installed ({env.java_version or 'detected'}) at {env.java_path}" if env.has_java else "Missing — click step 1"
        )
        self.setup_status_vars["cmdline"].set(
            f"Installed at {env.sdkmanager_path.parent}" if env.has_sdk_tools and env.sdkmanager_path else "Missing — click step 2"
        )
        self.setup_status_vars["emulator"].set(
            f"Installed at {env.emulator_path}" if env.has_emulator else "Missing — click step 3"
        )
        self.setup_status_vars["adb"].set(
            f"Installed at {env.adb_path}" if env.has_adb else "Missing — click step 3"
        )
        self.setup_status_vars["images"].set(
            f"{len(env.installed_system_images)} installed ({', '.join(env.installed_system_images[:2])})"
            if env.installed_system_images
            else "None installed — click step 3"
        )
        self.setup_status_vars["virt"].set(env.virtualization_hint)

    def _render_avds_tree(self) -> None:
        for item in self.avd_tree.get_children():
            self.avd_tree.delete(item)

        running_by_avd = {d.avd_name: d for d in self.running_devices if d.avd_name}
        for avd in self.avds:
            running = running_by_avd.get(avd.name)
            if running:
                status = f"Running ({running.serial})" if running.boot_completed else f"Booting ({running.serial})"
            else:
                status = "Stopped"
            self.avd_tree.insert(
                "",
                "end",
                iid=avd.name,
                values=(avd.name, avd.display_target, avd.abi, f"{avd.ram_mb} MB", avd.disk_size, status),
            )

    def _update_device_selector(self) -> None:
        options = []
        for dev in self.running_devices:
            label = f"{dev.serial} ({dev.avd_name or dev.model or dev.state})"
            options.append(label)

        if not options:
            self.device_combo.configure(values=["No running emulator"])
            self.active_serial_var.set("No running emulator")
            self.installed_apps = []
            self._render_apps_tree()
        else:
            current = self._selected_serial()
            self.device_combo.configure(values=options)
            matched = next((opt for opt in options if current and opt.startswith(current)), options[0])
            self.active_serial_var.set(matched)

    # ------------------------------------------------------------------ Device Actions

    def _selected_avd_name(self) -> Optional[str]:
        sel = self.avd_tree.selection()
        if not sel:
            messagebox.showinfo("Select Device", "Please select a virtual device from the list.", parent=self)
            return None
        return sel[0]

    def open_create_avd_dialog(self) -> None:
        if not self.sdk_env.installed_system_images:
            messagebox.showwarning(
                "System Image Required",
                "No Android system image is installed yet. Go to 'SDK & Setup' and run steps 1–3 first.",
                parent=self,
            )
            self.notebook.select(self.tab_setup)
            return

        dlg = CreateAvdDialog(self, self.sdk_env.installed_system_images)
        self.wait_window(dlg)
        if not dlg.result:
            return

        params = dlg.result
        self.log(f"Creating virtual device '{params['name']}'...")

        def _create() -> AvdDevice:
            return AvdManager(self.sdk_env).create_avd(**params)

        def _done(avd: AvdDevice) -> None:
            self.log(f"Created AVD '{avd.name}' ({avd.display_target}).")
            self.refresh_all()

        self._run_async("Create Virtual Device", _create, _done)

    def delete_selected_avd(self) -> None:
        name = self._selected_avd_name()
        if not name:
            return
        if not messagebox.askyesno("Delete AVD", f"Delete virtual device '{name}' and its stored data?", parent=self):
            return

        def _delete() -> None:
            AvdManager(self.sdk_env).delete_avd(name)

        def _done(_res: None) -> None:
            self.log(f"Deleted AVD '{name}'.")
            self.refresh_all()

        self._run_async("Delete Virtual Device", _delete, _done)

    def launch_selected_avd(self) -> None:
        name = self._selected_avd_name()
        if not name:
            return

        opts = LaunchOptions(
            gpu_mode=self.gpu_var.get(),
            cold_boot=self.cold_boot_var.get(),
            wipe_data=self.wipe_data_var.get(),
            no_audio=self.no_audio_var.get(),
        )
        self.log(f"Launching emulator '{name}' (GPU: {opts.gpu_mode})...")

        try:
            proc = AvdManager(self.sdk_env).launch_avd(name, opts)
        except Exception as exc:
            self.log(f"ERROR launching emulator: {exc}")
            messagebox.showerror("Launch Failed", str(exc), parent=self)
            return

        def _watch_emulator() -> None:
            if proc.stdout is not None:
                for line in proc.stdout:
                    cleaned = line.rstrip("\r\n")
                    if cleaned:
                        self.log(f"[emu:{name}] {cleaned}")
                proc.stdout.close()
            rc = proc.wait()
            self.log(f"Emulator '{name}' exited with code {rc}.")
            self.after(500, self.refresh_all)

        threading.Thread(target=_watch_emulator, daemon=True).start()
        # Poll ADB status after emulator starts booting
        self.after(4000, self.refresh_all)
        self.after(10000, self.refresh_all)

    def stop_active_device(self) -> None:
        serial = self._require_serial()
        if not serial:
            return
        self.log(f"Stopping {serial}...")

        def _stop() -> None:
            AdbClient(self.sdk_env).kill_emulator(serial)

        self._run_async("Stop Emulator", _stop, lambda _r: self.after(1500, self.refresh_all))

    # ------------------------------------------------------------------ Apps & APKs

    def _browse_apk(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select Android APK File(s)",
            filetypes=[("Android APK", "*.apk"), ("All Files", "*.*")],
            parent=self,
        )
        if paths:
            self.apk_path_var.set(";".join(paths))

    def install_selected_apk(self) -> None:
        serial = self._require_serial()
        if not serial:
            return
        raw = self.apk_path_var.get().strip()
        if not raw:
            messagebox.showwarning("No APK Selected", "Browse for an .apk file first.", parent=self)
            return

        apk_paths = [Path(p.strip()) for p in raw.split(";") if p.strip()]
        grant = self.grant_perms_var.get()
        self.log(f"Installing {len(apk_paths)} APK file(s) onto {serial}...")

        def _install() -> str:
            client = AdbClient(self.sdk_env)
            if len(apk_paths) == 1:
                return client.install_apk(serial, apk_paths[0], grant_permissions=grant)
            return client.install_multiple_apks(serial, apk_paths, grant_permissions=grant)

        def _done(out: str) -> None:
            self.log(f"APK install result: {out}")
            messagebox.showinfo("APK Installed", f"Installed successfully:\n{out}", parent=self)
            self.refresh_installed_apps()

        self._run_async("Install APK", _install, _done)

    def refresh_installed_apps(self) -> None:
        serial = self._selected_serial()
        if not serial or not self.sdk_env.has_adb:
            return
        include_sys = self.show_system_apps_var.get()

        def _fetch() -> list[InstalledApp]:
            return AdbClient(self.sdk_env).list_packages(serial, include_system=include_sys)

        def _done(apps: list[InstalledApp]) -> None:
            self.installed_apps = apps
            self._render_apps_tree()

        self._run_async("List Packages", _fetch, _done, allow_concurrent=True)

    def _render_apps_tree(self) -> None:
        for item in self.apps_tree.get_children():
            self.apps_tree.delete(item)
        query = self.app_filter_var.get().strip().lower()
        for app in self.installed_apps:
            if query and query not in app.package_name.lower():
                continue
            category = "System" if app.is_system else "User / Installed"
            self.apps_tree.insert("", "end", iid=app.package_name, values=(app.package_name, category))

    def _selected_package(self) -> Optional[str]:
        sel = self.apps_tree.selection()
        if not sel:
            messagebox.showinfo("Select App", "Please select an app package from the list.", parent=self)
            return None
        return sel[0]

    def launch_selected_app(self) -> None:
        serial = self._require_serial()
        pkg = self._selected_package()
        if not serial or not pkg:
            return
        self.log(f"Launching {pkg} on {serial}...")
        self._run_async(
            "Launch App",
            lambda: AdbClient(self.sdk_env).launch_package(serial, pkg),
            lambda out: self.log(f"Launch output: {out}"),
        )

    def force_stop_selected_app(self) -> None:
        serial = self._require_serial()
        pkg = self._selected_package()
        if not serial or not pkg:
            return
        self._run_async(
            "Force Stop App",
            lambda: AdbClient(self.sdk_env).force_stop(serial, pkg),
            lambda _r: self.log(f"Force stopped {pkg}."),
        )

    def clear_selected_app_data(self) -> None:
        serial = self._require_serial()
        pkg = self._selected_package()
        if not serial or not pkg:
            return
        if not messagebox.askyesno("Clear App Data", f"Erase all app data for '{pkg}'?", parent=self):
            return
        self._run_async(
            "Clear App Data",
            lambda: AdbClient(self.sdk_env).clear_data(serial, pkg),
            lambda out: self.log(f"Cleared data for {pkg}: {out}"),
        )

    def uninstall_selected_app(self) -> None:
        serial = self._require_serial()
        pkg = self._selected_package()
        if not serial or not pkg:
            return
        if not messagebox.askyesno("Uninstall App", f"Uninstall '{pkg}' from {serial}?", parent=self):
            return
        self._run_async(
            "Uninstall App",
            lambda: AdbClient(self.sdk_env).uninstall_package(serial, pkg),
            lambda out: (self.log(f"Uninstall {pkg}: {out}"), self.refresh_installed_apps()),
        )

    # ------------------------------------------------------------------ Controls & Tools

    def _send_key(self, action: str) -> None:
        serial = self._require_serial()
        if not serial:
            return
        self._run_async(
            f"Key {action}",
            lambda: AdbClient(self.sdk_env).send_keyevent(serial, action),
            lambda _r: self.log(f"Sent key '{action}' to {serial}."),
            allow_concurrent=True,
        )

    def _set_rotation(self, landscape: bool) -> None:
        serial = self._require_serial()
        if not serial:
            return
        mode = "landscape" if landscape else "portrait"
        self._run_async(
            "Rotate Screen",
            lambda: AdbClient(self.sdk_env).set_rotation(serial, landscape),
            lambda _r: self.log(f"Set orientation to {mode}."),
            allow_concurrent=True,
        )

    def _send_text(self) -> None:
        serial = self._require_serial()
        text = self.send_text_var.get()
        if not serial or not text:
            return
        self._run_async(
            "Send Text",
            lambda: AdbClient(self.sdk_env).input_text(serial, text),
            lambda _r: self.log("Sent text input to device."),
        )

    def _open_url(self) -> None:
        serial = self._require_serial()
        url = self.open_url_var.get().strip()
        if not serial or not url:
            return
        self._run_async(
            "Open URL",
            lambda: AdbClient(self.sdk_env).open_url(serial, url),
            lambda out: self.log(f"Opened URL ({url}): {out}"),
        )

    def _take_screenshot(self) -> None:
        serial = self._require_serial()
        if not serial:
            return
        default_name = f"android_screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        save_path = filedialog.asksaveasfilename(
            title="Save Screenshot",
            defaultextension=".png",
            initialfile=default_name,
            filetypes=[("PNG Image", "*.png")],
            parent=self,
        )
        if not save_path:
            return

        def _capture() -> Path:
            return AdbClient(self.sdk_env).take_screenshot(serial, Path(save_path))

        def _done(path: Path) -> None:
            self.log(f"Saved screenshot to {path}")
            if messagebox.askyesno("Screenshot Saved", f"Saved to:\n{path}\n\nOpen image now?", parent=self):
                os.startfile(str(path))  # type: ignore[attr-defined]

        self._run_async("Screenshot", _capture, _done)

    def _push_file(self) -> None:
        serial = self._require_serial()
        if not serial:
            return
        chosen = filedialog.askopenfilename(title="Select File to Push to /sdcard/Download", parent=self)
        if not chosen:
            return
        self._run_async(
            "Push File",
            lambda: AdbClient(self.sdk_env).push_file(serial, Path(chosen)),
            lambda out: self.log(f"File push: {out}"),
        )

    # ------------------------------------------------------------------ SDK & Setup

    def _browse_sdk_dir(self) -> None:
        chosen = filedialog.askdirectory(title="Select Android SDK Directory", parent=self)
        if chosen:
            self.custom_sdk_var.set(chosen)
            self.refresh_all()

    def _install_java(self) -> None:
        self._run_async(
            "Install OpenJDK 17",
            lambda: install_openjdk_17(self.log),
            lambda _r: (
                self.log("OpenJDK 17 installation finished. Re-scanning environment..."),
                self.refresh_all(),
            ),
        )

    def _install_cmdline_tools(self) -> None:
        sdk_root = Path(self.custom_sdk_var.get().strip() or str(default_sdk_install_dir()))

        def _work() -> Path:
            return download_and_install_cmdline_tools(sdk_root, self.log)

        self._run_async(
            "Download Command-Line Tools",
            _work,
            lambda _p: self.refresh_all(),
        )

    def _install_emulator_and_image(self) -> None:
        api_choice = self.install_api_var.get().split(" ", 1)[0].strip()  # e.g. android-34
        variant = self.install_variant_var.get().strip()
        packages = [
            "platform-tools",
            "emulator",
            f"platforms;{api_choice}",
            f"system-images;{api_choice};{variant};x86_64",
        ]

        def _work() -> None:
            env = discover_environment(Path(self.custom_sdk_var.get().strip()), check_virt=False)
            install_sdk_packages(env, packages, self.log)

        def _done(_r: None) -> None:
            self.log("Android Emulator and System Image installed successfully!")
            messagebox.showinfo(
                "Setup Complete",
                "Android Emulator and System Image are installed.\nGo to 'Devices & Emulator' -> '+ New Virtual Device' to create your Android phone!",
                parent=self,
            )
            self.refresh_all()

        self._run_async("Install Emulator & System Image", _work, _done)
