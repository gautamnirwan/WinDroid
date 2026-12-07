# WinDroid — Open-Source Android 17 Tablet Emulator & Gaming Keymapper for Windows

**WinDroid** is a free, open-source Windows 10/11 desktop launcher and controller (`pywebview` + Windows DWM Acrylic + Edge WebView2) built around Google's official **Android SDK Emulator (`emulator.exe`)**, **`avdmanager`**, **`sdkmanager`**, and **ADB (`adb.exe`)**.

It lets you run a full **Android 17 Tablet** on Windows with borderless screen-matched fullscreen mode, a floating control bar, persistent RAM/CPU/storage upgrades without wiping apps, and an interactive on-screen **Game Keymapper** (WASD + Mouse Cursor Aim for FPS/MOBA/Racing games).

---

## Features

- **Modern Windows 10/11 Desktop UI**
  - Frameless interface (`pywebview` + Edge WebView2) with a classic Tkinter fallback (`python -m droiddesk --tk`).
  - Five dedicated tabs: **Devices**, **Apps & APKs**, **Controls**, **Game Keymapper**, and **SDK & Setup**.
- **Android 17 Tablet Mode & Screen-Matched Fullscreen**
  - Create and manage tablet virtual devices (`Tablet 16:10 Fullscreen`, `Pixel Tablet`, `Large Desktop Tablet`, `Medium Tablet`).
  - Switch cleanly between **Fullscreen** and **Windowed** mode, or minimize Android at any time to use other Windows apps.
  - **Safe Hardware Updates:** Change RAM, CPU cores, and disk storage in **Edit Hardware** without erasing your installed apps, logins, or game data.
- **Floating Control Bar**
  - Always-on-top draggable pill bar while Android is running with **Back**, **Home**, **Recent Apps**, **Vol- / Vol+**, **Rotate**, **🎮 Keys** (`F1`), **Restart**, **Shut Down (`Off`)**, **Min**, **Full**, and **Win** controls.
- **On-Screen Game Keymapper (`F1` / `F2` / `~`)**
  - Transparent overlay directly on top of the live game window (`+ Tap Key`, `+ WASD`, `+ Cursor Aim`, `Save & Play`).
  - Built-in preset profiles: `BGMI_FreeFire_FPS`, `MOBA_Action`, and `Racing_Arcade`, plus custom profiles saved as JSON under `runtime/keymaps/`.
  - **F1** toggles keymapping on/off; **F2** or **`~`** locks/unlocks cursor aim for camera look (`Left/Right Click` for Fire/Scope).
- **Apps & APKs + Device Controls**
  - Drag-and-drop `.apk` / split APK installation, launch, force-stop, clear data, and uninstall.
  - Webcam and microphone passthrough (`-camera-front`, `-camera-back`, `-allow-host-audio`), file push to `/sdcard/Download`, text input, URL opening, and PNG screenshots.
- **Portable Ready**
  - Automatically detects a sibling `runtime/` directory (`runtime/jdk`, `runtime/android-sdk`, `runtime/avd`, `runtime/keymaps`) and auto-heals AVD `.ini` paths when moved across Windows PCs.

---

## System Requirements

- **OS:** Windows 10 (64-bit) or Windows 11 (64-bit) with Microsoft Edge WebView2 Runtime (pre-installed on Windows 11)
- **CPU:** Hardware Virtualization enabled in BIOS/UEFI (**Intel VT-x** or **AMD SVM**)
- **RAM:** **8 GB+** host RAM recommended (**16 GB** suggested by Android Emulator when allocating 6 GB to Android; can be lowered to 4 GB / `4096 MB` in **Edit Hardware**)
- **Storage:** **~20 GB free disk space** (Android creates user data & snapshot images on first boot)

---

## Instructions: How to Install & Run

### Method 1 — Windows App Installer (For Everyone)

