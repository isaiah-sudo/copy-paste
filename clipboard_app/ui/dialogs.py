"""Modal dialogs: Preferences, Abbreviation Editor, Archive Prompt, and About."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from clipboard_app import APP_NAME, APP_VERSION
from clipboard_app.config import AppPaths, Settings
from clipboard_app.hotkeys import parse_hotkey
from clipboard_app.win32_api import open_in_explorer


class AbbreviationDialog(tk.Toplevel):
    """Modal dialog for adding or editing a text-expansion abbreviation."""

    def __init__(
        self,
        parent: tk.Misc,
        trigger: str = "",
        expansion: str = "",
        on_save: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        super().__init__(parent)
        self.title("Edit Abbreviation" if trigger else "Add Abbreviation")
        self.transient(parent)
        self.grab_set()
        self.resizable(True, True)
        self.minsize(420, 260)
        self.on_save = on_save

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="Trigger (no spaces, e.g. addr):").pack(anchor=tk.W)
        self.trigger_var = tk.StringVar(value=trigger)
        trig_entry = ttk.Entry(frame, textvariable=self.trigger_var)
        trig_entry.pack(fill=tk.X, pady=(2, 8))

        ttk.Label(frame, text="Expansion text:").pack(anchor=tk.W)
        self.exp_text = tk.Text(frame, height=6, wrap=tk.WORD, font=("Segoe UI", 9))
        self.exp_text.pack(fill=tk.BOTH, expand=True, pady=(2, 10))
        self.exp_text.insert("1.0", expansion)

        btns = ttk.Frame(frame)
        btns.pack(fill=tk.X)
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(btns, text="Save", command=self._save).pack(side=tk.RIGHT)

        trig_entry.focus_set()

    def _save(self) -> None:
        trig = self.trigger_var.get().strip()
        exp = self.exp_text.get("1.0", "end-1c")
        if not trig or any(ch.isspace() for ch in trig):
            messagebox.showwarning("Invalid Trigger", "Trigger must be non-empty and contain no spaces.", parent=self)
            return
        if not exp:
            messagebox.showwarning("Invalid Expansion", "Expansion text cannot be empty.", parent=self)
            return
        if self.on_save:
            self.on_save(trig, exp)
        self.destroy()


class ArchivePromptDialog(tk.Toplevel):
    """Non-blocking prompt when saved image count reaches cleanup threshold."""

    def __init__(
        self,
        parent: tk.Misc,
        image_count: int,
        on_archive: Callable[[], None],
        on_open_folder: Callable[[], None],
        on_snooze: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title("Image Cleanup Reminder")
        self.transient(parent)
        self.resizable(False, False)

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            frame,
            text=f"You have {image_count} saved clipboard images.\nWould you like to archive older images to a ZIP file?",
            justify=tk.LEFT,
        ).pack(anchor=tk.W, pady=(0, 14))

        btns = ttk.Frame(frame)
        btns.pack(fill=tk.X)
        ttk.Button(
            btns,
            text="Archive Older to ZIP",
            command=lambda: (on_archive(), self.destroy()),
        ).pack(side=tk.LEFT)
        ttk.Button(
            btns,
            text="Open Folder",
            command=lambda: (on_open_folder(), self.destroy()),
        ).pack(side=tk.LEFT, padx=6)
        ttk.Button(
            btns,
            text="Remind Later",
            command=lambda: (on_snooze(), self.destroy()),
        ).pack(side=tk.RIGHT)


class PreferencesDialog(tk.Toplevel):
    """Modal dialog for editing application settings."""

    def __init__(
        self,
        parent: tk.Misc,
        settings: Settings,
        paths: AppPaths,
        on_apply: Callable[[Settings], None],
        on_export: Callable[[], None],
        on_import: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title("Preferences")
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)
        self.settings = settings
        self.paths = paths
        self.on_apply = on_apply

        nb = ttk.Notebook(self, padding=10)
        nb.pack(fill=tk.BOTH, expand=True)

        # General Tab
        gen = ttk.Frame(nb, padding=10)
        nb.add(gen, text="General")
        self.poll_var = tk.IntVar(value=settings.poll_interval_ms)
        self.max_text_var = tk.IntVar(value=settings.max_text_items)
        self.mixed_var = tk.StringVar(value=settings.mixed_content_mode)
        self.clear_startup_var = tk.BooleanVar(value=settings.clear_on_startup)
        self.start_min_var = tk.BooleanVar(value=settings.start_minimized)
        self.min_close_var = tk.BooleanVar(value=settings.minimize_to_tray_on_close)
        self.live_exp_var = tk.BooleanVar(value=settings.enable_live_expansion)

        ttk.Label(gen, text="Clipboard poll interval (ms):").grid(row=0, column=0, sticky=tk.W, pady=3)
        ttk.Spinbox(gen, from_=200, to=5000, increment=100, textvariable=self.poll_var, width=10).grid(row=0, column=1, sticky=tk.W, pady=3)

        ttk.Label(gen, text="Max unpinned text items:").grid(row=1, column=0, sticky=tk.W, pady=3)
        ttk.Spinbox(gen, from_=20, to=2000, increment=20, textvariable=self.max_text_var, width=10).grid(row=1, column=1, sticky=tk.W, pady=3)

        ttk.Label(gen, text="Mixed content (text + image):").grid(row=2, column=0, sticky=tk.W, pady=3)
        ttk.Combobox(gen, textvariable=self.mixed_var, values=("both", "image", "text"), state="readonly", width=12).grid(row=2, column=1, sticky=tk.W, pady=3)

        ttk.Checkbutton(gen, text="Minimize to tray on close", variable=self.min_close_var).grid(row=3, column=0, columnspan=2, sticky=tk.W, pady=3)
        ttk.Checkbutton(gen, text="Start minimized to tray", variable=self.start_min_var).grid(row=4, column=0, columnspan=2, sticky=tk.W, pady=3)
        ttk.Checkbutton(gen, text="Clear unpinned history on startup", variable=self.clear_startup_var).grid(row=5, column=0, columnspan=2, sticky=tk.W, pady=3)
        ttk.Checkbutton(gen, text="Enable live text expansion", variable=self.live_exp_var).grid(row=6, column=0, columnspan=2, sticky=tk.W, pady=3)

        # Images Tab
        img_tab = ttk.Frame(nb, padding=10)
        nb.add(img_tab, text="Images")
        self.img_dir_var = tk.StringVar(value=settings.images_dir or str(paths.default_images_dir))
        self.monthly_var = tk.BooleanVar(value=settings.monthly_subfolders)
        self.cleanup_var = tk.IntVar(value=settings.cleanup_threshold)
        self.max_dim_var = tk.IntVar(value=settings.max_image_dimension)

        ttk.Label(img_tab, text="Images folder:").grid(row=0, column=0, sticky=tk.W, pady=3)
        dir_row = ttk.Frame(img_tab)
        dir_row.grid(row=1, column=0, columnspan=2, sticky=tk.EW, pady=(0, 6))
        ttk.Entry(dir_row, textvariable=self.img_dir_var, width=36).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(dir_row, text="Browse...", command=self._browse_dir).pack(side=tk.LEFT, padx=(6, 0))

        ttk.Checkbutton(img_tab, text="Organize into monthly subfolders (YYYY-MM)", variable=self.monthly_var).grid(row=2, column=0, columnspan=2, sticky=tk.W, pady=3)
        ttk.Label(img_tab, text="Cleanup prompt threshold (0 = off):").grid(row=3, column=0, sticky=tk.W, pady=3)
        ttk.Spinbox(img_tab, from_=0, to=1000, increment=10, textvariable=self.cleanup_var, width=10).grid(row=3, column=1, sticky=tk.W, pady=3)
        ttk.Label(img_tab, text="Max image dimension px (0 = original):").grid(row=4, column=0, sticky=tk.W, pady=3)
        ttk.Spinbox(img_tab, from_=0, to=8192, increment=128, textvariable=self.max_dim_var, width=10).grid(row=4, column=1, sticky=tk.W, pady=3)

        # Hotkeys & Backup Tab
        hk_tab = ttk.Frame(nb, padding=10)
        nb.add(hk_tab, text="Hotkeys & Backup")
        self.hk_toggle_var = tk.StringVar(value=settings.hotkey_toggle)
        self.hk_img_var = tk.StringVar(value=settings.hotkey_paste_image)
        self.hk_txt_var = tk.StringVar(value=settings.hotkey_paste_text)

        ttk.Label(hk_tab, text="Show/Hide Window:").grid(row=0, column=0, sticky=tk.W, pady=3)
        ttk.Entry(hk_tab, textvariable=self.hk_toggle_var, width=20).grid(row=0, column=1, sticky=tk.W, pady=3)
        ttk.Label(hk_tab, text="Paste Last Image:").grid(row=1, column=0, sticky=tk.W, pady=3)
        ttk.Entry(hk_tab, textvariable=self.hk_img_var, width=20).grid(row=1, column=1, sticky=tk.W, pady=3)
        ttk.Label(hk_tab, text="Paste Last Text:").grid(row=2, column=0, sticky=tk.W, pady=3)
        ttk.Entry(hk_tab, textvariable=self.hk_txt_var, width=20).grid(row=2, column=1, sticky=tk.W, pady=3)

        ttk.Separator(hk_tab, orient=tk.HORIZONTAL).grid(row=3, column=0, columnspan=2, sticky=tk.EW, pady=10)
        b_row = ttk.Frame(hk_tab)
        b_row.grid(row=4, column=0, columnspan=2, sticky=tk.W)
        ttk.Button(b_row, text="Export Backup JSON...", command=on_export).pack(side=tk.LEFT)
        ttk.Button(b_row, text="Import Backup JSON...", command=on_import).pack(side=tk.LEFT, padx=(8, 0))

        # Footer buttons
        footer = ttk.Frame(self, padding=(10, 0, 10, 10))
        footer.pack(fill=tk.X)
        ttk.Button(footer, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(footer, text="Save", command=self._save).pack(side=tk.RIGHT)

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.img_dir_var.get(), parent=self)
        if chosen:
            self.img_dir_var.set(chosen)

    def _save(self) -> None:
        for label, combo in [
            ("Show/Hide Window", self.hk_toggle_var.get()),
            ("Paste Last Image", self.hk_img_var.get()),
            ("Paste Last Text", self.hk_txt_var.get()),
        ]:
            if combo.strip():
                try:
                    parse_hotkey(combo)
                except ValueError as exc:
                    messagebox.showerror("Invalid Hotkey", f"{label}: {exc}", parent=self)
                    return

        self.settings.poll_interval_ms = max(100, int(self.poll_var.get()))
        self.settings.max_text_items = max(10, int(self.max_text_var.get()))
        self.settings.mixed_content_mode = self.mixed_var.get()
        self.settings.clear_on_startup = self.clear_startup_var.get()
        self.settings.start_minimized = self.start_min_var.get()
        self.settings.minimize_to_tray_on_close = self.min_close_var.get()
        self.settings.enable_live_expansion = self.live_exp_var.get()
        self.settings.images_dir = self.img_dir_var.get().strip()
        self.settings.monthly_subfolders = self.monthly_var.get()
        self.settings.cleanup_threshold = max(0, int(self.cleanup_var.get()))
        self.settings.max_image_dimension = max(0, int(self.max_dim_var.get()))
        self.settings.hotkey_toggle = self.hk_toggle_var.get().strip()
        self.settings.hotkey_paste_image = self.hk_img_var.get().strip()
        self.settings.hotkey_paste_text = self.hk_txt_var.get().strip()

        self.on_apply(self.settings)
        self.destroy()


class AboutDialog(tk.Toplevel):
    """About dialog showing version, paths, hotkeys, and optional update check."""

    def __init__(self, parent: tk.Misc, settings: Settings, paths: AppPaths) -> None:
        super().__init__(parent)
        self.title(f"About {APP_NAME}")
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)
        self.settings = settings

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text=f"{APP_NAME} v{APP_VERSION}", font=("Segoe UI", 12, "bold")).pack(anchor=tk.W)
        mode = "Portable Mode" if paths.portable else "Standard Mode"
        ttk.Label(frame, text=f"Lightweight Windows Clipboard & Image Manager ({mode})").pack(anchor=tk.W, pady=(2, 10))

        ttk.Label(frame, text=f"Data Folder: {paths.data_dir}").pack(anchor=tk.W)
        ttk.Label(frame, text=f"Images Folder: {settings.resolved_images_dir(paths)}").pack(anchor=tk.W, pady=(2, 10))

        hk_text = (
            f"Hotkeys:\n"
            f"  • Toggle Window: {settings.hotkey_toggle}\n"
            f"  • Paste Last Image: {settings.hotkey_paste_image}\n"
            f"  • Paste Last Text: {settings.hotkey_paste_text}"
        )
        ttk.Label(frame, text=hk_text, justify=tk.LEFT).pack(anchor=tk.W, pady=(0, 12))

        btns = ttk.Frame(frame)
        btns.pack(fill=tk.X)
        ttk.Button(btns, text="Open Data Folder", command=lambda: open_in_explorer(paths.data_dir)).pack(side=tk.LEFT)
        ttk.Button(
            btns,
            text="Open Images Folder",
            command=lambda: open_in_explorer(settings.resolved_images_dir(paths)),
        ).pack(side=tk.LEFT, padx=6)
        if settings.update_check_url.strip():
            ttk.Button(btns, text="Check Updates", command=self._check_updates).pack(side=tk.LEFT)
        if getattr(sys, "frozen", False):
            from clipboard_app.installer import is_installed_copy

            exe = Path(sys.executable)
            if is_installed_copy(exe):
                ttk.Button(
                    btns,
                    text="Uninstall...",
                    command=lambda: subprocess.Popen([str(exe), "--uninstall"]),
                ).pack(side=tk.LEFT, padx=(6, 0))
            else:
                ttk.Button(
                    btns,
                    text="Install to Windows...",
                    command=lambda: subprocess.Popen([str(exe), "--install"]),
                ).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(btns, text="Close", command=self.destroy).pack(side=tk.RIGHT)

    def _check_updates(self) -> None:
        url = self.settings.update_check_url.strip()

        def _worker() -> None:
            try:
                with urllib.request.urlopen(url, timeout=4) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                latest = str(data.get("version", ""))
                msg = (
                    f"Latest version: {latest} (current: {APP_VERSION})"
                    if latest
                    else "No version field found."
                )
            except Exception as exc:
                msg = f"Update check failed: {exc}"
            self.after(0, lambda: messagebox.showinfo("Update Check", msg, parent=self))

        threading.Thread(target=_worker, daemon=True).start()
