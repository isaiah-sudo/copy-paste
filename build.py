"""PyInstaller build script for ClipboardManager.exe."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from clipboard_app.icon_gen import generate_icon

ROOT = Path(__file__).resolve().parent
ICON_PATH = ROOT / "resources" / "clipboard.ico"

EXCLUDES = [
    "numpy",
    "scipy",
    "matplotlib",
    "pandas",
    "sklearn",
    "pygame",
    "panda3d",
    "ursina",
    "fastapi",
    "uvicorn",
    "pydantic",
    "httpx",
    "requests",
    "gevent",
    "bottle",
    "Eel",
    "Jinja2",
    "fonttools",
    "kiwisolver",
    "contourpy",
    "cycler",
    "joblib",
    "pyparsing",
    "setuptools",
    "pip",
    "pytest",
    "unittest",
    "pydoc",
    "tkinter.test",
    "test",
    "ensurepip",
    "venv",
]


def main() -> int:
    if not ICON_PATH.exists():
        generate_icon(ICON_PATH)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--name",
        "ClipboardManager",
        f"--icon={ICON_PATH}",
        "--add-data",
        f"{ROOT / 'resources'};resources",
    ]
    for mod in EXCLUDES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ROOT / "clipboard_manager.py"))

    print("Running PyInstaller...")
    res = subprocess.run(cmd, cwd=ROOT)
    if res.returncode != 0:
        return res.returncode

    exe_path = ROOT / "dist" / "ClipboardManager.exe"
    if exe_path.exists():
        size_mb = exe_path.stat().st_size / (1024 * 1024)
        print(f"Built: {exe_path} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
