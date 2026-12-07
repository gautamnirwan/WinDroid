# GlassDroidTab — Translucent Glass Android 17 Tablet Emulator for Windows

**GlassDroidTab** (package: `droiddesk`) is a Windows 10/11 translucent frosted-glass desktop application (`pywebview` + Windows 11 DWM Acrylic + Edge WebView2) that manages the official **Android SDK Emulator (`emulator.exe`)**, **`avdmanager`**, **`sdkmanager`**, and **ADB (`adb.exe`)** so you can boot real Android 17 tablet devices, install `.apk` files, map keyboard/mouse game controls, and run Android apps on Windows.

## Features

- **Translucent Glass UI (Windows 11 Acrylic + Glassmorphism)**
  - Frameless rounded-corner window with native Windows 11 Acrylic blur (`dwmapi` / `SetWindowCompositionAttribute`), frosted glass cards, glowing status indicators, and drag-and-drop `.apk` installation.
  - Packaged as a standalone Windows app at `dist\DroidDesk\DroidDesk.exe` (with custom icon), or runnable from Python (`python -m droiddesk`).
  - Includes a classic Tkinter fallback (`python -m droiddesk --tk`).
- **Virtual Device (AVD) Manager (`Devices` tab)**
  - Create virtual phones/tablets (Pixel 8, Pixel 7, Pixel Tablet, etc.) with custom RAM and storage.
  - Launch emulators with configurable GPU acceleration (`auto`, `host`, `swiftshader_indirect`, `off`), Cold Boot, Wipe Data, and Mute Audio options.
- **APK Installer & App Manager (`Apps & APKs` tab)**
  - Drag and drop `.apk` files (single or split bundles) onto the window or browse from Windows to install directly onto a running emulator.
  - Search installed apps, Launch, Force Stop, Clear Data, or Uninstall.
- **Controls & Tools (`Controls` tab)**
  - Send Home, Back, Recents, Power, Volume, and Screen Rotation events.
  - Type text into focused fields, open URLs in Android's browser, push files to `/sdcard/Download`, and capture PNG screenshots with inline preview.
- **SDK & Environment Setup (`SDK & Setup` tab)**
  - Auto-detects Java JDK, Android SDK, `sdkmanager`, `avdmanager`, `emulator.exe`, `adb.exe`, and hardware virtualization.
  - One-click installers for OpenJDK 17, Android Command-Line Tools, Emulator, Platform-Tools, and `x86_64` system images (including Google Play Store).

## Quick Start

- **Standalone Desktop App:** Run `dist\DroidDesk\DroidDesk.exe` or double-click `launch.bat`.
- **From Python:**
  ```powershell
  python -m droiddesk
  ```
- **Terminal Diagnostics Check:**
  ```powershell
  python -m droiddesk --check
  ```

## Running Tests

```powershell
python -m unittest discover -s tests -v
```
