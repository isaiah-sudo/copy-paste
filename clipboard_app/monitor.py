"""Clipboard polling monitor with sequence-number optimization and self-suppression."""

from __future__ import annotations

import hashlib
import io
import threading
import time
from typing import Callable, Optional

from PIL import Image

from clipboard_app.storage import ImageEntry, ImageStore, TextEntry, TextHistoryStore
from clipboard_app.win32_api import get_clipboard_sequence_number, read_clipboard_snapshot


class ClipboardMonitor:
    """Polls Windows clipboard for text and image changes."""

    def __init__(
        self,
        text_store: TextHistoryStore,
        image_store: ImageStore,
        poll_interval_ms: int = 500,
        mixed_content_mode: str = "both",
        on_text_captured: Optional[Callable[[TextEntry], None]] = None,
        on_image_captured: Optional[Callable[[ImageEntry], None]] = None,
    ) -> None:
        self.text_store = text_store
        self.image_store = image_store
        self.poll_interval_ms = max(100, poll_interval_ms)
        self.mixed_content_mode = mixed_content_mode
        self.on_text_captured = on_text_captured
        self.on_image_captured = on_image_captured

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_seq: int = get_clipboard_sequence_number()
        self._lock = threading.Lock()
        self._suppressed_text: Optional[str] = None
        self._suppressed_image_hash: Optional[str] = None
        self._suppress_until: float = 0.0

    def update_config(self, poll_interval_ms: int, mixed_content_mode: str) -> None:
        self.poll_interval_ms = max(100, poll_interval_ms)
        self.mixed_content_mode = mixed_content_mode

    def suppress_next(
        self,
        text: Optional[str] = None,
        image_hash: Optional[str] = None,
        duration_sec: float = 2.0,
    ) -> None:
        with self._lock:
            self._suppressed_text = text
            self._suppressed_image_hash = image_hash
            self._suppress_until = time.monotonic() + duration_sec

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._last_seq = get_clipboard_sequence_number()
        self._thread = threading.Thread(target=self._run, name="ClipboardMonitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                seq = get_clipboard_sequence_number()
                if seq != self._last_seq:
                    self._last_seq = seq
                    self.capture_now()
            except Exception:
                pass
            self._stop_event.wait(self.poll_interval_ms / 1000.0)

    def capture_now(self) -> None:
        """Read current clipboard snapshot and store new text/image if applicable."""
        text, image = read_clipboard_snapshot()
        if text is None and image is None:
            return

        if text is not None and image is not None:
            if self.mixed_content_mode == "image":
                text = None
            elif self.mixed_content_mode == "text":
                image = None

        now = time.monotonic()
        with self._lock:
            suppressed_active = now <= self._suppress_until
            supp_text = self._suppressed_text if suppressed_active else None
            supp_hash = self._suppressed_image_hash if suppressed_active else None

        if text is not None and text != "":
            if supp_text is not None and text == supp_text:
                with self._lock:
                    self._suppressed_text = None
            else:
                entry = self.text_store.add(text)
                if entry and self.on_text_captured:
                    self.on_text_captured(entry)

        if image is not None:
            img_hash = self._quick_image_hash(image)
            if supp_hash is not None and img_hash == supp_hash:
                with self._lock:
                    self._suppressed_image_hash = None
            else:
                entry = self.image_store.save_image(image)
                if entry and self.on_image_captured:
                    self.on_image_captured(entry)

    @staticmethod
    def _quick_image_hash(img: Image.Image) -> str:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="BMP")
        return hashlib.sha256(buf.getvalue()).hexdigest()
