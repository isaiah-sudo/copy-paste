"""Images tab with responsive thumbnail grid, search, context menu, and ZIP archiving."""

from __future__ import annotations

import shutil
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Callable, Optional

from PIL import Image, ImageTk

from clipboard_app.storage import ImageEntry, ImageStore
from clipboard_app.win32_api import open_in_explorer, set_clipboard_files


class ImagesTab(ttk.Frame):
    """Tab displaying saved clipboard images in a responsive thumbnail grid."""

    THUMB_W = 160
    THUMB_H = 120

    def __init__(
        self,
        parent: tk.Misc,
        image_store: ImageStore,
        on_copy_image: Callable[[ImageEntry], None],
        on_paste_image: Callable[[ImageEntry], None],
        on_status: Callable[[str], None],
    ) -> None:
        super().__init__(parent, padding=8)
        self.image_store = image_store
        self.on_copy_image = on_copy_image
        self.on_paste_image = on_paste_image
        self.on_status = on_status

        self._thumb_cache: dict[tuple[str, float], ImageTk.PhotoImage] = {}
        self._card_frames: dict[str, tk.Frame] = {}
        self._selected_id: Optional[str] = None
        self._last_cols: int = 0

        # Top bar
        top = ttk.Frame(self)
        top.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(top, text="Search:").pack(side=tk.LEFT)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh())
        ttk.Entry(top, textvariable=self.search_var, width=26).pack(
            side=tk.LEFT, padx=(4, 4), fill=tk.X, expand=True
        )
        ttk.Button(top, text="Clear", width=6, command=lambda: self.search_var.set("")).pack(
            side=tk.LEFT, padx=(0, 8)
        )

        ttk.Button(top, text="Import Image", command=self._import_image).pack(side=tk.LEFT)
        ttk.Button(top, text="Archive to ZIP", command=self.archive_older).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Open Folder", command=self._open_images_folder).pack(side=tk.LEFT)
        ttk.Button(top, text="Clear All", command=self._clear_all).pack(side=tk.LEFT, padx=(4, 0))

        # Scrollable canvas
        container = ttk.Frame(self)
        container.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(container, highlightthickness=0, background="#F8FAFC")
        vsb = ttk.Scrollbar(container, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vsb.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.grid_frame = ttk.Frame(self.canvas)
        self._canvas_win = self.canvas.create_window((0, 0), window=self.grid_frame, anchor=tk.NW)

        self.grid_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel, add="+")

        # Bottom status bar
        bottom = ttk.Frame(self)
        bottom.pack(fill=tk.X, pady=(6, 0))
        self.status_var = tk.StringVar(value="0 images saved")
        ttk.Label(bottom, textvariable=self.status_var).pack(side=tk.LEFT)
        ttk.Label(
            bottom,
            text="Tip: Drag & drop image files here to save",
            foreground="#64748B",
        ).pack(side=tk.RIGHT)

        # Context menu
        self._ctx_entry: Optional[ImageEntry] = None
        self._ctx_menu = tk.Menu(self, tearoff=0)
        self._ctx_menu.add_command(label="Copy Image", command=lambda: self._ctx_entry and self.on_copy_image(self._ctx_entry))
        self._ctx_menu.add_command(label="Paste to Active App", command=lambda: self._ctx_entry and self.on_paste_image(self._ctx_entry))
        self._ctx_menu.add_command(label="Copy File (Explorer/Upload)", command=self._copy_file)
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="Save As...", command=self._save_as)
        self._ctx_menu.add_command(label="Open Folder", command=self._open_selected_folder)
        self._ctx_menu.add_command(label="Edit Label...", command=self._edit_label)
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="Delete", command=self._delete_selected)

        self.refresh()

    def _on_mousewheel(self, event: tk.Event) -> None:
        if self.winfo_ismapped():
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self._canvas_win, width=event.width)
        cols = max(1, event.width // (self.THUMB_W + 24))
        if cols != self._last_cols:
            self._last_cols = cols
            self.refresh()

    def _get_thumb(self, entry: ImageEntry) -> Optional[ImageTk.PhotoImage]:
        path = self.image_store.resolve_path(entry)
        if not path.exists():
            return None
        mtime = path.stat().st_mtime
        key = (entry.id, mtime)
        if key in self._thumb_cache:
            return self._thumb_cache[key]
        try:
            with Image.open(path) as img:
                img.thumbnail((self.THUMB_W, self.THUMB_H), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(img.copy())
                self._thumb_cache[key] = photo
                return photo
        except Exception:
            return None

    def refresh(self) -> None:
        for child in self.grid_frame.winfo_children():
            child.destroy()
        self._card_frames.clear()

        entries = self.image_store.search(self.search_var.get())
        width = max(self.canvas.winfo_width(), 500)
        cols = max(1, width // (self.THUMB_W + 24))
        self._last_cols = cols

        for idx, entry in enumerate(entries):
            r, c = divmod(idx, cols)
            is_sel = entry.id == self._selected_id
            card = tk.Frame(
                self.grid_frame,
                bd=2,
                relief=tk.SOLID if is_sel else tk.GROOVE,
                bg="#DBEAFE" if is_sel else "#FFFFFF",
                padx=6,
                pady=6,
            )
            card.grid(row=r, column=c, padx=6, pady=6, sticky=tk.NSEW)
            self._card_frames[entry.id] = card

            photo = self._get_thumb(entry)
            if photo is not None:
                img_lbl = tk.Label(card, image=photo, bg=card["bg"], width=self.THUMB_W, height=self.THUMB_H)
                img_lbl.image = photo
            else:
                img_lbl = tk.Label(card, text="(Missing)", bg=card["bg"], width=20, height=7)
            img_lbl.pack()

            caption = entry.label.strip() or Path(entry.filename).name
            if len(caption) > 22:
                caption = caption[:19] + "..."
            meta = f"{entry.width}x{entry.height} • {entry.size_bytes // 1024} KB"
            lbl1 = tk.Label(card, text=caption, bg=card["bg"], font=("Segoe UI", 8, "bold"))
            lbl1.pack(pady=(4, 0))
            lbl2 = tk.Label(card, text=meta, bg=card["bg"], fg="#64748B", font=("Segoe UI", 8))
            lbl2.pack()

            for w in (card, img_lbl, lbl1, lbl2):
                w.bind("<Button-1>", lambda e, ent=entry: self._select(ent.id))
                w.bind("<Double-1>", lambda e, ent=entry: self.on_paste_image(ent))
                w.bind("<Button-3>", lambda e, ent=entry: self._show_context_menu(e, ent))

        total_mb = self.image_store.total_size_bytes() / (1024 * 1024)
        self.status_var.set(f"{self.image_store.count()} images saved ({total_mb:.2f} MB)")

    def _select(self, entry_id: str) -> None:
        self._selected_id = entry_id
        for eid, card in self._card_frames.items():
            sel = eid == entry_id
            card.configure(relief=tk.SOLID if sel else tk.GROOVE, bg="#DBEAFE" if sel else "#FFFFFF")
            for child in card.winfo_children():
                child.configure(bg=card["bg"])

    def _show_context_menu(self, event: tk.Event, entry: ImageEntry) -> None:
        self._select(entry.id)
        self._ctx_entry = entry
        self._ctx_menu.tk_popup(event.x_root, event.y_root)

    def _copy_file(self) -> None:
        if not self._ctx_entry:
            return
        p = self.image_store.resolve_path(self._ctx_entry)
        if p.exists() and set_clipboard_files([p]):
            self.on_status(f"Copied file: {p.name}")

    def _save_as(self) -> None:
        if not self._ctx_entry:
            return
        src = self.image_store.resolve_path(self._ctx_entry)
        if not src.exists():
            return
        dest = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".png",
            initialfile=src.name,
            filetypes=[("PNG Image", "*.png"), ("All Files", "*.*")],
        )
        if dest:
            shutil.copy2(src, dest)
            self.on_status(f"Saved image to {Path(dest).name}")

    def _open_selected_folder(self) -> None:
        if self._ctx_entry:
            p = self.image_store.resolve_path(self._ctx_entry)
            open_in_explorer(p if p.exists() else self.image_store.images_dir)

    def _open_images_folder(self) -> None:
        open_in_explorer(self.image_store.images_dir)

    def _edit_label(self) -> None:
        if not self._ctx_entry:
            return
        new_label = simpledialog.askstring(
            "Edit Label",
            "Enter a label for this image:",
            initialvalue=self._ctx_entry.label,
            parent=self,
        )
        if new_label is not None:
            self.image_store.rename_label(self._ctx_entry.id, new_label)
            self.refresh()

    def _delete_selected(self) -> None:
        if not self._ctx_entry:
            return
        if messagebox.askyesno("Delete Image", "Delete this saved image from disk?", parent=self):
            self.image_store.delete(self._ctx_entry.id, delete_file=True)
            self.refresh()

    def _import_image(self) -> None:
        files = filedialog.askopenfilenames(
            parent=self,
            title="Import Image(s)",
            filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.bmp;*.gif;*.webp"), ("All Files", "*.*")],
        )
        count = 0
        for f in files:
            if self.image_store.import_image_file(Path(f)):
                count += 1
        if count:
            self.refresh()
            self.on_status(f"Imported {count} image(s)")

    def _clear_all(self) -> None:
        if self.image_store.count() == 0:
            return
        if messagebox.askyesno("Clear All Images", "Delete all saved clipboard images from disk?", parent=self):
            for e in list(self.image_store.search("")):
                self.image_store.delete(e.id, delete_file=True)
            self.refresh()
            self.on_status("Cleared all saved images")

    def archive_older(self) -> None:
        if self.image_store.count() <= 1:
            messagebox.showinfo("Archive", "Not enough images to archive.", parent=self)
            return
        default_name = f"ClipboardImages_Archive_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
        dest = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".zip",
            initialdir=str(self.image_store.images_dir),
            initialfile=default_name,
            filetypes=[("ZIP Archive", "*.zip")],
        )
        if dest:
            count, zp = self.image_store.archive_to_zip(Path(dest), keep_recent=10)
            self.refresh()
            self.on_status(f"Archived {count} older image(s) to {zp.name}")
