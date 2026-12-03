"""Global hotkeys (RegisterHotKey) and live text expansion (WH_KEYBOARD_LL)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
import time
from typing import Callable, Optional

from clipboard_app.storage import AbbreviationStore
from clipboard_app.win32_api import (
    LPARAM,
    LRESULT,
    WPARAM,
    kernel32,
    read_clipboard_snapshot,
    send_backspaces,
    send_ctrl_v,
    set_clipboard_text,
    user32,
)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_USER = 0x0400
WM_RELOAD_HOTKEYS = WM_USER + 10

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
LLKHF_INJECTED = 0x00000010

_MOD_MAP = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "windows": MOD_WIN,
    "super": MOD_WIN,
}

_SPECIAL_VK = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "insert": 0x2D,
    "ins": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
}

user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.RegisterHotKey.restype = wt.BOOL
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wt.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.GetMessageW.restype = wt.BOOL
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, WPARAM, LPARAM]
user32.PostThreadMessageW.restype = wt.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wt.DWORD


def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """Parse hotkey string like 'Win+Shift+V' into (modifiers, vk_code)."""
    parts = [p.strip() for p in hotkey_str.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"Hotkey '{hotkey_str}' must include at least one modifier and a key.")

    mods = 0
    key_part: Optional[str] = None
    for part in parts:
        low = part.lower()
        if low in _MOD_MAP:
            mods |= _MOD_MAP[low]
        elif key_part is None:
            key_part = part
        else:
            raise ValueError(f"Invalid hotkey '{hotkey_str}': multiple non-modifier keys.")

    if mods == 0 or key_part is None:
        raise ValueError(f"Invalid hotkey '{hotkey_str}'.")

    low_key = key_part.lower()
    if low_key in _SPECIAL_VK:
        vk = _SPECIAL_VK[low_key]
    elif len(key_part) == 1 and key_part.isalnum():
        vk = ord(key_part.upper())
    elif low_key.startswith("f") and low_key[1:].isdigit():
        fn = int(low_key[1:])
        if 1 <= fn <= 24:
            vk = 0x6F + fn
        else:
            raise ValueError(f"Unsupported function key '{key_part}'.")
    else:
        raise ValueError(f"Unsupported key '{key_part}' in '{hotkey_str}'.")

    return mods | MOD_NOREPEAT, vk


class GlobalHotkeyManager:
    """Manages global Windows hotkeys on a dedicated GetMessageW thread."""

    def __init__(self, on_hotkey: Callable[[str], None]) -> None:
        self.on_hotkey = on_hotkey
        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._hotkeys: dict[str, str] = {}
        self._id_to_name: dict[int, str] = {}
        self._status: dict[str, bool] = {}

    def start(self, hotkeys: dict[str, str]) -> dict[str, bool]:
        with self._lock:
            self._hotkeys = dict(hotkeys)
        if not self._thread or not self._thread.is_alive():
            self._ready.clear()
            self._thread = threading.Thread(target=self._run, name="HotkeyThread", daemon=True)
            self._thread.start()
            self._ready.wait(timeout=2.0)
        else:
            self.update_hotkeys(hotkeys)
        with self._lock:
            return dict(self._status)

    def update_hotkeys(self, hotkeys: dict[str, str]) -> dict[str, bool]:
        with self._lock:
            self._hotkeys = dict(hotkeys)
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_RELOAD_HOTKEYS, 0, 0)
            time.sleep(0.08)
        with self._lock:
            return dict(self._status)

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _register_all(self) -> None:
        for hk_id in list(self._id_to_name.keys()):
            user32.UnregisterHotKey(None, hk_id)
        self._id_to_name.clear()

        status: dict[str, bool] = {}
        with self._lock:
            items = list(self._hotkeys.items())

        for idx, (name, combo) in enumerate(items, start=1):
            if not combo.strip():
                status[name] = False
                continue
            try:
                mods, vk = parse_hotkey(combo)
                ok = bool(user32.RegisterHotKey(None, idx, mods, vk))
                status[name] = ok
                if ok:
                    self._id_to_name[idx] = name
            except ValueError:
                status[name] = False

        with self._lock:
            self._status = status

    def _run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        msg = wt.MSG()
        # Force message queue creation
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self._register_all()
        self._ready.set()

        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                name = self._id_to_name.get(int(msg.wParam))
                if name:
                    try:
                        self.on_hotkey(name)
                    except Exception:
                        pass
            elif msg.message == WM_RELOAD_HOTKEYS:
                self._register_all()

        for hk_id in list(self._id_to_name.keys()):
            user32.UnregisterHotKey(None, hk_id)
        self._id_to_name.clear()


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD),
        ("scanCode", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


_HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, ctypes.c_void_p, wt.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wt.BOOL
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, WPARAM, LPARAM]
user32.CallNextHookEx.restype = LRESULT


class LiveTextExpander:
    """Lightweight WH_KEYBOARD_LL text expander for configured abbreviations."""

    def __init__(
        self,
        abbr_store: AbbreviationStore,
        suppress_clipboard_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.abbr_store = abbr_store
        self.suppress_clipboard_cb = suppress_clipboard_cb
        self._enabled = True
        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._hook: Optional[int] = None
        self._buffer: str = ""
        self._hook_ref: Optional[_HOOKPROC] = None

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled:
            self._buffer = ""

    def start(self, enabled: bool = True) -> None:
        self._enabled = enabled
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="TextExpander", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _expand_async(self, trigger: str, expansion: str) -> None:
        time.sleep(0.03)
        prev_text, _ = read_clipboard_snapshot()
        if self.suppress_clipboard_cb:
            self.suppress_clipboard_cb(expansion)
        send_backspaces(len(trigger) + 1)
        time.sleep(0.02)
        if set_clipboard_text(expansion):
            send_ctrl_v()
            if prev_text is not None:
                time.sleep(0.15)
                if self.suppress_clipboard_cb:
                    self.suppress_clipboard_cb(prev_text)
                set_clipboard_text(prev_text)

    def _run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())

        def _proc(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0 and self._enabled and w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & LLKHF_INJECTED):
                    vk = int(kb.vkCode)
                    ctrl_down = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
                    alt_down = bool(user32.GetAsyncKeyState(0x12) & 0x8000)
                    win_down = bool(
                        (user32.GetAsyncKeyState(0x5B) & 0x8000)
                        or (user32.GetAsyncKeyState(0x5C) & 0x8000)
                    )
                    if ctrl_down or alt_down or win_down:
                        self._buffer = ""
                    elif vk == 0x08:  # Backspace
                        self._buffer = self._buffer[:-1]
                    elif vk in (0x20, 0x09, 0x0D):  # Space, Tab, Enter
                        match = self.abbr_store.match_suffix(self._buffer)
                        self._buffer = ""
                        if match:
                            trigger, expansion = match
                            threading.Thread(
                                target=self._expand_async,
                                args=(trigger, expansion),
                                daemon=True,
                            ).start()
                    elif 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
                        shift = bool(user32.GetAsyncKeyState(0x10) & 0x8000)
                        ch = chr(vk)
                        if 0x41 <= vk <= 0x5A and not shift:
                            ch = ch.lower()
                        self._buffer = (self._buffer + ch)[-32:]
                    elif vk in (0xBD, 0xBE):  # '-' or '.'
                        self._buffer = (self._buffer + ("-" if vk == 0xBD else "."))[-32:]
                    elif vk in (0x1B, 0x25, 0x26, 0x27, 0x28):  # Esc / Arrows
                        self._buffer = ""
            return user32.CallNextHookEx(self._hook, n_code, w_param, l_param)

        self._hook_ref = _HOOKPROC(_proc)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_ref, None, 0)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
