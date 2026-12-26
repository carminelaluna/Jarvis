"""Dettatura: si parla e il testo compare nel programma in uso. L'ascolto gira tutto sul computer."""

from __future__ import annotations

import asyncio
import ctypes
import logging
import re
import time
from ctypes import wintypes
from typing import Callable

import numpy as np

from . import speech

log = logging.getLogger("jarvis.dictation")
IDLE = 45
_STOP = re.compile(r"[\s,]*\b(fine|ferma|basta|stop|chiudi)( la)? (dettatura|dettare|dictation)\W*$", re.I)


class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("key", _Key), ("pad", ctypes.c_byte * 8)]


def type_text(text: str) -> None:
    """Scrive come se fosse una tastiera, senza toccare gli appunti. Mai Invio: non deve spedire niente da solo."""
    units = np.frombuffer(re.sub(r"\s+", " ", text).encode("utf-16-le"), "<u2")
    keys = [_Input(1, _Key(0, int(u), flags, 0, 0)) for u in units for flags in (4, 6)]
    if ctypes.windll.user32.SendInput(len(keys), (_Input * len(keys))(*keys), ctypes.sizeof(_Input)) != len(keys):
        raise OSError("Windows non mi lascia scrivere in questo programma")


class Dictation:
    def __init__(self, emit: Callable[[dict], None], write: Callable[[str], None] = type_text, ears=None):
        self.emit, self.write, self._ears = emit, write, ears or speech.load_ears
        self.on = False
        self._audio: asyncio.Queue = asyncio.Queue()
        self._task: asyncio.Task | None = None

    def set(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        self.emit({"type": "dictation", "on": on})
        if on:
            self._audio = asyncio.Queue()
            self._task = asyncio.create_task(self._run(self._audio))
        else:
            self._audio.put_nowait(None)    # quello già detto si scrive comunque

    def feed(self, pcm: bytes) -> None:
        self._audio.put_nowait(pcm)

    async def _run(self, audio: asyncio.Queue) -> None:
        loop = asyncio.get_running_loop()

        def report(text):
            loop.call_soon_threadsafe(self.emit, {"type": "action", "label": "Dettatura", "status": "progress", "text": text})
        try:
            vad, listen = await asyncio.to_thread(self._ears, report)
            self.emit({"type": "action", "label": "Dettatura", "status": "done", "text": "Pronta: parla, scrivo nel programma aperto."})
            turns, heard = speech.Turns(vad), time.monotonic()
            while True:
                pcm = await audio.get()
                phrases = ([turns.finish()] if turns.talking else []) if pcm is None else turns.feed(pcm)
                for phrase in phrases:
                    heard = time.monotonic()
                    if isinstance(phrase, str):
                        continue
                    text = await asyncio.to_thread(listen, phrase)
                    stop = _STOP.search(text)
                    if text := text[:stop.start()].strip() if stop else text:
                        await asyncio.to_thread(self.write, text + " ")
                    if stop:
                        self.set(False)
                if pcm is None:
                    return
                if time.monotonic() - heard > IDLE:
                    self.set(False)
        except Exception as e:
            log.exception("Dettatura")
            self.emit({"type": "error", "text": f"Dettatura interrotta: {e}"})
            self.set(False)
