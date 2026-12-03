"""Win32 clipboard round-trip and headless GUI smoke tests."""

import ctypes
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from clipboard_app.ui.main_window import ClipboardManagerApp
from clipboard_app.win32_api import (
    INPUT,
    read_clipboard_snapshot,
    set_clipboard_image,
    set_clipboard_text,
)


class TestWin32Clipboard(unittest.TestCase):
    def test_sendinput_struct_size(self) -> None:
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(INPUT), expected)

    def test_clipboard_text_and_image_roundtrip(self) -> None:
        orig_text, _ = read_clipboard_snapshot()
        try:
            sample = "ClipboardManager Test ✓ 🚀"
            self.assertTrue(set_clipboard_text(sample))
            got_text, _ = read_clipboard_snapshot()
            self.assertEqual(got_text, sample)

            img = Image.new("RGB", (16, 12), (12, 134, 210))
            self.assertTrue(set_clipboard_image(img))
            _, got_img = read_clipboard_snapshot()
            self.assertIsNotNone(got_img)
            self.assertEqual(got_img.size, (16, 12))  # type: ignore[union-attr]
        finally:
            if orig_text is not None:
                set_clipboard_text(orig_text)

    def test_gui_headless_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = ClipboardManagerApp(portable=True, start_minimized=True)
            try:
                self.assertEqual(app.notebook.index("end"), 2)
                app.root.update_idletasks()
            finally:
                app.shutdown()


if __name__ == "__main__":
    unittest.main()
