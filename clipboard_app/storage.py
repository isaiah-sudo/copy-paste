"""Data persistence stores for text history, abbreviations, images, and backups."""

from __future__ import annotations

import hashlib
import io
import os
import threading
import uuid
import zipfile
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from PIL import Image

from clipboard_app.config import Settings, atomic_write_json, safe_read_json


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class TextEntry:
    id: str
    text: str
    timestamp: str
    pinned: bool = False


class TextHistoryStore:
    """Thread-safe persistent store for copied text snippets."""

    def __init__(self, file_path: Path, max_items: int = 200) -> None:
        self.file_path = Path(file_path)
        self.max_items = max(1, max_items)
        self._lock = threading.RLock()
        self._entries: list[TextEntry] = []
        self.load()

    def load(self) -> None:
        with self._lock:
            raw = safe_read_json(self.file_path, [])
            entries: list[TextEntry] = []
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict) and isinstance(item.get("text"), str):
                        entries.append(
                            TextEntry(
                                id=str(item.get("id") or uuid.uuid4().hex[:12]),
                                text=item["text"],
                                timestamp=str(item.get("timestamp") or _now_iso()),
                                pinned=bool(item.get("pinned", False)),
                            )
                        )
            self._entries = entries

    def save(self) -> None:
        with self._lock:
            atomic_write_json(self.file_path, [asdict(e) for e in self._entries])

    def set_max_items(self, max_items: int) -> None:
        with self._lock:
            self.max_items = max(1, max_items)
            self._enforce_limit()
            self.save()

    def _enforce_limit(self) -> None:
        unpinned = [e for e in self._entries if not e.pinned]
        if len(unpinned) > self.max_items:
            keep_ids = {e.id for e in unpinned[: self.max_items]}
            self._entries = [e for e in self._entries if e.pinned or e.id in keep_ids]

    def add(self, text: str) -> Optional[TextEntry]:
        if not text:
            return None
        with self._lock:
            existing_idx = next(
                (i for i, e in enumerate(self._entries) if e.text == text), None
            )
            if existing_idx is not None:
                entry = self._entries.pop(existing_idx)
                entry.timestamp = _now_iso()
            else:
                entry = TextEntry(
                    id=uuid.uuid4().hex[:12],
                    text=text,
                    timestamp=_now_iso(),
                    pinned=False,
                )
            self._entries.insert(0, entry)
            self._enforce_limit()
            self.save()
            return entry

    def toggle_pin(self, entry_id: str) -> Optional[bool]:
        with self._lock:
            for e in self._entries:
                if e.id == entry_id:
                    e.pinned = not e.pinned
                    self.save()
                    return e.pinned
            return None

    def delete(self, entry_id: str) -> bool:
        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if e.id != entry_id]
            if len(self._entries) != before:
                self.save()
                return True
            return False

    def clear(self, include_pinned: bool = False) -> int:
        with self._lock:
            before = len(self._entries)
            if include_pinned:
                self._entries = []
            else:
                self._entries = [e for e in self._entries if e.pinned]
            removed = before - len(self._entries)
            if removed > 0:
                self.save()
            return removed

    def search(self, query: str = "") -> list[TextEntry]:
        with self._lock:
            q = query.strip().lower()
            items = [e for e in self._entries if not q or q in e.text.lower()]
            pinned = [e for e in items if e.pinned]
            unpinned = [e for e in items if not e.pinned]
            return pinned + unpinned

    def latest(self) -> Optional[TextEntry]:
        with self._lock:
            return self._entries[0] if self._entries else None

    def counts(self) -> tuple[int, int]:
        with self._lock:
            total = len(self._entries)
            pinned = sum(1 for e in self._entries if e.pinned)
            return total, pinned


