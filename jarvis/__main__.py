"""Avvio: accende il server locale, mette l'icona vicino all'orologio e apre la finestra."""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import socket
import subprocess
import sys
import threading
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from .config import DATA, PORT
from .ears import Microphone
from .masks import process_name
from .server import create_app
from .tools.apps import top_windows
from .tray import Tray, wake_running


def alert(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, "Jarvis", 0x40)


def window() -> int:
    """La finestra di Jarvis, se è aperta."""
    return next((h for h, title in top_windows().items() if title == "Jarvis" and process_name(h) == "msedge.exe"), 0)


def open_window(url: str) -> None:
    if hwnd := window():
        user32 = ctypes.WinDLL("user32")
        if user32.IsIconic(wintypes.HWND(hwnd)):
            user32.ShowWindow(wintypes.HWND(hwnd), 9)
        user32.SetForegroundWindow(wintypes.HWND(hwnd))
        return
    for base in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if edge.exists():
            subprocess.Popen([str(edge), f"--app={url}", f"--user-data-dir={DATA / 'finestra'}", "--no-first-run",
                              "--window-size=1180,780", "--autoplay-policy=no-user-gesture-required",
                              "--disable-background-mode", "--disable-renderer-backgrounding",
                              "--disable-backgrounding-occluded-windows"])
            return
    os.startfile(url)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(DATA / "jarvis.log", maxBytes=1_000_000, backupCount=1,
                                                      encoding="utf-8")])
    for noisy in ("httpx", "uvicorn.error"):     # uvicorn scriverebbe nel log anche il gettone di accesso
        logging.getLogger(noisy).setLevel(logging.WARNING)
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", PORT))
    except OSError:
        if not wake_running():
            alert(f"Jarvis è già aperto, oppure un altro programma usa la porta {PORT}.")
        return

    def stop():
        server.should_exit = True

    def quit_all():
        if hwnd := window():
            ctypes.WinDLL("user32").PostMessageW(wintypes.HWND(hwnd), 0x10, 0, 0)
        stop()

    def later(name):        # le azioni dell'icona arrivano da un altro filo
        return lambda: loop.call_soon_threadsafe(actions[name])

    loop = asyncio.new_event_loop()
    tray = Tray(DATA, {name: later(name) for name in ("open", "wake", "quit", "talk", "dictate")}, lambda: open_window(url))
    app = create_app(on_empty=stop, shell=tray, microphone=Microphone)
    url = f"http://127.0.0.1:{PORT}/?t={app.state.token}"
    actions = {"open": tray.open, "wake": app.state.toggle_wake, "quit": quit_all, "talk": app.state.away.talk, "dictate": app.state.dictate}
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, ws_max_size=2**20))
    if "--nascosto" not in sys.argv or not app.state.away.stays:
        threading.Timer(1, tray.open).start()
    try:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(server.serve(sockets=[sock]))
    finally:
        tray.remove()


if __name__ == "__main__":
    main()
