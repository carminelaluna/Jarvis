"""Attivazione a voce: modello vero, frasi pronunciate sul momento dalla voce italiana di Windows."""

import os
import subprocess
import time
import wave

import pytest
from fake_live import FakeGoogle
from starlette.testclient import TestClient

from jarvis import brain as brain_module
from jarvis.config import Config
from jarvis.server import create_app
from jarvis.wake import MODEL, WakeListener

BASE = "http://127.0.0.1:8765"
HEAD = {"origin": BASE, "host": "127.0.0.1:8765"}
model = pytest.mark.skipif(not MODEL.is_dir(), reason="modello non scaricato: python -m jarvis.wake")


def blocks(text, path):
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", """Add-Type -AssemblyName System.Speech
        $v = New-Object System.Speech.Synthesis.SpeechSynthesizer
        $it = $v.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'it-IT' } | Select-Object -First 1
        if (-not $it) { exit 3 }
        $v.SelectVoice($it.VoiceInfo.Name)
        $f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
        $v.SetOutputToWaveFile($env:WAV, $f); $v.Speak($env:FRASE); $v.Dispose()"""],
        env={**os.environ, "WAV": str(path), "FRASE": text}, timeout=60)
    if done.returncode == 3:
        pytest.skip("manca la voce italiana di Windows")
    with wave.open(str(path)) as w:
        pcm = bytes(16000) + w.readframes(w.getnframes()) + bytes(16000)
    return [pcm[i:i + 1280] for i in range(0, len(pcm) - 1279, 1280)]


def wait(test, seconds=10):
    end = time.monotonic() + seconds
    while not test() and time.monotonic() < end:
        time.sleep(.02)
    return test()


@model
def test_riconosce_solo_il_suo_nome(tmp_path):
    woken, errors = [], []
    ears = WakeListener(lambda: woken.append(1), errors.append)
    for text, expected in (("Travis suona il jazz in giardino", False), ("Giarvis, che ore sono?", True), ("Jarvis, apri la musica", True)):
        for b in blocks(text, tmp_path / "voce.wav"):
            ears.feed(b)
            time.sleep(.002)
        wait(lambda: ears._queue.empty())
        time.sleep(.2)
        assert bool(woken) is expected and not errors, text
        woken.clear()


def test_senza_modello_lo_dice_e_si_ferma(tmp_path):
    errors = []
    ears = WakeListener(lambda: None, errors.append, tmp_path / "manca")
    ears.feed(bytes(1280))
    assert wait(lambda: errors) and ears.failed
    ears.feed(bytes(1280))


class Ears:
    """Orecchie finte: si svegliano quando glielo dice il test."""
    last = None

    def __init__(self, on_wake, on_error):
        self.on_wake, self.on_error, self.heard, self.failed = on_wake, on_error, [], False
        Ears.last = self

    def feed(self, pcm):
        self.heard.append(pcm)

    def recent(self):
        return self.heard

    def reset(self):
        pass


@pytest.fixture
def web(tmp_path):
    config, google = Config(tmp_path / ".env"), FakeGoogle()
    config.values["GEMINI_API_KEY"] = "finta"
    app = create_app(config, "giusto", connect=google, data=tmp_path, listener=Ears)
    with TestClient(app, base_url=BASE) as client:
        client.config, client.google, client.brain = config, google, app.state.brain
        yield client


def test_prima_della_parola_niente_esce(web):
    with web.websocket_connect("/ws?t=giusto", headers=HEAD) as ws:
        ws.send_bytes(b"\1\0" * 640)
        ws.send_bytes(b"\2\0" * 640)
        assert wait(lambda: len(Ears.last.heard) == 2)
        time.sleep(.2)
        assert web.google.sessions == [] and not web.brain.mic
        Ears.last.on_wake()
        assert wait(lambda: web.google.sessions and len(web.google.sessions[0].sent) == 2)
        ws.send_bytes(b"\3\0" * 640)
        assert wait(lambda: len(web.google.sessions[0].sent) == 3)
        assert [s["audio"].data[0] for s in web.google.sessions[0].sent] == [1, 2, 3]
        assert len(Ears.last.heard) == 2


def test_spenta_non_ascolta_nemmeno_in_locale(web):
    with web.websocket_connect("/ws?t=giusto", headers=HEAD) as ws:
        ws.send_json({"type": "wake_word", "on": False})
        ws.send_bytes(b"\1\0" * 640)
        assert wait(lambda: web.config["JARVIS_WAKE"] == "0")
        time.sleep(.1)
        Ears.last.on_wake()
        time.sleep(.2)
        assert Ears.last.heard == [] and web.google.sessions == [] and not web.brain.mic


def test_dopo_il_silenzio_torna_in_attesa(web, monkeypatch):
    monkeypatch.setattr(brain_module, "WAKE_STANDBY", .1)
    with web.websocket_connect("/ws?t=giusto", headers=HEAD):
        Ears.last.on_wake()
        assert wait(lambda: web.brain.mic)
        assert wait(lambda: not web.brain.mic, 4) and web.brain.wake_word


def test_non_si_chiude_mentre_parla(web, monkeypatch):
    monkeypatch.setattr(brain_module, "WAKE_STANDBY", .1)
    with web.websocket_connect("/ws?t=giusto", headers=HEAD) as ws:
        ws.send_json({"type": "mic", "on": True})
        ws.send_json({"type": "text", "text": "ciao"})      # la risposta finta dura 5 secondi
        assert wait(lambda: web.brain._voice_end)
        time.sleep(2.5)
        assert web.brain.mic