class AbbreviationStore:
    """Thread-safe store for text-expansion abbreviations."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = Path(file_path)
        self._lock = threading.RLock()
        self._abbrs: dict[str, str] = {}
        self.load()

    def load(self) -> None:
        with self._lock:
            raw = safe_read_json(self.file_path, {})
            if isinstance(raw, dict):
                self._abbrs = {
                    str(k): str(v) for k, v in raw.items() if isinstance(k, str) and k.strip()
                }
            else:
                self._abbrs = {}

    def save(self) -> None:
        with self._lock:
            atomic_write_json(self.file_path, self._abbrs)

    def set(self, trigger: str, expansion: str) -> None:
        trigger = trigger.strip()
        if not trigger:
            raise ValueError("Trigger cannot be empty.")
        with self._lock:
            self._abbrs[trigger] = expansion
            self.save()

    def delete(self, trigger: str) -> bool:
        with self._lock:
            if trigger in self._abbrs:
                del self._abbrs[trigger]
                self.save()
                return True
            return False

    def get(self, trigger: str) -> Optional[str]:
        with self._lock:
            return self._abbrs.get(trigger)

    def all_sorted(self) -> list[tuple[str, str]]:
        with self._lock:
            return sorted(self._abbrs.items(), key=lambda kv: kv[0].lower())

    def match_suffix(self, buffer: str) -> Optional[tuple[str, str]]:
        """Return longest (trigger, expansion) matching buffer end at a word boundary."""
        if not buffer:
            return None
        with self._lock:
            best: Optional[tuple[str, str]] = None
            for trigger, expansion in self._abbrs.items():
                if buffer.endswith(trigger):
                    prefix_len = len(buffer) - len(trigger)
                    if prefix_len == 0 or not buffer[prefix_len - 1].isalnum():
                        if best is None or len(trigger) > len(best[0]):
                            best = (trigger, expansion)
            return best


@dataclass
class ImageEntry:
    id: str
    filename: str
    timestamp: str
    width: int
    height: int
    size_bytes: int
    sha256: str
    label: str = ""


class ImageStore:
    """Thread-safe persistent store for saved clipboard images."""

    def __init__(
        self,
        index_file: Path,
        images_dir: Path,
        monthly_subfolders: bool = False,
        max_dimension: int = 0,
    ) -> None:
        self.index_file = Path(index_file)
        self.images_dir = Path(images_dir)
        self.monthly_subfolders = monthly_subfolders
        self.max_dimension = max(0, max_dimension)
        self._lock = threading.RLock()
        self._entries: list[ImageEntry] = []
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.load()

    def update_config(
        self, images_dir: Path, monthly_subfolders: bool, max_dimension: int
    ) -> None:
        with self._lock:
            self.images_dir = Path(images_dir)
            self.images_dir.mkdir(parents=True, exist_ok=True)
            self.monthly_subfolders = monthly_subfolders
            self.max_dimension = max(0, max_dimension)

    def load(self) -> None:
        with self._lock:
            raw = safe_read_json(self.index_file, [])
            entries: list[ImageEntry] = []
            if isinstance(raw, list):
                for item in raw:
                    if isinstance(item, dict) and item.get("filename"):
                        entries.append(
                            ImageEntry(
                                id=str(item.get("id") or uuid.uuid4().hex[:12]),
                                filename=str(item["filename"]),
                                timestamp=str(item.get("timestamp") or _now_iso()),
                                width=int(item.get("width", 0)),
                                height=int(item.get("height", 0)),
                                size_bytes=int(item.get("size_bytes", 0)),
                                sha256=str(item.get("sha256", "")),
                                label=str(item.get("label", "")),
                            )
                        )
            self._entries = entries

    def save(self) -> None:
        with self._lock:
            atomic_write_json(self.index_file, [asdict(e) for e in self._entries])

    def resolve_path(self, entry: ImageEntry) -> Path:
        return self.images_dir / entry.filename

    def save_image(self, pil_image: Image.Image, label: str = "") -> ImageEntry:
        with self._lock:
            img = pil_image.copy()
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")

            if self.max_dimension > 0:
                w, h = img.size
                if max(w, h) > self.max_dimension:
                    img.thumbnail((self.max_dimension, self.max_dimension), Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            png_bytes = buf.getvalue()
            digest = hashlib.sha256(png_bytes).hexdigest()

            # Deduplicate if identical image already exists on disk
            for i, existing in enumerate(self._entries):
                if existing.sha256 == digest and self.resolve_path(existing).exists():
                    entry = self._entries.pop(i)
                    entry.timestamp = _now_iso()
                    self._entries.insert(0, entry)
                    self.save()
                    return entry

            now = datetime.now()
            rel_name = f"{now.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}.png"
            if self.monthly_subfolders:
                rel_path = Path(now.strftime("%Y-%m")) / rel_name
            else:
                rel_path = Path(rel_name)

            dest_path = self.images_dir / rel_path
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = dest_path.with_suffix(".png.tmp")
            with open(tmp_path, "wb") as f:
                f.write(png_bytes)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, dest_path)

            entry = ImageEntry(
                id=uuid.uuid4().hex[:12],
                filename=rel_path.as_posix(),
                timestamp=_now_iso(),
                width=img.width,
                height=img.height,
                size_bytes=len(png_bytes),
                sha256=digest,
                label=label,
            )
            self._entries.insert(0, entry)
            self.save()
            return entry

    def import_image_file(self, file_path: Path) -> Optional[ImageEntry]:
        path = Path(file_path)
        if not path.is_file():
            return None
        with Image.open(path) as img:
            img.load()
            return self.save_image(img, label=path.stem)

    def delete(self, entry_id: str, delete_file: bool = True) -> bool:
        with self._lock:
            for i, e in enumerate(self._entries):
                if e.id == entry_id:
                    self._entries.pop(i)
                    if delete_file:
                        p = self.resolve_path(e)
                        if p.exists():
                            try:
                                p.unlink()
                            except OSError:
                                pass
                    self.save()
                    return True
            return False

    def rename_label(self, entry_id: str, label: str) -> bool:
        with self._lock:
            for e in self._entries:
                if e.id == entry_id:
                    e.label = label.strip()
                    self.save()
                    return True
            return False

    def search(self, query: str = "") -> list[ImageEntry]:
        with self._lock:
            q = query.strip().lower()
            if not q:
                return list(self._entries)
            return [
                e
                for e in self._entries
                if q in e.filename.lower()
                or q in e.label.lower()
                or q in e.timestamp.lower()
                or q in f"{e.width}x{e.height}"
            ]

    def prune_missing(self) -> int:
        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if self.resolve_path(e).exists()]
            removed = before - len(self._entries)
            if removed > 0:
                self.save()
            return removed

    def latest(self) -> Optional[ImageEntry]:
        with self._lock:
            for e in self._entries:
                if self.resolve_path(e).exists():
                    return e
            return None

    def count(self) -> int:
        with self._lock:
            return len(self._entries)

    def total_size_bytes(self) -> int:
        with self._lock:
            return sum(e.size_bytes for e in self._entries)

    def archive_to_zip(self, zip_path: Path, keep_recent: int = 10) -> tuple[int, Path]:
        with self._lock:
            zip_path = Path(zip_path)
            zip_path.parent.mkdir(parents=True, exist_ok=True)
            to_keep = self._entries[:keep_recent] if keep_recent > 0 else []
            to_archive = self._entries[keep_recent:] if keep_recent > 0 else list(self._entries)

            archived_count = 0
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for entry in to_archive:
                    p = self.resolve_path(entry)
                    if p.exists():
                        zf.write(p, arcname=entry.filename)
                        try:
                            p.unlink()
                        except OSError:
                            pass
                        archived_count += 1

            self._entries = to_keep
            self.save()
            return archived_count, zip_path


class BackupManager:
    """Export and import JSON backups of text history, abbreviations, and settings."""

    @staticmethod
    def export_backup(
        dest_path: Path,
        text_store: TextHistoryStore,
        abbr_store: AbbreviationStore,
        settings: Settings,
    ) -> None:
        payload = {
            "version": 1,
            "exported_at": _now_iso(),
            "text_history": [asdict(e) for e in text_store.search("")],
            "abbreviations": dict(abbr_store.all_sorted()),
            "settings": asdict(settings),
        }
        atomic_write_json(Path(dest_path), payload)

    @staticmethod
    def import_backup(
        src_path: Path,
        text_store: TextHistoryStore,
        abbr_store: AbbreviationStore,
        settings: Optional[Settings] = None,
        merge: bool = True,
    ) -> dict[str, int]:
        raw = safe_read_json(Path(src_path), None)
        if not isinstance(raw, dict):
            raise ValueError("Invalid backup JSON file.")

        imported_texts = 0
        imported_abbrs = 0

        if not merge:
            text_store.clear(include_pinned=True)

        text_items = raw.get("text_history", [])
        if isinstance(text_items, list):
            # Insert in reverse so newest ends up at top
            for item in reversed(text_items):
                if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"]:
                    entry = text_store.add(item["text"])
                    if entry and item.get("pinned") and not entry.pinned:
                        text_store.toggle_pin(entry.id)
                    imported_texts += 1

        abbrs = raw.get("abbreviations", {})
        if isinstance(abbrs, dict):
            for k, v in abbrs.items():
                if isinstance(k, str) and k.strip() and isinstance(v, str):
                    abbr_store.set(k, v)
                    imported_abbrs += 1

        if settings is not None and isinstance(raw.get("settings"), dict):
            valid_keys = asdict(settings).keys()
            for k, v in raw["settings"].items():
                if k in valid_keys:
                    setattr(settings, k, v)

        return {"text_entries": imported_texts, "abbreviations": imported_abbrs}
