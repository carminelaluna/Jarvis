"""L'icona vicino all'orologio: menu, notifiche e scorciatoie da tastiera."""

from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Callable

log = logging.getLogger("jarvis.tray")
CLASS = "JarvisIcona"
_ICON, _SHOW = 0x8001, 0x8002       # messaggi nostri: dall'icona, e da un secondo avvio
_OPEN, _WAKE, _QUIT = 1, 2, 3
TEXT = {"talk": "Jarvis: ti sta ascoltando", "wait": "Jarvis: aspetta di sentire «Jarvis»", "quiet": "Jarvis: microfono spento"}
COLOR = {"talk": "#4f8dff", "wait": "#5ce8e4", "quiet": "#7d8b99"}

user32, shell32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32")
_Proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
                                   wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.CreateWindowExW.restype = user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.LoadImageW.restype = wintypes.HICON
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, *[ctypes.c_int] * 3, wintypes.HWND, wintypes.LPVOID]
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]


class _Class(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", _Proc), ("a", ctypes.c_int), ("b", ctypes.c_int), ("instance", wintypes.HINSTANCE),
                ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE), ("brush", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


class _Data(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("hwnd", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT), ("message", wintypes.UINT),
                ("icon", wintypes.HICON), ("tip", wintypes.WCHAR * 128), ("state", wintypes.DWORD), ("mask", wintypes.DWORD),
                ("info", wintypes.WCHAR * 256), ("version", wintypes.UINT), ("title", wintypes.WCHAR * 64), ("kind", wintypes.DWORD),
                ("guid", ctypes.c_byte * 16), ("balloon", wintypes.HICON)]


shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_Data)]


def draw(path: Path, color: str) -> None:
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (256, 256))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((0, 0, 255, 255), 56, "#10283d")
    pen.ellipse((88, 88, 168, 168), outline=color, width=24)
    pen.arc((36, 36, 220, 220), -40, 100, color, 18)
    pen.arc((36, 36, 220, 220), 140, 240, color, 18)
    image.save(path, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (48, 48)])


def wake_running() -> bool:
    """Chiede al Jarvis già acceso di mostrare la finestra. Falso se non ce n'è uno."""
    hwnd = user32.FindWindowW(CLASS, None)
    if not hwnd:
        return False
    user32.AllowSetForegroundWindow(wintypes.DWORD(-1))
    return bool(user32.PostMessageW(hwnd, _SHOW, 0, 0))


class Tray:
    """Vive in un filo suo. Le azioni (open, wake, quit, talk, dictate) vengono chiamate da quel filo."""

    def __init__(self, folder: Path, actions: dict[str, Callable[[], None]], open_window: Callable[[], None]):
        self.actions, self.open = actions, open_window
        self.icons, self.now = {}, ("wait", False)
        self.hwnd = None
        for name, color in COLOR.items():
            draw(folder / f"icona-{name}.ico", color)
            self.icons[name] = user32.LoadImageW(None, str(folder / f"icona-{name}.ico"), 1, 0, 0, 0x50)
        self._ready = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="icona").start()
        self._ready.wait(5)

    def _data(self, flags: int) -> _Data:
        state, missing = self.now
        tip = "Jarvis: non trovo il microfono" if missing else TEXT[state]
        return _Data(size=ctypes.sizeof(_Data), hwnd=self.hwnd, id=1, flags=flags, message=_ICON, icon=self.icons["quiet" if missing else state], tip=tip)

    def _place(self) -> None:
        shell32.Shell_NotifyIconW(0, ctypes.byref(self._data(7)))

    def show(self, state: str, missing: bool = False) -> None:
        if (state, missing) != self.now:
            self.now = (state, missing)
            shell32.Shell_NotifyIconW(1, ctypes.byref(self._data(7)))

    def notify(self, title: str, text: str) -> None:
        data = self._data(0x10)
        data.title, data.info, data.kind, data.balloon = title[:63], text[:255], 0x24, self.icons["wait"]
        if not shell32.Shell_NotifyIconW(1, ctypes.byref(data)):
            log.warning("Notifica non mostrata")

    def remove(self) -> None:
        shell32.Shell_NotifyIconW(2, ctypes.byref(self._data(0)))

    def _menu(self) -> None:
        menu, spot = user32.CreatePopupMenu(), wintypes.POINT()
        user32.AppendMenuW(menu, 0, _OPEN, "Apri Jarvis")
        user32.AppendMenuW(menu, 0 if self.now[0] == "quiet" else 8, _WAKE, "Ascolta la parola «Jarvis»")
        user32.AppendMenuW(menu, 0x800, 0, None)
        user32.AppendMenuW(menu, 0, _QUIT, "Esci")
        user32.GetCursorPos(ctypes.byref(spot))
        user32.SetForegroundWindow(self.hwnd)       # altrimenti il menu resta aperto cliccando altrove
        chosen = user32.TrackPopupMenu(menu, 0x182, spot.x, spot.y, 0, self.hwnd, None)
        user32.DestroyMenu(menu)
        if chosen:
            self._do({_OPEN: "open", _WAKE: "wake", _QUIT: "quit"}[chosen])

    def _do(self, name: str) -> None:
        try:
            self.actions[name]()
        except Exception:
            log.exception("Icona: %s", name)

    def _run(self) -> None:
        restarted = user32.RegisterWindowMessageW("TaskbarCreated")

        def handle(hwnd, message, w, l):
            if message == _ICON and l in (0x202, 0x405):        # clic, o clic sulla notifica
                self._do("open")
            elif message == _ICON and l == 0x205:
                self._menu()
            elif message == _SHOW:
                self._do("open")
            elif message == 0x312:
                self._do("talk" if w == 1 else "dictate")
            elif message == restarted:      # Esplora file si è riavviato: l'icona va rimessa
                self._place()
            else:
                return user32.DefWindowProcW(hwnd, message, w, l)
            return 0
        self._handler = _Proc(handle)
        instance = kernel32.GetModuleHandleW(None)
        user32.RegisterClassW(ctypes.byref(_Class(proc=self._handler, instance=instance, name=CLASS)))
        self.hwnd = user32.CreateWindowExW(0, CLASS, "Jarvis icona", 0, 0, 0, 0, 0, None, None, instance, None)
        self._place()
        self._ready.set()
        for number, letter in ((1, "J"), (2, "D")):
            if not user32.RegisterHotKey(self.hwnd, number, 0x4003, ord(letter)):
                log.warning("Ctrl+Alt+%s è già usato da un altro programma", letter)
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.DispatchMessageW(ctypes.byref(message))
