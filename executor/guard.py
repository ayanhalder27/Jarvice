"""Low-level Windows input hooks run on a dedicated message pump."""

import ctypes as ct
import threading
import time
from ctypes import wintypes as wt

import win32gui

user = ct.WinDLL("user32", use_last_error=True)
HOOK = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_int, wt.WPARAM, wt.LPARAM)
EVENT = ct.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG,
                      wt.LONG, wt.DWORD, wt.DWORD)
user.SetWindowsHookExW.argtypes = (ct.c_int, HOOK, wt.HINSTANCE, wt.DWORD)
user.SetWindowsHookExW.restype = wt.HANDLE
user.CallNextHookEx.argtypes = (wt.HANDLE, ct.c_int, wt.WPARAM, wt.LPARAM)
user.CallNextHookEx.restype = ct.c_ssize_t
user.UnhookWindowsHookEx.argtypes = (wt.HANDLE,)
user.SetWinEventHook.argtypes = (wt.DWORD, wt.DWORD, wt.HMODULE, EVENT,
                                 wt.DWORD, wt.DWORD, wt.DWORD)
user.SetWinEventHook.restype = wt.HANDLE
user.UnhookWinEvent.argtypes = (wt.HANDLE,)
user.PostThreadMessageW.argtypes = (wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)


class Stopped(RuntimeError):
    pass


class Guard:
    def __init__(self, talk_key=None):
        self.talk_key = talk_key
        self.lock = threading.RLock()
        self.changed = threading.Event()
        self.ready = threading.Event()
        self.reason = None
        self.hotkey_ms = None
        self.generation = 0
        self.view_epoch = 0
        self.thread = threading.Thread(target=self._listen, daemon=True)

    def stop(self, reason, key_time=None):
        with self.lock:
            if not self.reason:
                self.reason = reason
                self.generation += 1
                if key_time is not None:
                    self.hotkey_ms = (ct.windll.kernel32.GetTickCount() - key_time) & 0xffffffff
                self.changed.set()

    def new_utterance(self):
        # Only a new speech turn may resume a stopped voice session.
        with self.lock:
            self.generation += 1
            self.reason = None
            self.hotkey_ms = None
            self.changed.set()
            return self.generation

    def begin(self):
        with self.lock:
            self.generation += 1
            self.check(self.generation)
            return self.generation

    def check(self, task, hwnd=None):
        if self.reason or task != self.generation or not self.thread.is_alive():
            raise Stopped(self.reason or "Stale task or unavailable listener")
        if hwnd and win32gui.GetForegroundWindow() != hwnd:
            raise Stopped("Foreground window changed")

    def wait(self, task, predicate, timeout=5):
        end = time.monotonic() + timeout
        while True:
            self.changed.clear()
            self.check(task)
            result = predicate()
            self.check(task)
            if result:
                return result
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Expected UI state did not appear")
            self.changed.wait(min(remaining, 0.1))

    def _listen(self):
        position = win32gui.GetCursorPos()
        @HOOK
        def keyboard(code, message, data):
            if code == 0:
                # KBDLLHOOKSTRUCT: virtual key, scan code, flags.
                key = ct.cast(data, ct.POINTER(wt.DWORD))
                if not key[2] & 0x10:
                    if self.talk_key and key[0] == 0x77:  # F8
                        self.talk_key(not (key[2] & 0x80))
                        return 1
                    if key[0] == 0x7B:
                        self.stop("F12 stop", key[3])
                    else:
                        self.stop("Physical keyboard override")
            return user.CallNextHookEx(None, code, message, data)

        @HOOK
        def mouse(code, message, data):
            nonlocal position
            # MSLLHOOKSTRUCT: x, y, mouseData, flags.
            if code == 0:
                info = ct.cast(data, ct.POINTER(wt.LONG))
                current = (info[0], info[1])
                if not info[3] & 1 and (message != 0x200 or current != position):
                    self.stop("Physical mouse override")
                position = current
            return user.CallNextHookEx(None, code, message, data)

        @EVENT
        def changed(hook, event, hwnd, obj, child, thread, timestamp):
            if event in {3, 0x8005}:  # Foreground window or focused control
                self.view_epoch += 1
            self.changed.set()

        msg = wt.MSG()
        user.PeekMessageW(ct.byref(msg), None, 0, 0, 0)
        hooks = [user.SetWindowsHookExW(13, keyboard, None, 0),
                 user.SetWindowsHookExW(14, mouse, None, 0)]
        events = [user.SetWinEventHook(start, end, None, changed, 0, 0, 0)
                  for start, end in [(3, 3), (0x8000, 0x800E)]]
        try:
            if not all(hooks + events):
                self.stop("Windows input or accessibility hook failed")
                return
            self.ready.set()
            while user.GetMessageW(ct.byref(msg), None, 0, 0) > 0:
                user.TranslateMessage(ct.byref(msg))
                user.DispatchMessageW(ct.byref(msg))
        finally:
            self.ready.set()
            for hook in hooks:
                if hook:
                    user.UnhookWindowsHookEx(hook)
            for hook in events:
                if hook:
                    user.UnhookWinEvent(hook)

    def __enter__(self):
        self.thread.start()
        try:
            if not self.ready.wait(5):
                raise Stopped("Input listener startup timed out")
            self.check(0)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *args):
        user.PostThreadMessageW(self.thread.native_id, 0x12, 0, 0)
        self.thread.join(2)
