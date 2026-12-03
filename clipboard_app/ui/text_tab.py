"""Text History tab + Abbreviation Editor."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Optional

from clipboard_app.storage import AbbreviationStore, TextEntry, TextHistoryStore
from clipboard_app.ui.dialogs import AbbreviationDialog


class TextTab(ttk.Frame):
    """Tab displaying searchable text clipboard history and abbreviation editor."""

    def __init__(
        self,
        parent: tk.Misc,
        text_store: TextHistoryStore,
        abbr_store: AbbreviationStore,
        on_copy_text: Callable[[str], None],
        on_paste_text: Callable[[str], None],
        on_export_backup: Callable[[], None],
        on_import_backup: Callable[[], None],
        live_expansion_enabled: bool,
        on_toggle_live_expansion: Callable[[bool], None],
    ) -> None:
        super().__init__(parent, padding=8)
        self.text_store = text_store
        self.abbr_store = abbr_store
        self.on_copy_text = on_copy_text
        self.on_paste_text = on_paste_text
        self.on_toggle_live_expansion = on_toggle_live_expansion
        self._entry_map: dict[str, TextEntry] = {}

        # Top toolbar
        top = ttk.Frame(self)
        top.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(top, text="Search:").pack(side=tk.LEFT)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh_history())
        search_entry = ttk.Entry(top, textvariable=self.search_var, width=28)
        search_entry.pack(side=tk.LEFT, padx=(4, 4), fill=tk.X, expand=True)
        ttk.Button(top, text="Clear", width=6, command=lambda: self.search_var.set("")).pack(side=tk.LEFT, padx=(0, 8))

        self.count_var = tk.StringVar(value="0 items")
        ttk.Label(top, textvariable=self.count_var).pack(side=tk.RIGHT)

        # Action bar
        actions = ttk.Frame(self)
        actions.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(actions, text="Copy", command=self._copy_selected).pack(side=tk.LEFT)
        ttk.Button(actions, text="Paste", command=self._paste_selected).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="Pin / Unpin", command=self._pin_selected).pack(side=tk.LEFT)
        ttk.Button(actions, text="Delete", command=self._delete_selected).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text="Import JSON", command=on_import_backup).pack(side=tk.RIGHT)
        ttk.Button(actions, text="Export JSON", command=on_export_backup).pack(side=tk.RIGHT, padx=(0, 4))

        # PanedWindow: History (top) + Abbreviation Editor (bottom)
        paned = ttk.PanedWindow(self, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True)

        # History Pane
        hist_frame = ttk.Frame(paned)
        paned.add(hist_frame, weight=3)

        cols = ("pin", "snippet", "copied")
        self.tree = ttk.Treeview(hist_frame, columns=cols, show="headings", selectmode="browse", height=10)
        self.tree.heading("pin", text="Pin")
        self.tree.heading("snippet", text="Snippet")
        self.tree.heading("copied", text="Copied")
        self.tree.column("pin", width=42, anchor=tk.CENTER, stretch=False)
        self.tree.column("snippet", width=420, anchor=tk.W, stretch=True)
        self.tree.column("copied", width=135, anchor=tk.W, stretch=False)

        vsb = ttk.Scrollbar(hist_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        vsb.grid(row=0, column=1, sticky=tk.NS)

        self.preview = tk.Text(hist_frame, height=4, wrap=tk.WORD, state=tk.DISABLED, font=("Segoe UI", 9))
        self.preview.grid(row=1, column=0, columnspan=2, sticky=tk.EW, pady=(6, 0))
        hist_frame.rowconfigure(0, weight=1)
        hist_frame.columnconfigure(0, weight=1)

        self.tree.bind("<<TreeviewSelect>>", lambda _: self._update_preview())
        self.tree.bind("<Double-1>", lambda _: self._paste_selected())
        self.tree.bind("<Button-3>", self._show_context_menu)

        self._ctx_menu = tk.Menu(self, tearoff=0)
        self._ctx_menu.add_command(label="Copy", command=self._copy_selected)
        self._ctx_menu.add_command(label="Paste to Previous App", command=self._paste_selected)
        self._ctx_menu.add_command(label="Pin / Unpin", command=self._pin_selected)
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="Delete", command=self._delete_selected)

        # Abbreviation Editor Pane
        abbr_frame = ttk.LabelFrame(paned, text="Text Expansion Abbreviations (e.g. addr → full address)", padding=6)
        paned.add(abbr_frame, weight=2)

        abbr_top = ttk.Frame(abbr_frame)
        abbr_top.pack(fill=tk.X, pady=(0, 4))
        self.live_var = tk.BooleanVar(value=live_expansion_enabled)
        ttk.Checkbutton(
            abbr_top,
            text="Enable live text expansion",
            variable=self.live_var,
            command=lambda: self.on_toggle_live_expansion(self.live_var.get()),
        ).pack(side=tk.LEFT)
        ttk.Button(abbr_top, text="Paste", command=self._paste_abbr).pack(side=tk.RIGHT)
        ttk.Button(abbr_top, text="Copy", command=self._copy_abbr).pack(side=tk.RIGHT, padx=4)
        ttk.Button(abbr_top, text="Delete", command=self._delete_abbr).pack(side=tk.RIGHT)
        ttk.Button(abbr_top, text="Edit", command=self._edit_abbr).pack(side=tk.RIGHT, padx=4)
        ttk.Button(abbr_top, text="Add", command=self._add_abbr).pack(side=tk.RIGHT)

        self.abbr_tree = ttk.Treeview(abbr_frame, columns=("trigger", "expansion"), show="headings", selectmode="browse", height=5)
        self.abbr_tree.heading("trigger", text="Trigger")
        self.abbr_tree.heading("expansion", text="Expansion")
        self.abbr_tree.column("trigger", width=120, anchor=tk.W, stretch=False)
        self.abbr_tree.column("expansion", width=440, anchor=tk.W, stretch=True)
        abbr_vsb = ttk.Scrollbar(abbr_frame, orient=tk.VERTICAL, command=self.abbr_tree.yview)
        self.abbr_tree.configure(yscrollcommand=abbr_vsb.set)
        self.abbr_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        abbr_vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.refresh_history()
        self.refresh_abbreviations()

    def refresh_history(self) -> None:
        selected = self._selected_id()
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self._entry_map.clear()

        entries = self.text_store.search(self.search_var.get())
        for e in entries:
            self._entry_map[e.id] = e
            one_line = " ".join(e.text.splitlines())
            if len(one_line) > 120:
                one_line = one_line[:117] + "..."
            pin_mark = "★" if e.pinned else ""
            ts = e.timestamp.replace("T", " ")[:16]
            self.tree.insert("", tk.END, iid=e.id, values=(pin_mark, one_line, ts))

        total, pinned = self.text_store.counts()
        self.count_var.set(f"{total} items ({pinned} pinned)")
        if selected and selected in self._entry_map:
            self.tree.selection_set(selected)
        self._update_preview()

    def refresh_abbreviations(self) -> None:
        for iid in self.abbr_tree.get_children():
            self.abbr_tree.delete(iid)
        for trig, exp in self.abbr_store.all_sorted():
            one_line = " ".join(exp.splitlines())
            self.abbr_tree.insert("", tk.END, iid=trig, values=(trig, one_line))

    def _selected_id(self) -> Optional[str]:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _selected_entry(self) -> Optional[TextEntry]:
        eid = self._selected_id()
        return self._entry_map.get(eid) if eid else None

    def _update_preview(self) -> None:
        entry = self._selected_entry()
        self.preview.configure(state=tk.NORMAL)
        self.preview.delete("1.0", tk.END)
        if entry:
            self.preview.insert("1.0", entry.text)
        self.preview.configure(state=tk.DISABLED)

    def _show_context_menu(self, event: tk.Event) -> None:
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.selection_set(row)
            self._ctx_menu.tk_popup(event.x_root, event.y_root)

    def _copy_selected(self) -> None:
        entry = self._selected_entry()
        if entry:
            self.on_copy_text(entry.text)

    def _paste_selected(self) -> None:
        entry = self._selected_entry()
        if entry:
            self.on_paste_text(entry.text)

    def _pin_selected(self) -> None:
        entry = self._selected_entry()
        if entry:
            self.text_store.toggle_pin(entry.id)
            self.refresh_history()

    def _delete_selected(self) -> None:
        entry = self._selected_entry()
        if entry:
            self.text_store.delete(entry.id)
            self.refresh_history()

    def _add_abbr(self) -> None:
        def _save(trig: str, exp: str) -> None:
            self.abbr_store.set(trig, exp)
            self.refresh_abbreviations()

        AbbreviationDialog(self, on_save=_save)

    def _edit_abbr(self) -> None:
        sel = self.abbr_tree.selection()
        if not sel:
            return
        old_trig = sel[0]
        old_exp = self.abbr_store.get(old_trig) or ""

        def _save(trig: str, exp: str) -> None:
            if trig != old_trig:
                self.abbr_store.delete(old_trig)
            self.abbr_store.set(trig, exp)
            self.refresh_abbreviations()

        AbbreviationDialog(self, trigger=old_trig, expansion=old_exp, on_save=_save)

    def _delete_abbr(self) -> None:
        sel = self.abbr_tree.selection()
        if sel:
            self.abbr_store.delete(sel[0])
            self.refresh_abbreviations()

    def _copy_abbr(self) -> None:
        sel = self.abbr_tree.selection()
        if sel:
            exp = self.abbr_store.get(sel[0])
            if exp:
                self.on_copy_text(exp)

    def _paste_abbr(self) -> None:
        sel = self.abbr_tree.selection()
        if sel:
            exp = self.abbr_store.get(sel[0])
            if exp:
                self.on_paste_text(exp)
