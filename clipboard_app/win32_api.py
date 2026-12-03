"""Native Win32 APIs via ctypes (64-bit safe) for clipboard, SendInput, DPI, and drag-drop."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import io
import os
import struct
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageGrab

# 64-bit safe types
LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
HANDLE = ctypes.c_void_p
HGLOBAL = ctypes.c_void_p
HWND = ctypes.c_void_p
HMENU = ctypes.c_void_p
HICON = ctypes.c_void_p
ULONG_PTR = ctypes.c_size_t

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

# Clipboard formats
CF_TEXT = 1
CF_BITMAP = 2
CF_DIB = 8
CF_UNICODETEXT = 13
CF_HDROP = 15
CF_DIBV5 = 17

GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040

# Input constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2
KEYEVENTF_KEYUP = 0x0002

VK_BACK = 0x08
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_V = 0x56

WM_DROPFILES = 0x0233
GWLP_WNDPROC = -4

# --- Structs for SendInput (sizeof(INPUT) == 40 on 64-bit Windows) ---
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wt.DWORD),
        ("wParamL", wt.WORD),
        ("wParamH", wt.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("type", wt.DWORD),
        ("u", _INPUTUNION),
    ]


class DROPFILES(ctypes.Structure):
    _fields_ = [
        ("pFiles", wt.DWORD),
        ("pt", wt.POINT),
        ("fNC", wt.BOOL),
        ("fWide", wt.BOOL),
    ]


# --- Function prototypes ---
user32.OpenClipboard.argtypes = [HWND]
user32.OpenClipboard.restype = wt.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wt.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wt.BOOL
user32.GetClipboardData.argtypes = [wt.UINT]
user32.GetClipboardData.restype = HANDLE
user32.SetClipboardData.argtypes = [wt.UINT, HANDLE]
user32.SetClipboardData.restype = HANDLE
user32.IsClipboardFormatAvailable.argtypes = [wt.UINT]
user32.IsClipboardFormatAvailable.restype = wt.BOOL
user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wt.DWORD

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = HWND
user32.SetForegroundWindow.argtypes = [HWND]
user32.SetForegroundWindow.restype = wt.BOOL
user32.IsWindow.argtypes = [HWND]
user32.IsWindow.restype = wt.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT
user32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
user32.RegisterWindowMessageW.restype = wt.UINT
user32.PostMessageW.argtypes = [HWND, wt.UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = wt.BOOL

kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = HGLOBAL
kernel32.GlobalLock.argtypes = [HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [HGLOBAL]
kernel32.GlobalUnlock.restype = wt.BOOL
kernel32.GlobalSize.argtypes = [HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalFree.argtypes = [HGLOBAL]
kernel32.GlobalFree.restype = HGLOBAL
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = HANDLE
kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = wt.BOOL
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wt.DWORD

shell32.DragAcceptFiles.argtypes = [HWND, wt.BOOL]
shell32.DragAcceptFiles.restype = None
shell32.DragQueryFileW.argtypes = [HANDLE, wt.UINT, wt.LPWSTR, wt.UINT]
shell32.DragQueryFileW.restype = wt.UINT
shell32.DragFinish.argtypes = [HANDLE]
shell32.DragFinish.restype = None

WM_SHOW_EXISTING = user32.RegisterWindowMessageW("ClipboardManagerShowWindow")

# Keep references to WNDPROC callbacks so GC does not collect them
_WNDPROC_TYPE = ctypes.WINFUNCTYPE(LRESULT, HWND, wt.UINT, WPARAM, LPARAM)
_ACTIVE_WNDPROCS: dict[int, tuple[_WNDPROC_TYPE, int]] = {}

if ctypes.sizeof(ctypes.c_void_p) == 8:
    user32.SetWindowLongPtrW.argtypes = [HWND, ctypes.c_int, ctypes.c_void_p]
    user32.SetWindowLongPtrW.restype = ctypes.c_void_p
    user32.CallWindowProcW.argtypes = [ctypes.c_void_p, HWND, wt.UINT, WPARAM, LPARAM]
    user32.CallWindowProcW.restype = LRESULT
    _set_wndproc = user32.SetWindowLongPtrW
else:
    user32.SetWindowLongW.argtypes = [HWND, ctypes.c_int, ctypes.c_void_p]
    user32.SetWindowLongW.restype = ctypes.c_void_p
    user32.CallWindowProcW.argtypes = [ctypes.c_void_p, HWND, wt.UINT, WPARAM, LPARAM]
    user32.CallWindowProcW.restype = LRESULT
    _set_wndproc = user32.SetWindowLongW


def enable_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness on Windows."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wt.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


class SingleInstanceGuard:
    """Ensure only one instance of Clipboard Manager runs per user session."""

    ERROR_ALREADY_EXISTS = 183

    def __init__(self, mutex_name: str = r"Local\ClipboardManagerSingleInstanceMutex") -> None:
        self.mutex_name = mutex_name
        self._handle: Optional[int] = None

    def acquire(self) -> bool:
        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        if not handle:
            return True
        if kernel32.GetLastError() == self.ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle:
            kernel32.CloseHandle(self._handle)
            self._handle = None

    @staticmethod
    def notify_existing_instance() -> None:
        HWND_BROADCAST = ctypes.c_void_p(0xFFFF)
        user32.PostMessageW(HWND_BROADCAST, WM_SHOW_EXISTING, 0, 0)


def get_clipboard_sequence_number() -> int:
    return int(user32.GetClipboardSequenceNumber())


def _open_clipboard_retry(attempts: int = 5, delay: float = 0.02) -> bool:
    for _ in range(attempts):
        if user32.OpenClipboard(None):
            return True
        time.sleep(delay)
    return False


def _decode_dib_to_image(dib_bytes: bytes) -> Optional[Image.Image]:
    if len(dib_bytes) < 40:
        return None
    bi_size = struct.unpack_from("<I", dib_bytes, 0)[0]
    if bi_size < 12 or bi_size > len(dib_bytes):
        return None

    bit_count = 0
    compression = 0
    clr_used = 0
    if bi_size >= 40:
        bit_count = struct.unpack_from("<H", dib_bytes, 14)[0]
        compression = struct.unpack_from("<I", dib_bytes, 16)[0]
        clr_used = struct.unpack_from("<I", dib_bytes, 32)[0]

    palette_entries = clr_used
    if palette_entries == 0 and bit_count in (1, 4, 8):
        palette_entries = 1 << bit_count
    bitfields_bytes = 12 if (bi_size == 40 and compression == 3) else 0
    pixel_offset = 14 + bi_size + bitfields_bytes + (palette_entries * 4)

    file_size = 14 + len(dib_bytes)
    bmp_header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, pixel_offset)
    try:
        with Image.open(io.BytesIO(bmp_header + dib_bytes)) as img:
            img.load()
            return img.copy()
    except Exception:
        return None


def read_clipboard_snapshot() -> tuple[Optional[str], Optional[Image.Image]]:
    """Read text and/or image currently on the Windows clipboard."""
    text: Optional[str] = None
    image: Optional[Image.Image] = None
    need_bitmap_fallback = False

    if not _open_clipboard_retry():
        return None, None

    try:
        if user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            h = user32.GetClipboardData(CF_UNICODETEXT)
            if h:
                ptr = kernel32.GlobalLock(h)
                if ptr:
                    try:
                        text = ctypes.wstring_at(ptr)
                    finally:
                        kernel32.GlobalUnlock(h)
        elif user32.IsClipboardFormatAvailable(CF_TEXT):
            h = user32.GetClipboardData(CF_TEXT)
            if h:
                ptr = kernel32.GlobalLock(h)
                if ptr:
                    try:
                        raw = ctypes.string_at(ptr)
                        text = raw.decode("mbcs", errors="replace")
                    finally:
                        kernel32.GlobalUnlock(h)

        for fmt in (CF_DIB, CF_DIBV5):
            if user32.IsClipboardFormatAvailable(fmt):
                h = user32.GetClipboardData(fmt)
                if h:
                    size = kernel32.GlobalSize(h)
                    ptr = kernel32.GlobalLock(h)
                    if ptr and size > 0:
                        try:
                            dib_bytes = ctypes.string_at(ptr, size)
                        finally:
                            kernel32.GlobalUnlock(h)
                        image = _decode_dib_to_image(dib_bytes)
                        if image is not None:
                            break

        if image is None and user32.IsClipboardFormatAvailable(CF_BITMAP):
            need_bitmap_fallback = True
    finally:
        user32.CloseClipboard()

    if need_bitmap_fallback:
        try:
            grabbed = ImageGrab.grabclipboard()
            if isinstance(grabbed, Image.Image):
                grabbed.load()
                image = grabbed
        except Exception:
            pass

    return text, image


def _alloc_and_copy(data: bytes) -> Optional[int]:
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data))
    if not h:
        return None
    ptr = kernel32.GlobalLock(h)
    if not ptr:
        kernel32.GlobalFree(h)
        return None
    ctypes.memmove(ptr, data, len(data))
    kernel32.GlobalUnlock(h)
    return h


def set_clipboard_text(text: str) -> bool:
    """Copy Unicode text to the Windows clipboard."""
    encoded = (text + "\0").encode("utf-16-le")
    h = _alloc_and_copy(encoded)
    if not h:
        return False
    if not _open_clipboard_retry():
        kernel32.GlobalFree(h)
        return False
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, h):
            kernel32.GlobalFree(h)
            return False
        return True
    finally:
        user32.CloseClipboard()


def set_clipboard_image(pil_image: Image.Image) -> bool:
    """Copy a Pillow image to the Windows clipboard as CF_DIB."""
    img = pil_image
    if img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[3])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format="BMP")
    dib_bytes = buf.getvalue()[14:]  # Strip 14-byte BITMAPFILEHEADER
    h = _alloc_and_copy(dib_bytes)
    if not h:
        return False
    if not _open_clipboard_retry():
        kernel32.GlobalFree(h)
        return False
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_DIB, h):
            kernel32.GlobalFree(h)
            return False
        return True
    finally:
        user32.CloseClipboard()


def set_clipboard_files(paths: list[Path]) -> bool:
    """Copy file paths to the Windows clipboard as CF_HDROP."""
    if not paths:
        return False
    df = DROPFILES()
    df.pFiles = ctypes.sizeof(DROPFILES)
    df.fNC = False
    df.fWide = True
    joined = "\0".join(str(Path(p).resolve()) for p in paths) + "\0\0"
    payload = bytes(df) + joined.encode("utf-16-le")
    h = _alloc_and_copy(payload)
    if not h:
        return False
    if not _open_clipboard_retry():
        kernel32.GlobalFree(h)
        return False
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_HDROP, h):
            kernel32.GlobalFree(h)
            return False
        return True
    finally:
        user32.CloseClipboard()


def get_foreground_window() -> int:
    hwnd = user32.GetForegroundWindow()
    return int(hwnd) if hwnd else 0


def restore_foreground_window(hwnd: int) -> bool:
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    return bool(user32.SetForegroundWindow(hwnd))


def _key_input(vk: int, key_up: bool = False) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki.wVk = vk
    inp.ki.dwFlags = KEYEVENTF_KEYUP if key_up else 0
    return inp


def send_ctrl_v() -> bool:
    """Release held modifiers and send Ctrl+V via SendInput."""
    inputs: list[INPUT] = []
    for mod_vk in (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN):
        if user32.GetAsyncKeyState(mod_vk) & 0x8000:
            inputs.append(_key_input(mod_vk, key_up=True))

    inputs.extend(
        [
            _key_input(VK_CONTROL, key_up=False),
            _key_input(VK_V, key_up=False),
            _key_input(VK_V, key_up=True),
            _key_input(VK_CONTROL, key_up=True),
        ]
    )
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    return sent == len(inputs)


def send_backspaces(count: int) -> bool:
    """Send `count` Backspace keystrokes via SendInput."""
    if count <= 0:
        return True
    inputs: list[INPUT] = []
    for _ in range(count):
        inputs.append(_key_input(VK_BACK, key_up=False))
        inputs.append(_key_input(VK_BACK, key_up=True))
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    return sent == len(inputs)


def enable_file_drop(
    hwnd: int,
    on_drop: Callable[[list[str]], None],
    on_show_existing: Optional[Callable[[], None]] = None,
) -> None:
    """Enable WM_DROPFILES and WM_SHOW_EXISTING handling on a Tk window."""
    if not hwnd:
        return
    shell32.DragAcceptFiles(hwnd, True)

    orig_wndproc_holder: list[int] = [0]

    def _wndproc(h: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_DROPFILES:
            hdrop = wparam
            count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
            files: list[str] = []
            for i in range(count):
                length = shell32.DragQueryFileW(hdrop, i, None, 0)
                buf = ctypes.create_unicode_buffer(length + 1)
                shell32.DragQueryFileW(hdrop, i, buf, length + 1)
                files.append(buf.value)
            shell32.DragFinish(hdrop)
            if files:
                on_drop(files)
            return 0
        if msg == WM_SHOW_EXISTING and on_show_existing is not None:
            on_show_existing()
            return 0
        return user32.CallWindowProcW(orig_wndproc_holder[0], h, msg, wparam, lparam)

    cb = _WNDPROC_TYPE(_wndproc)
    orig = _set_wndproc(hwnd, GWLP_WNDPROC, cb)
    orig_wndproc_holder[0] = orig
    _ACTIVE_WNDPROCS[hwnd] = (cb, orig)


def open_in_explorer(path: Path) -> None:
    """Open a folder or select a file in Windows Explorer."""
    path = Path(path)
    if path.is_file():
        subprocess.Popen(["explorer", f"/select,{path}"])
    elif path.exists():
        os.startfile(str(path))
