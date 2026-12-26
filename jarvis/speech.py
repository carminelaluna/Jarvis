"""Orecchie e voce sul computer, per i cervelli che sanno solo scrivere: Parakeet ascolta, Kokoro parla."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import urllib.request
from pathlib import Path
from typing import Callable

import numpy as np

from .config import ROOT

log = logging.getLogger("jarvis.speech")

MODELS = ROOT / "models"
_PARAKEET = "https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/14bad591109f9512ad41f964d38c55b3c5d4a67e/"
_SILERO = "https://huggingface.co/istupakov/silero-vad-onnx/resolve/4eb445749f1adca3812a6a971e870c7d344d733d/"
_KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
FILES = {   # percorso: (indirizzo, byte, impronta)
    "parakeet/config.json": (_PARAKEET + "config.json", 221,
        "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c"),
    "parakeet/vocab.txt": (_PARAKEET + "vocab.txt", 93939,
        "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
    "parakeet/nemo128.onnx": (_PARAKEET + "nemo128.onnx", 138778,
        "52a876971ab68a567d3654ae5790234601146ca2808381204e00fdc5b99a3c07"),
    "parakeet/decoder_joint-model.int8.onnx": (_PARAKEET + "decoder_joint-model.int8.onnx", 23543873,
        "4a4a463225c6fb65618ce2d26b4a38e825a372a170b7dcbc1cd23a3e6d6dc5b0"),
    "parakeet/encoder-model.int8.onnx": (_PARAKEET + "encoder-model.int8.onnx", 636386400,
        "9aae7296cc0207f48dab8f983a8a359ec21cf7bdc224d0e70af1a817681cc441"),
    "parakeet/silero_vad.onnx": (_SILERO + "silero_vad.onnx", 2204103,
        "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"),
    "kokoro/voices-v1.0.bin": (_KOKORO + "voices-v1.0.bin", 28214398,
                               "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
    "kokoro/kokoro-v1.0.onnx": (_KOKORO + "kokoro-v1.0.onnx", 325505369,
                                "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a"),
}
# Lingua: (voce, lingua di pronuncia, velocità). Le altre lingue le capisce, ma non sa pronunciarle.
VOICES = {"it": ("im_nicola", "it", 1.05), "en": ("bm_george", "en-gb", 1.0), "es": ("em_alex", "es", 1.0),
          "fr": ("ff_siwis", "fr-fr", 1.0), "pt": ("pm_alex", "pt-br", 1.0)}


def download(report: Callable[[str], None], only: str = "") -> None:
    """Scarica i modelli mancanti. Un file entra in uso solo se l'impronta è quella attesa."""
    missing = [n for n, (_, size, _) in FILES.items()
               if n.startswith(only) and not (MODELS / n).exists() or n.startswith(only) and (MODELS / n).stat().st_size != size]
    total, got, shown = sum(FILES[n][1] for n in missing), 0, -1
    for name in missing:
        url, _, expected = FILES[name]
        target = MODELS / name
        target.parent.mkdir(parents=True, exist_ok=True)
        part, digest = target.with_suffix(".part"), hashlib.sha256()
        with urllib.request.urlopen(url, timeout=30) as src, open(part, "wb") as dst:
            while chunk := src.read(1 << 18):
                dst.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                if got * 100 // total != shown:
                    shown = got * 100 // total
                    report(f"Scarico ascolto e voce, solo la prima volta: {got // 10**6} di {total // 10**6} MB")
        if digest.hexdigest() != expected:
            part.unlink()
            raise OSError(f"{name} scaricato male, riprova")
        os.replace(part, target)


def _load_ears():
    import onnx_asr
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1     # un calcolo minuscolo, trenta volte al secondo
    vad = onnxruntime.InferenceSession(str(MODELS / "parakeet/silero_vad.onnx"), options, providers=["CPUExecutionProvider"])
    ears = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3", MODELS / "parakeet", quantization="int8", providers=["CPUExecutionProvider"])
    return vad, ears


