"""La tastiera, per le poche app che accettano testo solo così."""

from __future__ import annotations

import ctypes
import time
from typing import Callable

from .dictation import _Input, _Key

ENTER, SHIFT, CTRL, NOTHING = 0x0D, 0x10, 0x11, 0xE8     # NOTHING: un tasto che nessun programma usa


def _send(strokes: list[_Key]) -> None:
    rows = (_Input * len(strokes))(*[_Input(1, k) for k in strokes])
    if ctypes.windll.user32.SendInput(len(rows), rows, ctypes.sizeof(_Input)) != len(rows):
        raise OSError("Windows non mi lascia scrivere in questo programma")


def press(key: int, *held: int) -> None:
    _send([_Key(k, 0, 0, 0, 0) for k in (*held, key)] + [_Key(k, 0, 2, 0, 0) for k in (key, *reversed(held))])


def type_over(text: str, still: Callable[[], bool]) -> None:
    """Sostituisce il contenuto della casella. Controlla di continuo che la finestra davanti sia ancora quella giusta."""
    press(0x41, CTRL)
    # Lo spazio finale chiude i suggerimenti di @nomi e :emoji:, che altrimenti si prenderebbero l'Invio.
    lines = text.split("\n")
    for i, line in enumerate(lines):
        for at in range(0, len(line) + 1, 40):
            if not still():
                raise OSError("la finestra è cambiata mentre scrivevo")
            units = memoryview((line[at:at + 40] + (" " if at + 40 > len(line) else "")).encode("utf-16-le")).cast("H")
            _send([_Key(0, u, flags, 0, 0) for u in units for flags in (4, 6)])
            time.sleep(.02)
        if i < len(lines) - 1:
            press(ENTER, SHIFT)
