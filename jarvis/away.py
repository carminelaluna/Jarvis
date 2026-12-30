"""Jarvis a finestra chiusa: aspetta il suo nome, tiene i promemoria e riapre la finestra quando serve.

Finché la finestra non è di nuovo aperta, quello che la persona dice resta su questo computer.
"""

from __future__ import annotations

import time
from collections import deque
from datetime import datetime

OPENING = 40        # secondi concessi alla finestra per comparire
HANDOVER = 10       # e al suo microfono per cominciare a mandare audio
TITLES = {"reminder": "Promemoria", "alert": "Jarvis", "error": "Jarvis: problema"}


class Away:
    def __init__(self, config, hub, brain, wake, dictation, shell=None, microphone=None):
        self.config, self.hub, self.brain, self.wake, self.dictation = config, hub, brain, wake, dictation
        self.shell = shell
        self.mic = microphone(self._from_thread) if shell and microphone else None
        self.held: deque[bytes] | None = None       # quello detto dopo «Jarvis», in attesa della finestra
        self.missed: deque[str] = deque(maxlen=10)
        self._held_at = self._joined = 0.0
        self._left: float | None = None
        self._window_mic = self._talk = self._told = self._again = False

    @property
    def stays(self) -> bool:
        return self.shell is not None and self.config["JARVIS_STAY"] == "1"

    def _from_thread(self, pcm: bytes) -> None:
        self.hub.loop.call_soon_threadsafe(self.hear, pcm)

    def hear(self, pcm: bytes) -> None:
        if self._window_mic:
            return
        if self.held is not None:
            self.held.append(pcm)
        elif self.dictation.on:
            self.dictation.feed(pcm)
        elif self.brain.mic:
            self.brain.hear(pcm)
        elif self.brain.wake_word:
            self.wake.feed(pcm)

    def call(self, heard: list[bytes]) -> None:
        """La persona l'ha chiamato e la finestra non c'è: si apre, e intanto si tiene da parte quello che dice."""
        if self.held is None:
            self.held, self._held_at = deque(heard, maxlen=1000), time.monotonic()
            self._again = False
            self.shell.open()
            self.tick()

    def talk(self) -> None:
        """Ctrl+Alt+J."""
        if self.hub.clients:
            self.hub.emit({"type": "hotkey"})
        elif self.brain.wake_word and self.mic:
            self.wake.reset()
            self.call([])
        else:
            self._talk = True
            self.shell.open()

    def tell(self, event: dict) -> None:
        """Un messaggio che nessuna finestra può mostrare diventa una notifica, e si ripete alla riapertura."""
        if self.stays and event["type"] in TITLES:
            self.shell.notify(TITLES[event["type"]], event["text"])
            self.missed.append(f"{datetime.now():%H:%M}, a finestra chiusa. {event['text']}")

    def joined(self) -> None:
        self._joined, self._left, self._window_mic = time.monotonic(), None, False
        if self.held is not None:
            held, self.held = self.held, None
            self.hub.emit({"type": "woken"})
            self.brain.set_mic(True)
            for pcm in held:
                self.brain.hear(pcm)
        elif self._talk:
            self.hub.emit({"type": "hotkey"})
        self._talk = False
        while self.missed:
            self.hub.emit({"type": "notice", "text": self.missed.popleft()})

    def window_heard(self) -> None:
        if not self._window_mic:
            self._window_mic = True
            if self.mic:
                self.mic.set(False)

    def left(self) -> None:
        self._window_mic, self._left = False, time.monotonic()
        self.wake.reset()

    def tick(self) -> None:
        """Una volta al secondo: apre e chiude il microfono, aggiorna l'icona."""
        if self.shell is None:
            return
        now, alone = time.monotonic(), not self.hub.clients
        if self.held is not None and not self._again and now - self._held_at > OPENING / 3:
            self._again = True      # Edge che si sta ancora chiudendo può ignorare la prima richiesta
            self.shell.open()
        if self.held is not None and now - self._held_at > OPENING:
            self.held = None
            self.shell.notify("Jarvis", "Mi ha chiamato, ma la finestra non si è aperta. Riprovi dall'icona.")
        if alone and self.stays and not self._told and self._left and now - self._left > 3:
            self._told = True
            self.shell.notify("Jarvis resta acceso", "Sono qui vicino all'orologio. Per spegnermi: tasto destro sull'icona, Esci.")
        if self.mic:
            busy = self.brain.mic or self.dictation.on
            self.mic.set(self.stays and not self._window_mic and (self.held is not None or alone and (busy or self.brain.wake_word)
                                                                  or not alone and busy and now - self._joined < HANDOVER))
        self.shell.show("talk" if self.brain.mic or self.held is not None or self.dictation.on else "wait" if self.brain.wake_word else "quiet",
                        missing=bool(alone and self.brain.wake_word and self.mic and self.mic.failed))
