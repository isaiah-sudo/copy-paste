"""Main application window coordinating monitor, hotkeys, tray, and UI tabs."""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from PIL import Image

from clipboard_app import APP_NAME, APP_VERSION
from clipboard_app.config import AppPaths, Settings, resource_path
from clipboard_app.hotkeys import GlobalHotkeyManager, LiveTextExpander
from clipboard_app.monitor import ClipboardMonitor
from clipboard_app.storage import (
    AbbreviationStore,
    BackupManager,
    ImageEntry,
    ImageStore,
    TextHistoryStore,
)
from clipboard_app.tray import SystemTrayIcon
from clipboard_app.ui.dialogs import AboutDialog, ArchivePromptDialog, PreferencesDialog
from clipboard_app.ui.images_tab import ImagesTab
from clipboard_app.ui.text_tab import TextTab
from clipboard_app.win32_api import (
    enable_dpi_awareness,
    enable_file_drop,
    get_foreground_window,
    open_in_explorer,
    restore_foreground_window,
    send_ctrl_v,
    set_clipboard_image,
    set_clipboard_text,
)

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}


class ClipboardManagerApp:
    """Main controller + Tkinter window."""

    def __init__(self, portable: bool | None = None, start_minimized: bool | None = None) -> None:
        enable_dpi_awareness()
        self.paths = AppPaths(portable=portable)
        self.settings = Settings.load(self.paths.settings_file)
        images_dir = self.settings.resolved_images_dir(self.paths)
        self.paths.ensure_dirs(images_dir)

        self.text_store = TextHistoryStore(
            self.paths.text_history_file, max_items=self.settings.max_text_items
        )
        if self.settings.clear_on_startup:
            self.text_store.clear(include_pinned=False)

        self.abbr_store = AbbreviationStore(self.paths.abbreviations_file)
        self.image_store = ImageStore(
            self.paths.image_index_file,
            images_dir,
            monthly_subfolders=self.settings.monthly_subfolders,
            max_dimension=self.settings.max_image_dimension,
        )

        self.ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._last_external_hwnd: int = 0
        self._archive_snoozed: bool = False
        self._shutting_down: bool = False

        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} v{APP_VERSION.rsplit('.', 1)[0]}")
        self.root.geometry("760x560")
        self.root.minsize(620, 440)

        icon_path = resource_path("resources/clipboard.ico")
        if icon_path.exists():
            try:
                self.root.iconbitmap(default=str(icon_path))
            except Exception:
                pass

        self._apply_style()
        self._build_ui()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close_button)

        # Hook WM_DROPFILES and WM_SHOW_EXISTING
        self.root.update_idletasks()
        try:
            enable_file_drop(
                self.root.winfo_id(),
                on_drop=lambda files: self.ui_queue.put(("drop_files", files)),
                on_show_existing=lambda: self.ui_queue.put(("tray_action", "open")),
            )
        except Exception:
            pass

        # Background services
        self.monitor = ClipboardMonitor(
            text_store=self.text_store,
            image_store=self.image_store,
            poll_interval_ms=self.settings.poll_interval_ms,
            mixed_content_mode=self.settings.mixed_content_mode,
            on_text_captured=lambda e: self.ui_queue.put(("text_captured", e)),
            on_image_captured=lambda e: self.ui_queue.put(("image_captured", e)),
        )
        self.monitor.start()

        self.hotkeys = GlobalHotkeyManager(
            on_hotkey=lambda name: self.ui_queue.put(("hotkey", name))
        )
        self.hotkeys.start(
            {
                "toggle": self.settings.hotkey_toggle,
                "paste_image": self.settings.hotkey_paste_image,
                "paste_text": self.settings.hotkey_paste_text,
            }
        )

        self.expander = LiveTextExpander(
            self.abbr_store,
            suppress_clipboard_cb=lambda txt: self.monitor.suppress_next(text=txt),
        )
        self.expander.start(enabled=self.settings.enable_live_expansion)

        self.tray = SystemTrayIcon(
            icon_path=icon_path,
            tooltip=f"{APP_NAME} ({self.settings.hotkey_toggle})",
            on_action=lambda act: self.ui_queue.put(("tray_action", act)),
        )
        self.tray.start()

        minimized = self.settings.start_minimized if start_minimized is None else start_minimized
        if minimized:
            self.root.withdraw()

        self.root.after(75, self._drain_queue)

    def _apply_style(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background="#F1F5F9")
        style.configure("TLabel", background="#F1F5F9", font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 9), padding=(8, 4))
        style.configure("TLabelframe", background="#F1F5F9")
        style.configure("TLabelframe.Label", background="#F1F5F9", font=("Segoe UI", 9, "bold"))
        style.configure("Treeview", font=("Segoe UI", 9), rowheight=24)

    def _build_ui(self) -> None:
        # Header
        header = ttk.Frame(self.root, padding=(10, 8, 10, 4))
        header.pack(fill=tk.X)
        ttk.Label(
            header,
            text=f"{APP_NAME} v{APP_VERSION.rsplit('.', 1)[0]}",
            font=("Segoe UI", 11, "bold"),
        ).pack(side=tk.LEFT)
        ttk.Button(header, text="About", command=self._open_about).pack(side=tk.RIGHT)
        ttk.Button(header, text="Preferences", command=self._open_preferences).pack(
            side=tk.RIGHT, padx=4
        )
        ttk.Button(header, text="Minimize to Tray", command=self.hide_window).pack(side=tk.RIGHT)

        # Notebook
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        self.text_tab = TextTab(
            self.notebook,
            text_store=self.text_store,
            abbr_store=self.abbr_store,
            on_copy_text=self.copy_text,
            on_paste_text=self.paste_text,
            on_export_backup=self._export_backup,
            on_import_backup=self._import_backup,
            live_expansion_enabled=self.settings.enable_live_expansion,
            on_toggle_live_expansion=self._toggle_live_expansion,
        )
        self.images_tab = ImagesTab(
            self.notebook,
            image_store=self.image_store,
            on_copy_image=self.copy_image,
            on_paste_image=self.paste_image,
            on_status=self.set_status,
        )
        self.notebook.add(self.text_tab, text="  Text  ")
        self.notebook.add(self.images_tab, text="  Images  ")

        # Footer status bar
        footer = ttk.Frame(self.root, padding=(10, 2, 10, 6))
        footer.pack(fill=tk.X)
        self.footer_var = tk.StringVar(
            value=f"Ready • Toggle: {self.settings.hotkey_toggle} • Paste Image: {self.settings.hotkey_paste_image}"
        )
        ttk.Label(footer, textvariable=self.footer_var, foreground="#475569").pack(side=tk.LEFT)

    def set_status(self, msg: str) -> None:
        self.footer_var.set(msg)

    def show_window(self) -> None:
        fg = get_foreground_window()
        if fg and fg != self.root.winfo_id():
            self._last_external_hwnd = fg
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_window(self) -> None:
        self.root.withdraw()

    def toggle_window(self) -> None:
        if self.root.state() == "withdrawn" or not self.root.winfo_viewable():
            self.show_window()
        else:
            self.hide_window()

    def _on_close_button(self) -> None:
        if self.settings.minimize_to_tray_on_close:
            self.hide_window()
        else:
            self.shutdown()

    def copy_text(self, text: str) -> None:
        self.monitor.suppress_next(text=text)
        if set_clipboard_text(text):
            self.set_status("Copied text to clipboard")

    def paste_text(self, text: str) -> None:
        self.monitor.suppress_next(text=text)
        if not set_clipboard_text(text):
            return
        target = self._last_external_hwnd
        self.hide_window()

        def _do_paste() -> None:
            time.sleep(0.08)
            if target:
                restore_foreground_window(target)
                time.sleep(0.05)
            send_ctrl_v()

        threading.Thread(target=_do_paste, daemon=True).start()
        self.set_status("Pasted text")

    def copy_image(self, entry: ImageEntry) -> None:
        path = self.image_store.resolve_path(entry)
        if not path.exists():
            return
        with Image.open(path) as img:
            img.load()
            self.monitor.suppress_next(image_hash=self.monitor._quick_image_hash(img))
            if set_clipboard_image(img):
                self.set_status(f"Copied image {path.name} to clipboard")

    def paste_image(self, entry: ImageEntry) -> None:
        path = self.image_store.resolve_path(entry)
        if not path.exists():
            return
        with Image.open(path) as img:
            img.load()
            self.monitor.suppress_next(image_hash=self.monitor._quick_image_hash(img))
            if not set_clipboard_image(img):
                return
        target = self._last_external_hwnd
        self.hide_window()

        def _do_paste() -> None:
            time.sleep(0.08)
            if target:
                restore_foreground_window(target)
                time.sleep(0.05)
            send_ctrl_v()

        threading.Thread(target=_do_paste, daemon=True).start()
        self.set_status(f"Pasted image {path.name}")

    def _toggle_live_expansion(self, enabled: bool) -> None:
        self.settings.enable_live_expansion = enabled
        self.settings.save(self.paths.settings_file)
        self.expander.set_enabled(enabled)

    def _open_preferences(self) -> None:
        PreferencesDialog(
            self.root,
            settings=self.settings,
            paths=self.paths,
            on_apply=self._apply_settings,
            on_export=self._export_backup,
            on_import=self._import_backup,
        )

    def _apply_settings(self, new_settings: Settings) -> None:
        new_settings.save(self.paths.settings_file)
        self.text_store.set_max_items(new_settings.max_text_items)
        self.image_store.update_config(
            new_settings.resolved_images_dir(self.paths),
            new_settings.monthly_subfolders,
            new_settings.max_image_dimension,
        )
        self.monitor.update_config(new_settings.poll_interval_ms, new_settings.mixed_content_mode)
        self.expander.set_enabled(new_settings.enable_live_expansion)
        self.text_tab.live_var.set(new_settings.enable_live_expansion)
        status = self.hotkeys.update_hotkeys(
            {
                "toggle": new_settings.hotkey_toggle,
                "paste_image": new_settings.hotkey_paste_image,
                "paste_text": new_settings.hotkey_paste_text,
            }
        )
        failed = [k for k, ok in status.items() if not ok]
        if failed:
            messagebox.showwarning(
                "Hotkey Warning",
                f"Could not register hotkey(s): {', '.join(failed)} (may be in use by another app).",
                parent=self.root,
            )
        self.images_tab.refresh()
        self.text_tab.refresh_history()
        self.set_status("Settings saved")

    def _open_about(self) -> None:
        AboutDialog(self.root, settings=self.settings, paths=self.paths)

    def _export_backup(self) -> None:
        dest = filedialog.asksaveasfilename(
            parent=self.root,
            defaultextension=".json",
            initialfile="clipboard_backup.json",
            filetypes=[("JSON Backup", "*.json")],
        )
        if dest:
            BackupManager.export_backup(Path(dest), self.text_store, self.abbr_store, self.settings)
            self.set_status(f"Exported backup to {Path(dest).name}")

    def _import_backup(self) -> None:
        src = filedialog.askopenfilename(
            parent=self.root,
            filetypes=[("JSON Backup", "*.json"), ("All Files", "*.*")],
        )
        if src:
            try:
                counts = BackupManager.import_backup(
                    Path(src), self.text_store, self.abbr_store, settings=None, merge=True
                )
                self.text_tab.refresh_history()
                self.text_tab.refresh_abbreviations()
                self.set_status(
                    f"Imported {counts['text_entries']} text items and {counts['abbreviations']} abbreviations"
                )
            except Exception as exc:
                messagebox.showerror("Import Failed", str(exc), parent=self.root)

    def _check_cleanup_prompt(self) -> None:
        thresh = self.settings.cleanup_threshold
        if thresh > 0 and not self._archive_snoozed and self.image_store.count() >= thresh:
            self._archive_snoozed = True
            ArchivePromptDialog(
                self.root,
                image_count=self.image_store.count(),
                on_archive=self.images_tab.archive_older,
                on_open_folder=lambda: open_in_explorer(self.image_store.images_dir),
                on_snooze=lambda: None,
            )

    def _drain_queue(self) -> None:
        if self._shutting_down:
            return
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "text_captured":
                    self.text_tab.refresh_history()
                    self.set_status("Captured text snippet")
                elif kind == "image_captured":
                    self.images_tab.refresh()
                    self.set_status("Saved clipboard image")
                    self._check_cleanup_prompt()
                elif kind == "drop_files":
                    imported = 0
                    for f in payload:  # type: ignore[attr-defined]
                        p = Path(f)
                        if p.suffix.lower() in _IMAGE_EXTS:
                            if self.image_store.import_image_file(p):
                                imported += 1
                    if imported:
                        self.images_tab.refresh()
                        self.notebook.select(self.images_tab)
                        self.set_status(f"Imported {imported} dropped image(s)")
                elif kind == "hotkey":
                    if payload == "toggle":
                        self.toggle_window()
                    elif payload == "paste_image":
                        latest_img = self.image_store.latest()
                        if latest_img:
                            self.paste_image(latest_img)
                    elif payload == "paste_text":
                        latest_txt = self.text_store.latest()
                        if latest_txt:
                            self.paste_text(latest_txt.text)
                elif kind == "tray_action":
                    if payload == "open":
                        self.show_window()
                    elif payload == "paste_text":
                        latest_txt = self.text_store.latest()
                        if latest_txt:
                            self.paste_text(latest_txt.text)
                    elif payload == "paste_image":
                        latest_img = self.image_store.latest()
                        if latest_img:
                            self.paste_image(latest_img)
                    elif payload == "clear":
                        if messagebox.askyesno("Clear History", "Clear all unpinned text history?", parent=self.root):
                            self.text_store.clear(include_pinned=False)
                            self.text_tab.refresh_history()
                    elif payload == "preferences":
                        self.show_window()
                        self._open_preferences()
                    elif payload == "about":
                        self.show_window()
                        self._open_about()
                    elif payload == "exit":
                        self.shutdown()
                        return
        except queue.Empty:
            pass
        self.root.after(75, self._drain_queue)

    def run(self) -> None:
        self.root.mainloop()

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self.monitor.stop()
        self.hotkeys.stop()
        self.expander.stop()
        self.tray.stop()
        try:
            self.root.destroy()
        except Exception:
            pass
