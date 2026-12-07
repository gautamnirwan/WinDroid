"""Dark modern ttk styling for DroidDesk."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


PALETTE = {
    "bg": "#0f141a",
    "surface": "#18202a",
    "surface_alt": "#1f2936",
    "border": "#2b3748",
    "text": "#e6edf3",
    "muted": "#8b98a9",
    "accent": "#3ddc84",  # Android green
    "accent_dark": "#25b868",
    "accent_fg": "#08140d",
    "danger": "#f85149",
    "warning": "#d29922",
    "info": "#58a6ff",
}


def apply_dark_theme(root: tk.Misc) -> ttk.Style:
    """Configure a clean dark theme on the root Tkinter window."""
    style = ttk.Style(root)
    style.theme_use("clam")

    root.configure(bg=PALETTE["bg"])

    style.configure(".", background=PALETTE["bg"], foreground=PALETTE["text"], font=("Segoe UI", 10))
    style.configure("TFrame", background=PALETTE["bg"])
    style.configure("Card.TFrame", background=PALETTE["surface"], relief="flat")
    style.configure("TLabel", background=PALETTE["bg"], foreground=PALETTE["text"])
    style.configure("Card.TLabel", background=PALETTE["surface"], foreground=PALETTE["text"])
    style.configure("Muted.TLabel", background=PALETTE["bg"], foreground=PALETTE["muted"], font=("Segoe UI", 9))
    style.configure("CardMuted.TLabel", background=PALETTE["surface"], foreground=PALETTE["muted"], font=("Segoe UI", 9))
    style.configure("Header.TLabel", background=PALETTE["bg"], foreground=PALETTE["text"], font=("Segoe UI Semibold", 15))
    style.configure("Section.TLabel", background=PALETTE["surface"], foreground=PALETTE["text"], font=("Segoe UI Semibold", 11))

    style.configure(
        "TButton",
        background=PALETTE["surface_alt"],
        foreground=PALETTE["text"],
        bordercolor=PALETTE["border"],
        padding=(12, 6),
        relief="flat",
    )
    style.map(
        "TButton",
        background=[("active", PALETTE["border"]), ("disabled", PALETTE["surface"])],
        foreground=[("disabled", PALETTE["muted"])],
    )

    style.configure(
        "Accent.TButton",
        background=PALETTE["accent"],
        foreground=PALETTE["accent_fg"],
        font=("Segoe UI Semibold", 10),
        padding=(14, 7),
        borderwidth=0,
    )
    style.map(
        "Accent.TButton",
        background=[("active", PALETTE["accent_dark"]), ("disabled", PALETTE["surface_alt"])],
        foreground=[("disabled", PALETTE["muted"])],
    )

    style.configure(
        "Danger.TButton",
        background="#3b1d22",
        foreground="#ffb4ae",
        bordercolor="#6e2c32",
        padding=(12, 6),
    )
    style.map("Danger.TButton", background=[("active", "#5a262d")])

    style.configure(
        "TEntry",
        fieldbackground=PALETTE["surface_alt"],
        foreground=PALETTE["text"],
        insertcolor=PALETTE["text"],
        bordercolor=PALETTE["border"],
        padding=5,
    )
    style.configure(
        "TCombobox",
        fieldbackground=PALETTE["surface_alt"],
        background=PALETTE["surface_alt"],
        foreground=PALETTE["text"],
        arrowcolor=PALETTE["text"],
        bordercolor=PALETTE["border"],
        padding=4,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", PALETTE["surface_alt"])],
        selectbackground=[("readonly", PALETTE["surface_alt"])],
        selectforeground=[("readonly", PALETTE["text"])],
    )

    style.configure("TCheckbutton", background=PALETTE["bg"], foreground=PALETTE["text"])
    style.map("TCheckbutton", background=[("active", PALETTE["bg"])])
    style.configure("Card.TCheckbutton", background=PALETTE["surface"], foreground=PALETTE["text"])
    style.map("Card.TCheckbutton", background=[("active", PALETTE["surface"])])

    style.configure("TNotebook", background=PALETTE["bg"], borderwidth=0)
    style.configure(
        "TNotebook.Tab",
        background=PALETTE["surface"],
        foreground=PALETTE["muted"],
        padding=(14, 8),
        font=("Segoe UI Semibold", 10),
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", PALETTE["surface_alt"]), ("active", PALETTE["surface_alt"])],
        foreground=[("selected", PALETTE["accent"]), ("active", PALETTE["text"])],
    )

    style.configure(
        "Treeview",
        background=PALETTE["surface"],
        foreground=PALETTE["text"],
        fieldbackground=PALETTE["surface"],
        bordercolor=PALETTE["border"],
        rowheight=28,
    )
    style.configure(
        "Treeview.Heading",
        background=PALETTE["surface_alt"],
        foreground=PALETTE["text"],
        font=("Segoe UI Semibold", 9),
        relief="flat",
    )
    style.map(
        "Treeview",
        background=[("selected", "#234a38")],
        foreground=[("selected", PALETTE["text"])],
    )

    return style
