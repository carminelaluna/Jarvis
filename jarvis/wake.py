"""La parola di attivazione. Tutto avviene su questo computer: finché non sente «Jarvis», l'audio non esce.

Eseguito come programma (python -m jarvis.wake) scarica il modello di riconoscimento.
"""

from __future__ import annotations

import hashlib
import json
import logging
import queue
import threading
from collections import deque
from pathlib import Path
from typing import Callable

from .config import ROOT

log = logging.getLogger("jarvis.wake")

WORDS = {"jarvis", "jervis"}     # la seconda è come suona una pronuncia un po' inglese
NAME = "vosk-model-small-it-0.22"
MODEL = ROOT / "models" / NAME
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"
SHA256 = "9ec65e75861d1c6c2e457cccd932705340dcdf233f5b239f00733b4de0bf3267"
MEMORY = 40     # blocchi da 40 ms: 1,6 secondi, abbastanza per non perdere «Jarvis, che ore sono?»


class WakeListener:
    """Ascolta in un filo a parte. feed() e recent() si chiamano dal ciclo principale."""

    def __init__(self, on_wake: Callable[[], None], on_error: Callable[[str], None], model: Path = MODEL):
        self.on_wake, self.on_error, self.model_path = on_wake, on_error, model
        self._ring: deque[bytes] = deque(maxlen=MEMORY)
        self._queue: queue.Queue[bytes | None] = queue.Queue(maxsize=100)
        self._thread: threading.Thread | None = None
        self.failed = False

    def feed(self, pcm: bytes) -> None:
        if self.failed:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._listen, daemon=True, name="wake")
            self._thread.start()
        self._ring.append(pcm)
        try:
            self._queue.put_nowait(pcm)
        except queue.Full:
            pass    # computer sovraccarico: meglio perdere un attimo che accumulare ritardo

    def recent(self) -> list[bytes]:
        """Gli ultimi istanti ascoltati; poi riparte da zero."""
        heard = list(self._ring)
        self.reset()
        return heard

    def reset(self) -> None:
        self._ring.clear()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._thread is not None:
            self._queue.put_nowait(None)

    def _listen(self) -> None:
        try:
            if not self.model_path.is_dir():
                raise FileNotFoundError("manca il modello: chiudi Jarvis e riaprilo da «Avvia Jarvis.bat»")
            from vosk import KaldiRecognizer, Model, SetLogLevel
            SetLogLevel(-1)
            ears = KaldiRecognizer(Model(str(self.model_path)), 16000)
            while True:
                pcm = self._queue.get()
                if pcm is None:
                    ears.Reset()
                    continue
                heard = json.loads(ears.Result() if ears.AcceptWaveform(pcm) else ears.PartialResult())
                if WORDS & set((heard.get("text") or heard.get("partial") or "").split()):
                    ears.Reset()
                    self.on_wake()
        except Exception as e:
            log.exception("Attivazione a voce")
            self.failed = True
            self.on_error(str(e))


def download() -> None:
    import io
    import zipfile

    import httpx
    if MODEL.is_dir():
        return
    print("Scarico il riconoscimento della parola «Jarvis» (48 MB, può volerci qualche minuto)...")
    data = httpx.get(URL, timeout=120, follow_redirects=True).raise_for_status().content
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("Il file scaricato non è quello atteso: non lo installo.")
    MODEL.parent.mkdir(exist_ok=True)
    part = MODEL.with_suffix(".parte")
    zipfile.ZipFile(io.BytesIO(data)).extractall(part)
    (part / NAME).rename(MODEL)     # il nome giusto compare solo quando è completo
    part.rmdir()


if __name__ == "__main__":
    download()
