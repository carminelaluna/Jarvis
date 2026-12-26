"""Gli ultimi testi copiati. Restano solo in memoria e spariscono chiudendo Jarvis."""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from datetime import datetime

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
kernel32.GlobalLock.restype = kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
# I gestori di password marcano così quello che copiano: non va conservato.
_PRIVATE = [user32.RegisterClipboardFormatW(n) for n in ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")]
_ALLOWED = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")


def _open() -> bool:
    for _ in range(8):
        if user32.OpenClipboard(None):
            return True
        time.sleep(.03)
    return False


def read() -> str:
    if any(user32.IsClipboardFormatAvailable(f) for f in _PRIVATE) or not user32.IsClipboardFormatAvailable(13) or not _open():
        return ""
    try:
        if user32.IsClipboardFormatAvailable(_ALLOWED):
            handle = user32.GetClipboardData(_ALLOWED)
            at = handle and kernel32.GlobalLock(handle)
            allowed = not at or ctypes.cast(at, ctypes.POINTER(wintypes.DWORD))[0]
            if at:
                kernel32.GlobalUnlock(handle)
            if not allowed:
                return ""
        handle = user32.GetClipboardData(13)
        at = handle and kernel32.GlobalLock(handle)
        if not at:
            return ""
        try:
            return ctypes.wstring_at(at)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def write(text: str) -> None:
    raw = ctypes.create_unicode_buffer(text)
    if not _open():
        raise OSError("gli appunti sono occupati da un altro programma")
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(2, ctypes.sizeof(raw))
        ctypes.memmove(kernel32.GlobalLock(handle), raw, ctypes.sizeof(raw))
        kernel32.GlobalUnlock(handle)
        user32.SetClipboardData(13, handle)
    finally:
        user32.CloseClipboard()


class Clips:
    def __init__(self):
        self.items: list[dict] = []
        self._stop: threading.Event | None = None
        self._next = 1

    @property
    def on(self) -> bool:
        return self._stop is not None

    def set(self, on: bool) -> None:
        if on == self.on:
            return
        if on:
            self._stop = threading.Event()
            threading.Thread(target=self._run, args=[self._stop], daemon=True, name="appunti").start()
        else:
            self._stop.set()
            self._stop, self.items = None, []

    def add(self, text: str) -> None:
        if text.strip():
            self.items = [{"id": self._next, "text": text[:20_000], "at": f"{datetime.now():%Y-%m-%dT%H:%M:%S}"},
                          *[c for c in self.items if c["text"] != text]][:30]
            self._next += 1

    def _run(self, stop: threading.Event) -> None:
        seen = user32.GetClipboardSequenceNumber()      # quello copiato prima di accenderla non conta
        while not stop.wait(.6):
            if (now := user32.GetClipboardSequenceNumber()) != seen:
                seen = now
                self.add(read())