1. Download **`WinDroid-Win-App-v1.0.0.zip`** (`~21 MB`) from the [Releases](https://github.com/gautamnirwan/WinDroid/releases) page and extract it to any folder (for example, `C:\WinDroid`).
2. Double-click **`DroidDesk.exe`** inside the extracted folder.
3. Open the **SDK & Setup** tab and run the 3 built-in setup buttons:
   - **1. Install OpenJDK 17** (installs Microsoft OpenJDK 17)
   - **2. Download Command-Line Tools** (fetches official Google Android SDK CLI tools)
   - **3. Install Emulator & System Image** (defaults to **Android 17 (`android-37.0`) Google Play Store `x86_64`**)
4. Switch to **Tablet Devices**, select **`Android_17_Tablet`** (or click **+ New Tablet**), and click **Launch**.

> **Portable / Offline Tip:** Once downloaded, if you keep `jdk/`, `android-sdk/`, `avd/`, and `keymaps/` inside a `runtime/` folder next to `DroidDesk.exe`, WinDroid automatically heals AVD paths when copied to any other Windows 10/11 PC.

---

### Method 2 — Run from Open-Source Python Code

#### 1. Clone the Repository
```powershell
git clone https://github.com/gautamnirwan/WinDroid.git
cd WinDroid
```

#### 2. Install Python Dependencies
Requires **Python 3.11+**:
```powershell
pip install -r requirements.txt
```

#### 3. Launch WinDroid
```powershell
python -m droiddesk
```
Or run directly via:
```powershell
python run_droiddesk.py
```
If WebView2 is unavailable, start the Tkinter fallback UI:
```powershell
python -m droiddesk --tk
```
Run CLI environment diagnostics:
```powershell
python -m droiddesk --check
```

---

## Using the Game Keymapper (BGMI / Free Fire / MOBA)

1. Boot your Android tablet and launch your game.
2. Click **`🎮 Keys`** on the top floating control bar (or press **`F1`**) to open the transparent **On-Screen Keymapper** overlay over your game.
3. Select a preset (`BGMI_FreeFire_FPS`, `MOBA_Action`, `Racing_Arcade`) or click **`+ New`**:
   - **`+ WASD`**: Drag the movement ring over the on-screen joystick.
   - **`+ Cursor Aim`**: Drag over the camera/aim area of your screen.
   - **`+ Tap Key`**: Click anywhere on a button (Jump, Crouch, Reload, Scope, Fire) and press the keyboard key or mouse button to bind.
4. Click **`Save & Play (F1)`**.
5. **In-Game Controls:**
   - **`F1`** — Arm / Pause keyboard mapping
   - **`F2`** or **`~`** — Toggle Cursor Lock (mouse aim) vs Free Mouse
   - **`WASD`** — Move
   - **`Left / Right Click`** — Bound game actions when armed

---

## Running Tests

```powershell
python -m unittest discover -s tests -v
```

---

## Project Structure

```text
WinDroid/
├── droiddesk/               # Core Python package (AVD, ADB, SDK, Keymapper, UI)
│   ├── adb_client.py        # ADB wrapper (APK install, input, screenshots, power)
│   ├── avd_manager.py       # AVD creation, hardware resize, path healing, launch
│   ├── keymapper.py         # Multi-touch sendevent & mouse aim engine + presets
│   ├── sdk_discovery.py     # Portable/system JDK, SDK, and VT-x/SVM detection
│   ├── sdk_installer.py     # Official Android SDK & OpenJDK installer helpers
│   └── ui/                  # Glass WebView2 host, Acrylic DWM, web UI, Tk fallback
├── assets/droiddesk.ico     # Application icon
├── tests/                   # Unit test suite
├── launch.bat               # Windows convenience launcher
├── requirements.txt         # pywebview, pillow, pyinstaller
├── run_droiddesk.py         # Script entry point
└── LICENSE                  # MIT License
```

---

## License

Released under the [MIT License](LICENSE). Third-party Android SDK components, system images, and OpenJDK downloaded at runtime remain subject to their respective upstream licenses.
