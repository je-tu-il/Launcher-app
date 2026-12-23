# -*- coding: utf-8 -*-
"""
Robust Win32 Global Hotkey & Foreground Window Activation Manager.

Solves Windows 10/11 Win+Space reliability issues:
- Replaces pynput's stateful modifier tracker (which desyncs on UAC, Start Menu,
  or Win+Space language switcher) with a native Win32 WH_KEYBOARD_LL hook
  checked directly against GetAsyncKeyState.
- Suppresses both Space keydown/keyup (preventing Windows Input Switcher) and
  injects a harmless mask key (0xE8) so releasing Win never pops Start Menu.
- Falls back to RegisterHotKey when Win modifier is not used.
- Uses AttachThreadInput + AllowSetForegroundWindow so SetForegroundWindow
  succeeds reliably from background pythonw.exe without requiring two presses.
"""
import ctypes
from ctypes import wintypes
import threading
import time
from PyQt6.QtCore import QObject, pyqtSignal

# Win32 Constants
WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

LLKHF_INJECTED = 0x00000010

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_SPACE = 0x20
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_MASK = 0xE8  # Unassigned VK used to mask Win key-up from Start Menu

SW_SHOW = 5
SW_RESTORE = 9
ASFW_ANY = 0xFFFFFFFF

SPECIAL_VK_MAP = {
    "space": 0x20,
    "espace": 0x20,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "page_up": 0x21,
    "page_down": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "caps_lock": 0x14,
}
for _i in range(1, 25):
    SPECIAL_VK_MAP[f"f{_i}"] = 0x6F + _i


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(wintypes.LPARAM, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

# Explicit 64-bit Win32 signatures to prevent pointer truncation
_user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL
_user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
_user32.CallNextHookEx.restype = wintypes.LPARAM
_user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.GetMessageW.restype = wintypes.BOOL
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.PostThreadMessageW.restype = wintypes.BOOL
_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short
_user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
_user32.SendInput.restype = wintypes.UINT
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.UnregisterHotKey.restype = wintypes.BOOL

_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
_user32.AttachThreadInput.restype = wintypes.BOOL
_user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
_user32.AllowSetForegroundWindow.restype = wintypes.BOOL
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.ShowWindow.restype = wintypes.BOOL
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.IsIconic.restype = wintypes.BOOL
_user32.BringWindowToTop.argtypes = [wintypes.HWND]
_user32.BringWindowToTop.restype = wintypes.BOOL
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.SetForegroundWindow.restype = wintypes.BOOL
_user32.SetFocus.argtypes = [wintypes.HWND]
_user32.SetFocus.restype = wintypes.HWND
_user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
_user32.keybd_event.restype = None

_kernel32.GetCurrentThreadId.argtypes = []
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """
    Parses a hotkey string (e.g. '<cmd>+<space>', '<ctrl>+<alt>+k') into
    a (mod_mask, vk_code) tuple compatible with Win32 RegisterHotKey / hooks.
    Defaults to (MOD_WIN, VK_SPACE) on invalid or empty input.
    """
    if not hotkey_str or not isinstance(hotkey_str, str):
        return (MOD_WIN, VK_SPACE)

    parts = [p.strip().lower().strip("<>") for p in hotkey_str.split("+") if p.strip()]
    mod_mask = 0
    vk_code = 0

    for token in parts:
        if token in ("cmd", "win", "super", "meta", "windows"):
            mod_mask |= MOD_WIN
        elif token in ("ctrl", "control"):
            mod_mask |= MOD_CONTROL
        elif token in ("alt", "menu"):
            mod_mask |= MOD_ALT
        elif token in ("shift", "maj"):
            mod_mask |= MOD_SHIFT
        elif token in SPECIAL_VK_MAP:
            vk_code = SPECIAL_VK_MAP[token]
        elif len(token) == 1:
            ch = token.upper()
            if "A" <= ch <= "Z" or "0" <= ch <= "9":
                vk_code = ord(ch)

    if vk_code == 0:
        return (MOD_WIN, VK_SPACE)
    return (mod_mask, vk_code)


def _send_mask_key():
    """Sends a harmless unassigned key up/down so releasing Win does not open Start Menu."""
    inputs = (INPUT * 2)()
    inputs[0].type = INPUT_KEYBOARD
    inputs[0].union.ki = KEYBDINPUT(wVk=VK_MASK, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
    inputs[1].type = INPUT_KEYBOARD
    inputs[1].union.ki = KEYBDINPUT(wVk=VK_MASK, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
    _user32.SendInput(2, inputs, ctypes.sizeof(INPUT))


def force_foreground_window(hwnd: int) -> bool:
    """
    Reliably brings a window to the foreground and sets keyboard focus on Windows
    even when called from a background process (pythonw.exe).
    Uses AttachThreadInput to temporarily share the foreground thread's input queue.
    """
    if not hwnd:
        return False

    try:
        _user32.AllowSetForegroundWindow(ASFW_ANY)
    except Exception:
        pass

    fg_hwnd = _user32.GetForegroundWindow()
    curr_tid = _kernel32.GetCurrentThreadId()
    fg_tid = _user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0

    attached = False
    if fg_tid and fg_tid != curr_tid:
        attached = bool(_user32.AttachThreadInput(fg_tid, curr_tid, True))

    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            _user32.ShowWindow(hwnd, SW_SHOW)

        _user32.BringWindowToTop(hwnd)
        ok = bool(_user32.SetForegroundWindow(hwnd))
        if not ok:
            # Windows foreground lock fallback: brief Alt key pulse allows SetForegroundWindow
            _user32.keybd_event(VK_MENU, 0, KEYEVENTF_EXTENDEDKEY, 0)
            _user32.keybd_event(VK_MENU, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)
            ok = bool(_user32.SetForegroundWindow(hwnd))
        _user32.SetFocus(hwnd)
        return ok
    except Exception:
        return False
    finally:
        if attached:
            _user32.AttachThreadInput(fg_tid, curr_tid, False)


class HotkeyWorker(QObject):
    """
    Native Win32 global hotkey listener running on a lightweight message-loop thread.
    Emits `hotkey_pressed` without blocking the Win32 hook callback.
    """
    hotkey_pressed = pyqtSignal()

    def __init__(self, hotkey_str: str = "<cmd>+<space>"):
        super().__init__()
        self.hotkey_str = hotkey_str
        self.mod_mask, self.target_vk = parse_hotkey(hotkey_str)
        self._thread = None
        self._thread_id = 0
        self._stop_event = threading.Event()
        self._hook_handle = None
        self._hook_proc_ref = None
        self._triggered_down = False
        self._last_trigger_ts = 0.0
        self._use_register_hotkey = False

    def start(self):
        self.stop()
        self._stop_event.clear()
        self.mod_mask, self.target_vk = parse_hotkey(self.hotkey_str)
        self._triggered_down = False
        self._thread = threading.Thread(target=self._run_loop, name="Win32HotkeyLoop", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        tid = self._thread_id
        if tid:
            try:
                _user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._thread = None
        self._thread_id = 0

    def update_hotkey(self, hotkey_str: str):
        if hotkey_str == self.hotkey_str and self._thread and self._thread.is_alive():
            return
        self.hotkey_str = hotkey_str
        self.start()

    def _modifiers_match(self) -> bool:
        win_down = bool((_user32.GetAsyncKeyState(VK_LWIN) & 0x8000) or (_user32.GetAsyncKeyState(VK_RWIN) & 0x8000))
        ctrl_down = bool(_user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
        alt_down = bool(_user32.GetAsyncKeyState(VK_MENU) & 0x8000)
        shift_down = bool(_user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)

        want_win = bool(self.mod_mask & MOD_WIN)
        want_ctrl = bool(self.mod_mask & MOD_CONTROL)
        want_alt = bool(self.mod_mask & MOD_ALT)
        want_shift = bool(self.mod_mask & MOD_SHIFT)

        return (
            win_down == want_win
            and ctrl_down == want_ctrl
            and alt_down == want_alt
            and shift_down == want_shift
        )

    def _run_loop(self):
        self._thread_id = _kernel32.GetCurrentThreadId()
        registered_id = 1
        self._use_register_hotkey = False

        # Use RegisterHotKey directly when Win modifier is not needed (system-native, zero hook)
        if not (self.mod_mask & MOD_WIN):
            if _user32.RegisterHotKey(None, registered_id, self.mod_mask | MOD_NOREPEAT, self.target_vk):
                self._use_register_hotkey = True

        if not self._use_register_hotkey:
            def _ll_proc(nCode, wParam, lParam):
                if nCode == HC_ACTION and lParam:
                    kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    if kb.vkCode == self.target_vk and kb.vkCode != VK_MASK:
                        if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                            if self._modifiers_match():
                                if not self._triggered_down:
                                    now = time.monotonic()
                                    self._triggered_down = True
                                    if now - self._last_trigger_ts > 0.08:
                                        self._last_trigger_ts = now
                                        if self.mod_mask & MOD_WIN:
                                            _send_mask_key()
                                        self.hotkey_pressed.emit()
                                return 1
                        elif wParam in (WM_KEYUP, WM_SYSKEYUP):
                            if self._triggered_down:
                                self._triggered_down = False
                                return 1
                return _user32.CallNextHookEx(self._hook_handle, nCode, wParam, lParam)

            self._hook_proc_ref = HOOKPROC(_ll_proc)
            self._hook_handle = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc_ref, None, 0)
            if not self._hook_handle:
                print(f"Global Hotkey Error: SetWindowsHookExW failed ({ctypes.GetLastError()})")
                return

        msg = wintypes.MSG()
        try:
            while not self._stop_event.is_set():
                ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if self._use_register_hotkey and msg.message == WM_HOTKEY and msg.wParam == registered_id:
                    self.hotkey_pressed.emit()
        finally:
            if self._use_register_hotkey:
                _user32.UnregisterHotKey(None, registered_id)
            if self._hook_handle:
                _user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None
            self._hook_proc_ref = None


VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
_MEDIA_KEYS = {
    VK_MEDIA_PLAY_PAUSE: "play_pause",
    VK_MEDIA_STOP: "stop",
    VK_MEDIA_PREV_TRACK: "previous",
    VK_MEDIA_NEXT_TRACK: "next",
}


class MediaKeyWorker(QObject):
    """
    Global Windows media keys via a WH_KEYBOARD_LL hook.
    Keys are only intercepted while `is_active()` is True (our player was the last one
    to play), otherwise they pass through untouched to VLC, Spotify, browsers, etc.
    "next" always passes through: the launcher has no next track, so it hands over to VLC.
    """
    media_key = pyqtSignal(str)  # "play_pause" | "stop" | "previous" | "next"

    def __init__(self, is_active=lambda: False):
        super().__init__()
        self.is_active = is_active
        self._swallowed = set()
        self._thread = None
        self._thread_id = 0
        self._hook_handle = None
        self._hook_proc_ref = None

    def handle_key(self, vk: int, action: str, down: bool) -> bool:
        """True if the key must not reach other programs. A key-up follows the fate of its key-down."""
        if not down:
            if vk in self._swallowed:
                self._swallowed.discard(vk)
                return True
            return False
        if vk in self._swallowed:
            return True  # auto-repeat while held
        if not self.is_active():
            return False
        self.media_key.emit(action)
        if action == "next":
            return False
        self._swallowed.add(vk)
        return True

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run_loop, name="Win32MediaKeys", daemon=True)
        self._thread.start()

    def stop(self):
        tid = self._thread_id
        if tid:
            try:
                _user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._thread = None
        self._thread_id = 0

    def _run_loop(self):
        self._thread_id = _kernel32.GetCurrentThreadId()

        def _ll_proc(nCode, wParam, lParam):
            if nCode == HC_ACTION and lParam:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                action = _MEDIA_KEYS.get(kb.vkCode)
                if action and self.handle_key(kb.vkCode, action, wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)):
                    return 1
            return _user32.CallNextHookEx(self._hook_handle, nCode, wParam, lParam)

        self._hook_proc_ref = HOOKPROC(_ll_proc)
        self._hook_handle = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc_ref, None, 0)
        if not self._hook_handle:
            return
        msg = wintypes.MSG()
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            _user32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = None
            self._hook_proc_ref = None
