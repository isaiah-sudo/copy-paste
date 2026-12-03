"""Built-in Windows installer and uninstaller wizard for ClipboardManager.exe."""

from __future__ import annotations

import os
import shutil
import subprocess
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from clipboard_app import APP_NAME, APP_VERSION
from clipboard_app.config import resource_path
from clipboard_app.win32_api import enable_dpi_awareness

DEFAULT_INSTALL_DIR = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "ClipboardManager"
)
UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipboardManager"
RUN_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def is_installed_copy(exe_path: Path, install_dir: Path = DEFAULT_INSTALL_DIR) -> bool:
    """Return True if exe_path resides inside install_dir."""
    try:
        return Path(exe_path).resolve().parent == Path(install_dir).resolve()
    except OSError:
        return False


def create_shortcut(
    lnk_path: Path, target_exe: Path, working_dir: Path, description: str = APP_NAME
) -> None:
    """Create a Windows .lnk shortcut using WScript.Shell via hidden PowerShell."""
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["CM_LNK_PATH"] = str(lnk_path)
    env["CM_TARGET_EXE"] = str(target_exe)
    env["CM_WORK_DIR"] = str(working_dir)
    env["CM_DESC"] = description
    ps_cmd = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:CM_LNK_PATH);"
        "$s.TargetPath=$env:CM_TARGET_EXE;"
        "$s.WorkingDirectory=$env:CM_WORK_DIR;"
        "$s.IconLocation=\"$($env:CM_TARGET_EXE),0\";"
        "$s.Description=$env:CM_DESC;"
        "$s.Save()"
    )
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
        env=env,
        check=True,
        creationflags=creation_flags,
    )


def install_app(
    source_exe: Path,
    install_dir: Path = DEFAULT_INSTALL_DIR,
    create_start_menu: bool = True,
    create_desktop: bool = True,
    start_with_windows: bool = False,
    start_menu_dir: Optional[Path] = None,
    desktop_dir: Optional[Path] = None,
    skip_registry: bool = False,
) -> Path:
    """Install ClipboardManager.exe to install_dir, create shortcuts, and register uninstaller."""
    source_exe = Path(source_exe).resolve()
    install_dir = Path(install_dir)
    install_dir.mkdir(parents=True, exist_ok=True)
    target_exe = install_dir / "ClipboardManager.exe"

    if source_exe != target_exe.resolve():
        shutil.copy2(source_exe, target_exe)

    sm_dir = start_menu_dir or (
        Path(os.environ.get("APPDATA", str(Path.home())))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
    )
    dk_dir = desktop_dir or (Path.home() / "Desktop")

    if create_start_menu:
        create_shortcut(sm_dir / f"{APP_NAME}.lnk", target_exe, install_dir)
    if create_desktop:
        create_shortcut(dk_dir / f"{APP_NAME}.lnk", target_exe, install_dir)

    if not skip_registry:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "isaiah-sudo")
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, f"{target_exe},0")
            winreg.SetValueEx(
                key, "UninstallString", 0, winreg.REG_SZ, f'"{target_exe}" --uninstall'
            )
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)

        if start_with_windows:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_REG_KEY) as key:
                winreg.SetValueEx(
                    key, "ClipboardManager", 0, winreg.REG_SZ, f'"{target_exe}" --minimized'
                )

    return target_exe


def uninstall_app(
    install_dir: Path = DEFAULT_INSTALL_DIR,
    remove_data: bool = False,
    start_menu_dir: Optional[Path] = None,
    desktop_dir: Optional[Path] = None,
    skip_registry: bool = False,
    schedule_self_delete: bool = False,
) -> None:
    """Uninstall ClipboardManager, removing shortcuts, registry entries, and install_dir."""
    sm_dir = start_menu_dir or (
        Path(os.environ.get("APPDATA", str(Path.home())))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
    )
    dk_dir = desktop_dir or (Path.home() / "Desktop")

    for lnk in (sm_dir / f"{APP_NAME}.lnk", dk_dir / f"{APP_NAME}.lnk"):
        if lnk.exists():
            try:
                lnk.unlink()
            except OSError:
                pass

    if not skip_registry:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY)
        except OSError:
            pass
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_REG_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, "ClipboardManager")
        except OSError:
            pass

    if remove_data:
        data_dir = Path(os.environ.get("APPDATA", str(Path.home()))) / "ClipboardManager"
        if data_dir.exists():
            shutil.rmtree(data_dir, ignore_errors=True)

    install_dir = Path(install_dir)
    if schedule_self_delete and install_dir.exists():
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            ["cmd.exe", "/c", f'ping 127.0.0.1 -n 2 >nul & rmdir /s /q "{install_dir}"'],
            creationflags=creation_flags,
        )
    elif install_dir.exists():
        shutil.rmtree(install_dir, ignore_errors=True)


