"""PyInstaller build script for ClipboardManager.exe."""

from __future__ import annotations

import argparse
import shutil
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


def _find_iscc() -> Path | None:
    on_path = shutil.which("iscc") or shutil.which("ISCC")
    if on_path:
        return Path(on_path)
    for candidate in (
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ):
        if candidate.exists():
            return candidate
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Build ClipboardManager.exe")
    parser.add_argument(
        "--installer",
        action="store_true",
        help="Also compile Inno Setup installer if ISCC.exe is installed",
    )
    args = parser.parse_args()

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

    if args.installer:
        iscc = _find_iscc()
        iss_path = ROOT / "installer" / "ClipboardManager.iss"
        if iscc is None:
            print(
                "Inno Setup 6 (ISCC.exe) not found. "
                "Use installer\\Install_ClipboardManager.bat for zero-dependency installation."
            )
        else:
            print(f"Compiling installer with {iscc}...")
            inst_res = subprocess.run([str(iscc), str(iss_path)], cwd=ROOT)
            if inst_res.returncode != 0:
                return inst_res.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
