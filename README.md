# Clipboard Manager + Image Saver

A lightweight, portable Windows `.exe` clipboard manager that captures both text and images, featuring live text expansion abbreviations, organized storage, direct paste-back, and system-tray accessibility.

## Features
- **Text Clipboard History**: Automatically captures copied text snippets (200+ items by default), with live search, permanent pinning, and JSON backup export/import.
- **Live Text Expansion**: Define custom abbreviations (e.g., `addr` → full street address) that expand automatically when followed by `Space`, `Tab`, or `Enter`.
- **Image Clipboard Capture**: Detects copied images and saves them as timestamped PNGs (`YYYYMMDD_HHMMSS_XXXX.png`) with SHA-256 deduplication, optional monthly subfolder rotation (`YYYY-MM`), optional max-dimension resizing, and a responsive thumbnail grid.
- **Direct Paste-Back & Drag-and-Drop**: Double-click any text snippet or image (or use global hotkeys) to paste directly into your previously active application. Drag and drop image files onto the window to import them.
- **System Tray**: Minimal-footprint Win32 tray icon with quick actions and minimize-to-tray support.
- **Portable Mode**: Run from a USB drive or local folder with all data kept alongside the executable.

## Quick Start
- **Single-File Executable + Built-in Installer**: Run `dist\ClipboardManager.exe` — on first launch it offers a built-in **Setup Wizard** to install to `%LOCALAPPDATA%\Programs\ClipboardManager` (with Start Menu & Desktop shortcuts, optional Windows startup, and Add/Remove Programs uninstaller) or **Run Portable** without installing.
- **Standalone Script Installer**: Alternatively, double-click `installer\Install_ClipboardManager.bat` (or run `installer\install.ps1`).
- **From Source**:
  ```powershell
  pip install -r requirements.txt
  python clipboard_manager.py
  ```

### Windows Installer Options
```powershell
# Silent install with automatic Windows startup
powershell -NoProfile -ExecutionPolicy Bypass -File installer\install.ps1 -StartWithWindows -Silent

# Uninstall (preserves %APPDATA%\ClipboardManager unless -RemoveData is passed)
powershell -NoProfile -ExecutionPolicy Bypass -File installer\uninstall.ps1
```
To compile a standalone `ClipboardManager_Setup_1.0.0.exe` installer, install [Inno Setup 6](https://jrsoftware.org/isinfo.php) and run:
```powershell
python build.py --installer
```

### CLI Flags
- `--portable` — Store settings, history, and images in `.\data\` next to the executable (also enabled automatically if `portable.flag` or `portable.txt` exists in the same folder).
- `--minimized` — Start minimized to the system tray.
- `--version` — Print the application version and exit.
- `--self-test` — Run an internal sanity check and exit.

## Default Global Hotkeys
| Hotkey | Action |
| :--- | :--- |
| `Win+Shift+V` | Show / hide the main window |
| `Ctrl+Shift+V` | Paste the last saved image to the active app |
| `Ctrl+Shift+T` | Paste the last saved text snippet to the active app |

*(All hotkeys can be customized in **Preferences → Hotkeys & Backup**.)*

## Storage & Organization
- **Standard Mode**:
  - Settings, text history, abbreviations, and image index: `%APPDATA%\ClipboardManager\`
  - Saved images: `%USERPROFILE%\Documents\ClipboardImages\`
- **Portable Mode**:
  - All data and images: `.\data\`
- **Resilience & Cleanup**:
  - JSON files are written atomically with `.bak` fallback recovery.
  - Configurable cleanup prompt (default: 50 images) to archive older images into a `.zip` file.

## Building from Source
```powershell
pip install -r requirements.txt
python build.py
```
This packages `dist\ClipboardManager.exe` using PyInstaller with unused modules excluded. Pushing a `v*` tag triggers `.github/workflows/release.yml` to create a GitHub Release with the executable.

## Running Tests
```powershell
python -m unittest discover -s tests -v
python clipboard_manager.py --self-test
```

## Project Structure
- `clipboard_manager.py` — Application entry point and CLI flags
- `clipboard_app/` — Core modules (`config.py`, `storage.py`, `win32_api.py`, `monitor.py`, `hotkeys.py`, `tray.py`, `icon_gen.py`) and Tkinter/ttk UI (`ui/`)
- `tests/` — Unit, integration, and Win32 clipboard round-trip tests
- `build.py` — PyInstaller build script

## Notes
- Unsigned PyInstaller executables may occasionally trigger false-positive warnings in some antivirus scanners.
