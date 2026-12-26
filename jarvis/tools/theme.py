"""Il tema di Jarvis fuori dalla sua finestra: cornici delle app che apre, e colori di Windows se lo chiedi.

L'interno delle app di altri non si può ridisegnare: decide ogni app se seguire il modo scuro e il colore di Windows.
"""

from __future__ import annotations

import ctypes
import json
import threading
import time
import winreg
from ctypes import wintypes

from ..config import DATA
from ..registry import ToolError, tool

dwm, user32 = ctypes.windll.dwmapi, ctypes.windll.user32
EDGE, BAR, TEXT = 0xE4E85C, 0x3D2810, 0xF5EDDC      # turchese, blu notte, testo chiaro: Windows li vuole come BGR
BACKUP = DATA / "tema-prima.json"


_was_dark: dict[int, int] = {}     # com'era la barra di ogni finestra prima di colorarla


def frame(hwnd: int, on: bool = True) -> bool:
    """Colora bordo e barra del titolo. Serve Windows 11; prima non succede niente."""
    default = 0xFFFFFFFF
    ok = False
    for attribute, value in ((20, 1), (34, EDGE if on else default), (35, BAR if on else default), (36, TEXT if on else default)):
        if attribute == 20 and on and hwnd not in _was_dark:
            now = ctypes.c_uint(0)
            if dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 20, ctypes.byref(now), 4) == 0:
                _was_dark[hwnd] = now.value
        elif attribute == 20 and not on:
            if hwnd not in _was_dark:
                continue
            value = _was_dark.pop(hwnd)
        number = ctypes.c_uint(value)
        ok = dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attribute, ctypes.byref(number), 4) == 0 or ok
    return ok


def dress(before: set[int], seconds: float = 12) -> None:
    """Colora le finestre che compaiono dopo un'apertura. Se l'app era già aperta, quella che è venuta davanti."""
    from .apps import top_windows

    started = user32.GetForegroundWindow()

    def watch():
        end, done = time.monotonic() + seconds, set()
        while time.monotonic() < end:
            time.sleep(.3)
            for hwnd in set(top_windows()) - before - done:
                frame(hwnd)
                done.add(hwnd)
        front = user32.GetForegroundWindow()
        if not done and front and front != started:
            frame(front)
    threading.Thread(target=watch, daemon=True, name="cornici").start()


class Keeper:
    """Finché è acceso, ogni finestra che si apre prende la cornice; da spento tutte tornano normali."""

    def __init__(self):
        self._stop: threading.Event | None = None

    def set(self, on: bool) -> None:
        if on == (self._stop is not None):
            return
        if on:
            self._stop = threading.Event()
            threading.Thread(target=self._run, args=[self._stop], daemon=True, name="tema").start()
        else:
            self._stop.set()
            self._stop = None

    @staticmethod
    def _run(stop: threading.Event) -> None:
        from .apps import top_windows
        done: set[int] = set()
        while not stop.is_set():
            now = set(top_windows())
            for hwnd in now - done:
                frame(hwnd)
            done = now
            stop.wait(.7)
        for hwnd in top_windows():
            frame(hwnd, False)


_PERSONAL = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_DWM, _ACCENT = r"Software\Microsoft\Windows\DWM", r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"
# Dal più chiaro al più scuro: nel modo scuro le app usano i primi per pulsanti e selezioni.
_SHADES = ("b9f7f4", "8ff0ec", "5ce8e4", "17808a", "126a73", "0e535b", "0a3d44", "ff8266")
_NUMBER, _BYTES = winreg.REG_DWORD, winreg.REG_BINARY
THEME = {
    (_PERSONAL, "AppsUseLightTheme"): (_NUMBER, 0), (_PERSONAL, "SystemUsesLightTheme"): (_NUMBER, 0),
    (_PERSONAL, "ColorPrevalence"): (_NUMBER, 0),
    (_DWM, "ColorPrevalence"): (_NUMBER, 1), (_DWM, "AccentColor"): (_NUMBER, 0xFF8A8017),
    (_DWM, "ColorizationColor"): (_NUMBER, 0xC417808A), (_DWM, "ColorizationAfterglow"): (_NUMBER, 0xC417808A),
    (_ACCENT, "AccentColorMenu"): (_NUMBER, 0xFF8A8017), (_ACCENT, "StartColorMenu"): (_NUMBER, 0xFF736A12),
    (_ACCENT, "AccentPalette"): (_BYTES, bytes.fromhex("".join(s + "00" for s in _SHADES))),
}


def _read(path: str, name: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            value, kind = winreg.QueryValueEx(key, name)
            return [kind, value.hex() if isinstance(value, bytes) else value]
    except FileNotFoundError:
        return None


def _write(path: str, name: str, saved) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        if saved is None:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        else:
            kind, value = saved
            winreg.SetValueEx(key, name, 0, kind, bytes.fromhex(value) if kind == _BYTES and isinstance(value, str) else value)


def _announce() -> None:
    """Le app aperte rileggono i colori quando Windows avvisa che sono cambiati."""
    done = wintypes.DWORD()
    for message, text in ((0x001A, "ImmersiveColorSet"), (0x031A, None)):
        user32.SendMessageTimeoutW(wintypes.HWND(0xFFFF), message, 0, text, 2, 1500, ctypes.byref(done))


@tool("theme", "Tema", "Applica o toglie il tema di Jarvis. windows_on = modo scuro e colore turchese in tutto Windows, "
      "windows_off = rimette i colori di prima, frames = colora bordo e barra di tutte le finestre aperte adesso, "
      "frames_off = le riporta normali.",
      {"action": {"type": "string", "enum": ["windows_on", "windows_off", "frames", "frames_off"]}}, ["action"])
def theme(ctx, action):
    if action in ("frames", "frames_off"):
        from .apps import top_windows
        count = sum(frame(h, action == "frames") for h in top_windows())
        return f"{count} finestre {'colorate' if action == 'frames' else 'riportate normali'}"
    if action == "windows_on":
        if not BACKUP.exists():     # se è già acceso, il salvataggio buono è quello vecchio
            BACKUP.parent.mkdir(exist_ok=True)
            BACKUP.write_text(json.dumps([[p, n, _read(p, n)] for p, n in THEME]), "utf-8")
        for (path, name), value in THEME.items():
            _write(path, name, value)
        _announce()
        return "Windows è in modo scuro turchese. Qualche app lo prende solo alla riapertura. Si torna indietro quando vuole."
    if not BACKUP.exists():
        raise ToolError("Il tema di Windows non l'ho cambiato io: non ho colori precedenti da rimettere.")
    for path, name, saved in json.loads(BACKUP.read_text("utf-8")):
        _write(path, name, saved)
    _announce()
    BACKUP.unlink()
    return "Rimessi i colori di Windows di prima"