def run_install_wizard(source_exe: Path) -> str:
    """Show Tkinter Setup Wizard. Returns 'installed', 'portable', or 'cancelled'."""
    enable_dpi_awareness()
    result = {"action": "cancelled"}

    root = tk.Tk()
    root.title(f"{APP_NAME} v{APP_VERSION.rsplit('.', 1)[0]} Setup")
    root.resizable(False, False)
    icon_path = resource_path("resources/clipboard.ico")
    if icon_path.exists():
        try:
            root.iconbitmap(default=str(icon_path))
        except Exception:
            pass

    frame = ttk.Frame(root, padding=16)
    frame.pack(fill=tk.BOTH, expand=True)

    ttk.Label(frame, text=f"Install {APP_NAME}", font=("Segoe UI", 12, "bold")).pack(anchor=tk.W)
    ttk.Label(
        frame,
        text="Install to your user folder with shortcuts & Add/Remove Programs support,\nor run portably without installing.",
        justify=tk.LEFT,
    ).pack(anchor=tk.W, pady=(4, 12))

    ttk.Label(frame, text="Install Location:").pack(anchor=tk.W)
    dir_row = ttk.Frame(frame)
    dir_row.pack(fill=tk.X, pady=(2, 10))
    dir_var = tk.StringVar(value=str(DEFAULT_INSTALL_DIR))
    ttk.Entry(dir_row, textvariable=dir_var, width=44).pack(side=tk.LEFT, fill=tk.X, expand=True)
    ttk.Button(
        dir_row,
        text="Browse...",
        command=lambda: (
            (chosen := filedialog.askdirectory(initialdir=dir_var.get(), parent=root))
            and dir_var.set(chosen)
        ),
    ).pack(side=tk.LEFT, padx=(6, 0))

    sm_var = tk.BooleanVar(value=True)
    desk_var = tk.BooleanVar(value=True)
    startup_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(frame, text="Create Start Menu shortcut", variable=sm_var).pack(anchor=tk.W, pady=2)
    ttk.Checkbutton(frame, text="Create Desktop shortcut", variable=desk_var).pack(anchor=tk.W, pady=2)
    ttk.Checkbutton(
        frame, text="Launch automatically when Windows starts", variable=startup_var
    ).pack(anchor=tk.W, pady=(2, 14))

    btns = ttk.Frame(frame)
    btns.pack(fill=tk.X)

    def _do_install() -> None:
        try:
            target = install_app(
                source_exe=source_exe,
                install_dir=Path(dir_var.get().strip() or str(DEFAULT_INSTALL_DIR)),
                create_start_menu=sm_var.get(),
                create_desktop=desk_var.get(),
                start_with_windows=startup_var.get(),
            )
            subprocess.Popen([str(target), "--no-installer"])
            result["action"] = "installed"
            root.destroy()
        except Exception as exc:
            messagebox.showerror("Installation Failed", str(exc), parent=root)

    def _do_portable() -> None:
        result["action"] = "portable"
        root.destroy()

    ttk.Button(btns, text="Install & Launch", command=_do_install).pack(side=tk.LEFT)
    ttk.Button(btns, text="Run Portable", command=_do_portable).pack(side=tk.LEFT, padx=8)
    ttk.Button(btns, text="Cancel", command=root.destroy).pack(side=tk.RIGHT)

    root.mainloop()
    return result["action"]


def run_uninstall_wizard(install_dir: Path = DEFAULT_INSTALL_DIR) -> bool:
    """Show Tkinter Uninstall confirmation dialog. Returns True if uninstalled."""
    enable_dpi_awareness()
    result = {"done": False}

    root = tk.Tk()
    root.title(f"Uninstall {APP_NAME}")
    root.resizable(False, False)
    icon_path = resource_path("resources/clipboard.ico")
    if icon_path.exists():
        try:
            root.iconbitmap(default=str(icon_path))
        except Exception:
            pass

    frame = ttk.Frame(root, padding=16)
    frame.pack(fill=tk.BOTH, expand=True)

    ttk.Label(frame, text=f"Uninstall {APP_NAME}?", font=("Segoe UI", 11, "bold")).pack(anchor=tk.W)
    ttk.Label(frame, text=f"Install folder: {install_dir}").pack(anchor=tk.W, pady=(4, 10))

    remove_data_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        frame,
        text="Also delete saved clipboard history & settings (%APPDATA%\\ClipboardManager)",
        variable=remove_data_var,
    ).pack(anchor=tk.W, pady=(0, 14))

    btns = ttk.Frame(frame)
    btns.pack(fill=tk.X)

    def _do_uninstall() -> None:
        uninstall_app(
            install_dir=install_dir,
            remove_data=remove_data_var.get(),
            schedule_self_delete=True,
        )
        result["done"] = True
        messagebox.showinfo("Uninstalled", f"{APP_NAME} has been uninstalled.", parent=root)
        root.destroy()

    ttk.Button(btns, text="Uninstall", command=_do_uninstall).pack(side=tk.LEFT)
    ttk.Button(btns, text="Cancel", command=root.destroy).pack(side=tk.RIGHT)

    root.mainloop()
    return result["done"]
