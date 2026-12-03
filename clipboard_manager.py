"""Entry point for Clipboard Manager + Image Saver."""

from __future__ import annotations

import argparse
import ctypes
import sys
import tempfile
from pathlib import Path

from clipboard_app import APP_NAME, APP_VERSION


def _run_self_test() -> int:
    from clipboard_app.config import AppPaths, Settings
    from clipboard_app.hotkeys import parse_hotkey
    from clipboard_app.storage import AbbreviationStore, ImageStore, TextHistoryStore
    from clipboard_app.win32_api import INPUT

    assert ctypes.sizeof(INPUT) in (28, 40), f"Unexpected INPUT size: {ctypes.sizeof(INPUT)}"
    assert parse_hotkey("Win+Shift+V")[1] == ord("V")
    with tempfile.TemporaryDirectory() as tmp:
        p = AppPaths(portable=True, base_dir=Path(tmp))
        s = Settings()
        p.ensure_dirs(s.resolved_images_dir(p))
        ts = TextHistoryStore(p.text_history_file)
        ts.add("self-test")
        AbbreviationStore(p.abbreviations_file)
        ImageStore(p.image_index_file, s.resolved_images_dir(p))
    print("SELF_TEST_OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ClipboardManager", description=APP_NAME)
    parser.add_argument("--portable", action="store_true", help="Store data alongside executable")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to system tray")
    parser.add_argument("--install", action="store_true", help="Open built-in Windows Setup Wizard")
    parser.add_argument("--uninstall", action="store_true", help="Uninstall Clipboard Manager")
    parser.add_argument("--no-installer", action="store_true", help="Skip first-run setup prompt")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    parser.add_argument("--self-test", action="store_true", help="Run internal self-test and exit")
    args = parser.parse_args(argv)

    if args.version:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if args.self_test:
        return _run_self_test()

    if args.uninstall:
        from clipboard_app.installer import DEFAULT_INSTALL_DIR, run_uninstall_wizard

        target_dir = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else DEFAULT_INSTALL_DIR
        )
        run_uninstall_wizard(target_dir)
        return 0

    if args.install:
        from clipboard_app.installer import run_install_wizard

        exe = Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__).resolve()
        action = run_install_wizard(exe)
        if action in ("installed", "cancelled"):
            return 0

    if getattr(sys, "frozen", False) and not args.portable and not args.no_installer:
        from clipboard_app.config import is_portable_mode
        from clipboard_app.installer import is_installed_copy, run_install_wizard

        exe = Path(sys.executable)
        if not is_portable_mode(argv) and not is_installed_copy(exe):
            action = run_install_wizard(exe)
            if action in ("installed", "cancelled"):
                return 0

    from clipboard_app.win32_api import SingleInstanceGuard

    guard = SingleInstanceGuard()
    if not guard.acquire():
        SingleInstanceGuard.notify_existing_instance()
        return 0

    try:
        from clipboard_app.ui.main_window import ClipboardManagerApp

        app = ClipboardManagerApp(
            portable=True if args.portable else None,
            start_minimized=True if args.minimized else None,
        )
        app.run()
    finally:
        guard.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
