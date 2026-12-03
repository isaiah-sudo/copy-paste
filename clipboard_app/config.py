"""Configuration, paths, atomic JSON persistence, and settings."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


def resource_path(relative_path: str) -> Path:
    """Resolve bundled resource path in both dev and PyInstaller frozen modes."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path


def get_app_base_dir() -> Path:
    """Return directory containing the executable (frozen) or project root (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def is_portable_mode(argv: list[str] | None = None) -> bool:
    """Detect portable mode via --portable flag or portable.flag/portable.txt."""
    args = sys.argv[1:] if argv is None else argv
    if "--portable" in args:
        return True
    base = get_app_base_dir()
    return (base / "portable.flag").exists() or (base / "portable.txt").exists()


class AppPaths:
    """Resolves application data and image storage directories."""

    def __init__(self, portable: bool | None = None, base_dir: Path | None = None) -> None:
        self.portable = is_portable_mode() if portable is None else portable
        self.base_dir = Path(base_dir) if base_dir is not None else get_app_base_dir()

        if self.portable:
            self.data_dir = self.base_dir / "data"
            self.default_images_dir = self.data_dir / "ClipboardImages"
        else:
            appdata = os.environ.get("APPDATA")
            root = Path(appdata) if appdata else Path.home()
            self.data_dir = root / "ClipboardManager"
            docs = Path.home() / "Documents"
            self.default_images_dir = (
                docs / "ClipboardImages" if docs.exists() else Path.home() / "ClipboardImages"
            )

        self.settings_file = self.data_dir / "settings.json"
        self.text_history_file = self.data_dir / "text_history.json"
        self.abbreviations_file = self.data_dir / "abbreviations.json"
        self.image_index_file = self.data_dir / "image_index.json"

    def ensure_dirs(self, images_dir: Path | None = None) -> None:
        """Create data and image directories if they do not exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        target_images = images_dir if images_dir is not None else self.default_images_dir
        target_images.mkdir(parents=True, exist_ok=True)


def atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON atomically with .tmp + fsync + .bak backup."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    bak_path = path.with_suffix(path.suffix + ".bak")

    payload = json.dumps(data, indent=2, ensure_ascii=False)
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())

    if path.exists():
        try:
            shutil.copy2(path, bak_path)
        except OSError:
            pass

    os.replace(tmp_path, path)


def safe_read_json(path: Path, default: Any) -> Any:
    """Read JSON from primary path, falling back to .bak on corruption."""
    path = Path(path)
    bak_path = path.with_suffix(path.suffix + ".bak")
    for candidate in (path, bak_path):
        if candidate.exists():
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                continue
    return default


@dataclass
class Settings:
    """User-configurable application settings."""

    poll_interval_ms: int = 500
    max_text_items: int = 200
    images_dir: str = ""
    monthly_subfolders: bool = False
    cleanup_threshold: int = 50
    max_image_dimension: int = 0
    mixed_content_mode: str = "both"  # "both", "image", "text"
    clear_on_startup: bool = False
    start_minimized: bool = False
    minimize_to_tray_on_close: bool = True
    enable_live_expansion: bool = True
    hotkey_toggle: str = "Win+Shift+V"
    hotkey_paste_image: str = "Ctrl+Shift+V"
    hotkey_paste_text: str = "Ctrl+Shift+T"
    update_check_url: str = ""

    def resolved_images_dir(self, paths: AppPaths) -> Path:
        """Return configured images directory or default."""
        if self.images_dir.strip():
            return Path(self.images_dir.strip())
        return paths.default_images_dir

    @classmethod
    def load(cls, path: Path) -> "Settings":
        """Load settings from JSON file, preserving defaults for missing keys."""
        raw = safe_read_json(path, {})
        if not isinstance(raw, dict):
            return cls()
        defaults = asdict(cls())
        filtered = {k: v for k, v in raw.items() if k in defaults}
        return cls(**filtered)

    def save(self, path: Path) -> None:
        """Persist settings atomically."""
        atomic_write_json(path, asdict(self))
