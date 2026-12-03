"""Tests for hotkey parsing and ClipboardMonitor."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from clipboard_app.hotkeys import MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, MOD_WIN, parse_hotkey
from clipboard_app.monitor import ClipboardMonitor
from clipboard_app.storage import ImageStore, TextHistoryStore


class TestMonitorAndHotkeys(unittest.TestCase):
    def test_parse_hotkey(self) -> None:
        mods, vk = parse_hotkey("Win+Shift+V")
        self.assertEqual(mods, MOD_WIN | MOD_SHIFT | MOD_NOREPEAT)
        self.assertEqual(vk, ord("V"))

        mods2, vk2 = parse_hotkey("Ctrl+Shift+T")
        self.assertEqual(mods2, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT)
        self.assertEqual(vk2, ord("T"))

        with self.assertRaises(ValueError):
            parse_hotkey("V")
        with self.assertRaises(ValueError):
            parse_hotkey("Ctrl+InvalidKeyName")

    def test_monitor_capture_suppression_and_mixed_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ts = TextHistoryStore(Path(tmp) / "t.json")
            ims = ImageStore(Path(tmp) / "i.json", Path(tmp) / "imgs")
            mon = ClipboardMonitor(ts, ims, mixed_content_mode="image")

            img = Image.new("RGB", (20, 20), (10, 20, 30))
            with patch("clipboard_app.monitor.read_clipboard_snapshot", return_value=("hello", img)):
                mon.capture_now()
            self.assertEqual(ts.counts()[0], 0)  # mixed_content_mode="image"
            self.assertEqual(ims.count(), 1)

            # Empty clipboard -> no crash, no entry
            with patch("clipboard_app.monitor.read_clipboard_snapshot", return_value=(None, None)):
                mon.capture_now()
            self.assertEqual(ts.counts()[0], 0)
            self.assertEqual(ims.count(), 1)

            # Self-suppression
            mon.suppress_next(text="suppressed")
            with patch("clipboard_app.monitor.read_clipboard_snapshot", return_value=("suppressed", None)):
                mon.capture_now()
            self.assertEqual(ts.counts()[0], 0)


if __name__ == "__main__":
    unittest.main()
