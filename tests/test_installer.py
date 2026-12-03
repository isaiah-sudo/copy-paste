"""Tests for the built-in Windows installer/uninstaller."""

import tempfile
import unittest
from pathlib import Path

from clipboard_app.installer import install_app, is_installed_copy, uninstall_app


class TestBuiltInInstaller(unittest.TestCase):
    def test_install_and_uninstall_sandboxed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "ClipboardManager.exe"
            src.write_bytes(b"MZ_FAKE_EXE")

            inst_dir = root / "InstalledApp"
            sm_dir = root / "StartMenu"
            desk_dir = root / "Desktop"

            self.assertFalse(is_installed_copy(src, inst_dir))
            target = install_app(
                source_exe=src,
                install_dir=inst_dir,
                create_start_menu=True,
                create_desktop=True,
                start_with_windows=False,
                start_menu_dir=sm_dir,
                desktop_dir=desk_dir,
                skip_registry=True,
            )
            self.assertTrue(target.exists())
            self.assertTrue(is_installed_copy(target, inst_dir))
            self.assertTrue((sm_dir / "Clipboard Manager.lnk").exists())
            self.assertTrue((desk_dir / "Clipboard Manager.lnk").exists())

            uninstall_app(
                install_dir=inst_dir,
                remove_data=False,
                start_menu_dir=sm_dir,
                desktop_dir=desk_dir,
                skip_registry=True,
                schedule_self_delete=False,
            )
            self.assertFalse(inst_dir.exists())
            self.assertFalse((sm_dir / "Clipboard Manager.lnk").exists())
            self.assertFalse((desk_dir / "Clipboard Manager.lnk").exists())


if __name__ == "__main__":
    unittest.main()