class Engine:
    """Ascolto e voce, caricati una volta sola."""

    def __init__(self):
        from kokoro_onnx import Kokoro
        self.vad, self.ears = _ears or _load_ears()
        self.kokoro = Kokoro(str(MODELS / "kokoro/kokoro-v1.0.onnx"), str(MODELS / "kokoro/voices-v1.0.bin"))
        # Il primo uso è il più lento: meglio adesso che nella prima risposta.
        self.speak("Pronto.", "it")
        self.listen(np.zeros(16000, np.float32))

    def listen(self, samples: np.ndarray) -> str:
        return self.ears.recognize(samples).strip()

    def speak(self, text: str, language: str) -> bytes:
        voice, accent, speed = VOICES.get(language, VOICES["en"])
        samples, _ = self.kokoro.create(text, voice=voice, speed=speed, lang=accent)
        return (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()


_engine: Engine | None = None
_ears: tuple | None = None
_lock = threading.Lock()


def load(report: Callable[[str], None]) -> Engine:
    global _engine
    with _lock:
        if _engine is None:
            download(report)
            report("Preparo ascolto e voce")
            _engine = Engine()
        return _engine


def load_ears(report: Callable[[str], None]):
    """Solo l'ascolto, per la dettatura: il rilevatore di voce e la funzione che trascrive."""
    global _ears
    with _lock:
        if _engine is not None:
            return _engine.vad, _engine.listen
        if _ears is None:
            download(report, "parakeet/")
            report("Preparo l'ascolto")
            _ears = _load_ears()
        ears = _ears[1]
        return _ears[0], lambda samples: ears.recognize(samples).strip()


class Turns:
    """Capisce quando la persona comincia e finisce di parlare."""

    FRAME, CONTEXT = 512, 64    # 32 ms, la misura del rilevatore di voce, più un filo di quello che c'era prima
    START, STOP = 8, 22         # 0,25 secondi di voce per cominciare, 0,7 di silenzio per finire
    LONGEST = 30 * 16000

    def __init__(self, vad):
        self.vad = vad
        self.reset()

    def reset(self) -> None:
        self.heard: list[np.ndarray] = []
        self.rest = np.zeros(0, np.float32)
        self.state = np.zeros((2, 1, 128), np.float32)
        self.context = np.zeros(self.CONTEXT, np.float32)
        self.voiced = self.silent = 0
        self.talking = False

    def _voice(self, frame: np.ndarray) -> float:
        out, self.state = self.vad.run(["output", "stateN"], {
            "input": np.concatenate([self.context, frame])[None], "state": self.state, "sr": np.array(16000, np.int64)})
        self.context = frame[-self.CONTEXT:]
        return float(out.item())

    def feed(self, pcm: bytes) -> list:
        """Restituisce "start" quando comincia una frase e l'audio della frase quando finisce."""
        self.rest = np.concatenate([self.rest, np.frombuffer(pcm, "<i2").astype(np.float32) / 32768])
        out = []
        while len(self.rest) >= self.FRAME:
            frame, self.rest = self.rest[:self.FRAME], self.rest[self.FRAME:]
            self.heard.append(frame)
            p = self._voice(frame)
            if p > .5:
                self.voiced, self.silent = self.voiced + 1, 0
            elif p < .35:
                self.silent += 1
                if self.silent > 3 and not self.talking:
                    self.voiced = 0
            if not self.talking:
                self.heard = self.heard[-32:]   # un secondo prima della voce, per non tagliare l'inizio
                if self.voiced >= self.START:
                    self.talking = True
                    out.append("start")
            elif self.silent >= self.STOP or len(self.heard) * self.FRAME > self.LONGEST:
                out.append(self.finish())
        return out

    def finish(self):
        said, rest = np.concatenate(self.heard), self.rest
        self.reset()
        self.rest = rest
        return said


_ENDS = re.compile(r"(?<=[.!?…;:])[\"»”)]*\s+|\n+")


def sentences(text: str, final: bool = False) -> tuple[list[str], str]:
    """Divide in frasi pronunciabili; restituisce anche il pezzo ancora incompleto."""
    done, start = [], 0
    for m in _ENDS.finditer(text):
        if m.end() - start >= 12:       # "Sì." da solo suona meglio insieme alla frase dopo
            done.append(text[start:m.end()].strip())
            start = m.end()
    rest = text[start:]
    if final and rest.strip():
        done.append(rest.strip())
        rest = ""
    return [d for d in done if d], rest


def plain(text: str) -> str:
    """Toglie i segni che si scrivono ma non si leggono."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[*_`#>|]+", "", text).strip()
