"""Applicazioni, siti, finestre e musica."""

from __future__ import annotations

import ctypes
import difflib
import json
import os
import time
import unicodedata
from ctypes import wintypes
from urllib.parse import quote_plus, urlsplit

from ..registry import ToolError, tool
from .theme import dress
from .win import powershell

user32 = ctypes.windll.user32
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]

ALIASES = {
    "notepad": "blocco note", "calculator": "calcolatrice", "file explorer": "esplora file",
    "explorer": "esplora file", "settings": "impostazioni", "vs code": "visual studio code",
    "vscode": "visual studio code", "chrome": "google chrome", "edge": "microsoft edge",
    "camera": "fotocamera", "clock": "orologio", "terminal": "terminale", "photos": "foto",
}
SITES = {
    "google": "https://www.google.com/search?q=", "youtube": "https://www.youtube.com/results?search_query=",
    "maps": "https://www.google.com/maps/search/", "wikipedia": "https://it.wikipedia.org/w/index.php?search=",
    "amazon": "https://www.amazon.it/s?k=", "spotify": "https://open.spotify.com/search/",
}
_cache: tuple[float, list[dict]] = (0.0, [])


def normal(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return " ".join("".join(c if c.isalnum() else " " for c in text if not unicodedata.combining(c)).split())


def installed_apps() -> list[dict]:
    global _cache
    at, apps = _cache
    if not apps or time.monotonic() - at > 300:
        raw = powershell("ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)", 20)
        skip = ("uninstall", "disinstalla")
        apps = [a for a in json.loads(raw or "[]") if not any(s in a["Name"].lower() for s in skip)]
        _cache = (time.monotonic(), apps)
    return apps


def match(query: str, names: list[str]) -> list[str]:
    """I nomi che corrispondono meglio: esatto, poi inizio, poi contenuto, poi somiglianza."""
    q = normal(query)
    if not q:
        return []
    table = {n: normal(n) for n in names}
    for test in (lambda n: n == q, lambda n: n.startswith(q + " "),
                 lambda n: set(q.split()) <= set(n.split()), lambda n: q in n):
        found = [n for n, key in table.items() if test(key)]
        if found:
            return sorted(found, key=len)
    close = difflib.get_close_matches(q, list(table.values()), n=3, cutoff=0.78)
    return [n for n, key in table.items() if key in close]


@tool("open_app", "Apri app", "Apre un'applicazione installata sul computer. Di solito compare nella maschera di Jarvis e la finestra vera resta "
      "ridotta a icona: per comandarla usa poi app_mask.",
      {"name": {"type": "string", "description": "Nome dell'app, es. Spotify, Blocco note"},
       "real": {"type": "boolean", "description": "true = finestra vera, senza maschera: se lo chiede la persona o se poi va affiancata"}}, ["name"], timeout=50)
def open_app(ctx, name, real=False):
    apps = {a["Name"]: a["AppID"] for a in installed_apps()}
    found = match(name, list(apps)) or match(ALIASES.get(normal(name), ""), list(apps))
    if not found:
        raise ToolError(f"Non trovo un'app chiamata «{name}» fra quelle installate.")
    app_id = apps[found[0]]
    before = set(top_windows())
    others = f" Altre possibili: {', '.join(found[1:4])}." if len(found) > 1 else ""
    if not real and ctx.masks and ctx.config["JARVIS_MASKS"] == "1":
        from .masks import can_mask, wear
        if can_mask(found[0], app_id):
            return wear(ctx, found[0], app_id, before) + others
    # Alcune voci del menu Start sono collegamenti a siti: anche quelle passano da qui.
    os.startfile(app_id if app_id.startswith(("http://", "https://")) else f"shell:AppsFolder\\{app_id}")
    dress(before)
    return f"Avvio richiesto per {found[0]}.{others}"


@tool("open_website", "Apri sito", "Apre un sito nel browser di Jarvis, oppure cerca qualcosa su un sito. "
      "Per avere tu un'informazione usa invece la ricerca sul web integrata.",
      {"url": {"type": "string", "description": "Indirizzo http/https da aprire"},
       "site": {"type": "string", "enum": list(SITES), "description": "Sito su cui cercare"},
       "query": {"type": "string", "description": "Cosa cercare su site"},
       "outside": {"type": "boolean", "description": "true = nel browser predefinito della persona, solo se lo chiede"}},
      timeout=40)
def open_website(ctx, url="", site="", query="", outside=False):
    if query:
        url = SITES[site or "google"] + quote_plus(query)
    elif site and not url:
        parts = urlsplit(SITES[site])
        url = f"{parts.scheme}://{parts.netloc}"
    if url and "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname) and parts.port != 0  # port: ValueError se non è un numero
    except ValueError:
        valid = False
    if not valid:
        raise ToolError("Serve un indirizzo web http o https.")
    if ctx.browser and not outside:
        return ctx.browser.open(url)
    before = set(top_windows())
    os.startfile(url)
    dress(before)
    return f"Aperto {parts.hostname}" + (f" con la ricerca «{query}»" if query else "")


def top_windows() -> dict[int, str]:
    """Tutte le finestre visibili con un titolo."""
    found: dict[int, str] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                cloaked = ctypes.c_int()
                ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
                if not cloaked.value and buf.value != "Program Manager":
                    found[hwnd] = buf.value
        return True

    user32.EnumWindows(visit, 0)
    return found


def open_windows() -> dict[str, int]:
    found: dict[str, int] = {}
    for hwnd, title in top_windows().items():
        found.setdefault(title, hwnd)
    return found


def find_window(title: str) -> tuple[str, int]:
    windows = open_windows()
    found = match(title, list(windows))
    if not found:
        raise ToolError(f"Nessuna finestra aperta corrisponde a «{title}».")
    return found[0], windows[found[0]]


def confirm_window(ctx, action, title=""):
    return f"Chiudere la finestra «{find_window(title)[0]}»" if action == "close" else None


@tool("windows", "Finestre", "Elenca, porta davanti, riduce, ingrandisce, affianca a sinistra o destra, o chiude le finestre aperte.",
      {"action": {"type": "string", "enum": ["list", "focus", "minimize", "maximize", "left", "right", "close", "show_desktop"]},
       "title": {"type": "string", "description": "Parte del titolo della finestra"}},
      ["action"], confirm=confirm_window)
def windows(ctx, action, title=""):
    if action == "list":
        return "Finestre aperte: " + ("; ".join(open_windows()) or "nessuna")
    if action == "show_desktop":
        for key, up in ((0x5B, 0), (0x44, 0), (0x44, 2), (0x5B, 2)):
            user32.keybd_event(key, 0, up, 0)
        return "Desktop mostrato (lo stesso comando ripristina le finestre)"
    name, hwnd = find_window(title)
    if action == "close":
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        return f"Chiesto a «{name}» di chiudersi; se ha lavoro non salvato potrebbe chiedere cosa fare."
    if action == "focus":
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        user32.keybd_event(0x12, 0, 0, 0)  # senza Alt premuto Windows rifiuta il primo piano
        user32.keybd_event(0x12, 0, 2, 0)
        if not user32.SetForegroundWindow(hwnd):
            raise ToolError(f"Windows non mi lascia portare davanti «{name}».")
        return f"«{name}» è in primo piano"
    if action in ("left", "right"):
        area = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        half = (area.right - area.left) // 2
        user32.ShowWindow(hwnd, 9)
        user32.SetWindowPos(wintypes.HWND(hwnd), None, area.left + (half if action == "right" else 0), area.top, half, area.bottom - area.top, 0x40)
        return f"«{name}» a {'destra' if action == 'right' else 'sinistra'}"
    user32.ShowWindow(hwnd, 6 if action == "minimize" else 3)
    return f"«{name}» {'ridotta a icona' if action == 'minimize' else 'ingrandita'}"


@tool("media", "Musica", "Comanda la musica o il video in riproduzione.",
      {"action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop"]}}, ["action"])
def media(ctx, action):
    key = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}[action]
    user32.keybd_event(key, 0, 0, 0)
    user32.keybd_event(key, 0, 2, 0)
    return "Tasto multimediale inviato"
