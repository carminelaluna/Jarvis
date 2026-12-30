"""Il microfono di Windows, per ascoltare anche quando la finestra è chiusa. Con la finestra aperta usa il suo, che toglie l'eco."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes
from typing import Callable

log = logging.getLogger("jarvis.ears")
BLOCK = 1280        # 40 ms a 16 kHz, 16 bit: come la finestra
COUNT = 8
RETRY = 20          # secondi fra un tentativo e l'altro, se il microfono manca


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", wintypes.WORD), ("channels", wintypes.WORD), ("rate", wintypes.DWORD), ("bytes", wintypes.DWORD),
                ("align", wintypes.WORD), ("bits", wintypes.WORD), ("extra", wintypes.WORD)]


class _Header(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("length", wintypes.DWORD), ("recorded", wintypes.DWORD), ("user", ctypes.c_size_t),
                ("flags", wintypes.DWORD), ("loops", wintypes.DWORD), ("next", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


class Microphone:
    """set(True) apre il microfono in un filo a parte; ogni blocco arriva a on_audio, da quel filo."""

    def __init__(self, on_audio: Callable[[bytes], None]):
        self.on_audio = on_audio
        self.working = self.failed = False
        self._stop: threading.Event | None = None

    def set(self, on: bool) -> None:
        if on == (self._stop is not None):
            return
        if on:
            self._stop = threading.Event()
            threading.Thread(target=self._run, args=[self._stop], daemon=True, name="microfono").start()
        else:
            self._stop.set()
            self._stop, self.working, self.failed = None, False, False

    def _run(self, stop: threading.Event) -> None:
        told = ""
        while not stop.is_set():
            try:
                self._record(stop)
            except OSError as e:
                self.working, self.failed = False, not stop.is_set()
                if str(e) != told:
                    log.warning("Microfono: %s", e)
                    told = str(e)
                stop.wait(RETRY)

    def _record(self, stop: threading.Event) -> None:
        winmm, kernel = ctypes.WinDLL("winmm"), ctypes.WinDLL("kernel32")
        kernel.CreateEventW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        for name in ("waveInStart", "waveInReset", "waveInClose"):
            getattr(winmm, name).argtypes = [wintypes.HANDLE]
        for name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
            getattr(winmm, name).argtypes = [wintypes.HANDLE, ctypes.POINTER(_Header), wintypes.UINT]
        winmm.waveInOpen.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.UINT, ctypes.POINTER(_Format), ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]

        def check(code: int) -> None:
            if code:
                raise OSError(f"non disponibile (codice {code})")
        size, device = ctypes.sizeof(_Header), wintypes.HANDLE()
        ready = kernel.CreateEventW(None, False, False, None)
        buffers = [ctypes.create_string_buffer(BLOCK) for _ in range(COUNT)]
        headers = [_Header(ctypes.addressof(b), BLOCK) for b in buffers]
        try:
            check(winmm.waveInOpen(ctypes.byref(device), 0xFFFFFFFF, ctypes.byref(_Format(1, 1, 16000, 32000, 2, 16, 0)), ready or 0, 0, 0x50000))
            for h in headers:
                check(winmm.waveInPrepareHeader(device, ctypes.byref(h), size))
                check(winmm.waveInAddBuffer(device, ctypes.byref(h), size))
            check(winmm.waveInStart(device))
            turn, heard = 0, time.monotonic()
            while not stop.is_set():
                kernel.WaitForSingleObject(ready, 200)
                while headers[turn].flags & 1:      # finito di riempire; si va in ordine, così l'audio non si mescola
                    h, heard = headers[turn], time.monotonic()
                    if h.recorded == BLOCK and not stop.is_set():
                        self.working, self.failed = True, False
                        self.on_audio(buffers[turn].raw[:BLOCK])
                    check(winmm.waveInAddBuffer(device, ctypes.byref(h), size))
                    turn = (turn + 1) % COUNT
                if time.monotonic() - heard > 3:
                    raise OSError("non manda più audio")
        finally:
            if device:
                winmm.waveInReset(device)
                for h in headers:
                    winmm.waveInUnprepareHeader(device, ctypes.byref(h), size)
                winmm.waveInClose(device)
            kernel.CloseHandle(ready)
