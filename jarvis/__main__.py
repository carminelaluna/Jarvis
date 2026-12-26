"""Avvio: accende il server locale e apre la finestra."""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import socket
import subprocess
import threading
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from .config import DATA, PORT
from .server import create_app


def alert(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, "Jarvis", 0x40)


def open_window(url: str) -> None:
    for base in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if edge.exists():
            subprocess.Popen([str(edge), f"--app={url}", f"--user-data-dir={DATA / 'finestra'}", "--no-first-run",
                              "--window-size=1180,780", "--autoplay-policy=no-user-gesture-required",
                              "--disable-background-mode", "--disable-renderer-backgrounding",
                              "--disable-backgrounding-occluded-windows"])
            return
    os.startfile(url)


def hotkey(toggle, dictate) -> None:
    """Ctrl+Alt+J accende e spegne il microfono da qualunque programma, Ctrl+Alt+D la dettatura."""
    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, 1, 0x4003, ord("J")):
        logging.warning("Ctrl+Alt+J è già usato da un altro programma")
    if not user32.RegisterHotKey(None, 2, 0x4003, ord("D")):
        logging.warning("Ctrl+Alt+D è già usato da un altro programma")
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:
            (toggle if msg.wParam == 1 else dictate)()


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
        alert(f"Jarvis è già aperto, oppure un altro programma usa la porta {PORT}.")
        return

    def stop():
        server.should_exit = True

    app = create_app(on_empty=stop)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, ws_max_size=2**20))

    def toggle():
        app.state.hub.emit({"type": "hotkey"})

    url = f"http://127.0.0.1:{PORT}/?t={app.state.token}"
    threading.Timer(1, open_window, [url]).start()

    async def serve():
        loop = asyncio.get_running_loop()
        threading.Thread(target=hotkey, args=[lambda: loop.call_soon_threadsafe(toggle),
                                                       lambda: loop.call_soon_threadsafe(app.state.dictate)], daemon=True).start()
        await server.serve(sockets=[sock])

    asyncio.run(serve())


if __name__ == "__main__":
    main()
