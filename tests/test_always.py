"""Jarvis a finestra chiusa: icona, ascolto, promemoria ricorrenti, avvio con Windows."""

import time
import winreg
from datetime import datetime, timedelta

import pytest
from fake_live import FakeGoogle
from starlette.testclient import TestClient
from test_wake import BASE, HEAD, Ears, wait

from jarvis import autostart
from jarvis.registry import TOOLS
from jarvis.server import create_app
from jarvis.tools import daily


class Shell:
    def __init__(self):
        self.opened, self.notes, self.state = 0, [], ""

    def open(self):
        self.opened += 1

    def notify(self, title, text):
        self.notes.append((title, text))

    def show(self, state, missing=False):
        self.state = state


class Mic:
    last = None

    def __init__(self, on_audio):
        self.on_audio, self.on, self.failed = on_audio, False, False
        Mic.last = self

    def set(self, on):
        self.on = on


@pytest.fixture
def home_alone(config, tmp_path):
    config.values["JARVIS_FRAMES"] = "0"
    google, shell, closed = FakeGoogle(), Shell(), []
    app = create_app(config, "t", connect=google, data=tmp_path, on_empty=lambda: closed.append(1), listener=Ears, shell=shell, microphone=Mic)
    with TestClient(app, base_url=BASE) as web:
        yield app, web, google, shell, closed


def until(ws, kind):
    for _ in range(80):
        m = ws.receive_json()
        if m["type"] == kind:
            return m
    raise AssertionError(kind)


def test_a_finestra_chiusa_ascolta_e_riapre(home_alone):
    app, web, google, shell, closed = home_alone
    assert wait(lambda: Mic.last.on, 3) and shell.state == "wait"
    Mic.last.on_audio(b"\x01\x00" * 640)
    assert wait(lambda: Ears.last.heard)
    Ears.last.on_wake()
    assert wait(lambda: shell.opened == 1)
    Mic.last.on_audio(b"\x02\x00" * 640)
    time.sleep(.2)
    assert not google.sessions and not app.state.brain.mic      # senza finestra non esce niente
    with web.websocket_connect("/ws?t=t", headers=HEAD) as ws:
        until(ws, "woken")
        assert wait(lambda: google.sessions and any("audio" in s and b"\x02\x00" in s["audio"].data for s in google.sessions[0].sent), 5)
        ws.send_bytes(b"\x03\x00" * 640)
        assert wait(lambda: not Mic.last.on)        # la finestra ha il suo microfono: l'altro si chiude
    assert wait(lambda: not app.state.brain.mic)
    assert wait(lambda: Mic.last.on, 3) and not closed


def test_se_la_finestra_non_si_apre_butta_via_tutto(home_alone, monkeypatch):
    app, _, google, shell, _ = home_alone
    monkeypatch.setattr("jarvis.away.OPENING", .1)
    Ears.last.on_wake()
    assert wait(lambda: shell.notes, 4) and "non si è aperta" in shell.notes[0][1]
    assert app.state.away.held is None and not google.sessions


def test_promemoria_a_finestra_chiusa(home_alone, tmp_path):
    app, web, _, shell, _ = home_alone
    app.state.runner.ctx.reminders.add({"text": "tè", "at": "2026-01-01T10:00:00"})
    assert wait(lambda: ("Promemoria", "tè") in shell.notes, 4)
    with web.websocket_connect("/ws?t=t", headers=HEAD) as ws:
        assert "tè" in until(ws, "notice")["text"]


def test_spento_il_microfono_resta_chiuso(home_alone, config):
    app, _, _, shell, closed = home_alone
    assert wait(lambda: Mic.last.on, 3)
    app.state.hub.loop.call_soon_threadsafe(app.state.toggle_wake)
    assert wait(lambda: not Mic.last.on and shell.state == "quiet", 3)
    assert config["JARVIS_WAKE"] == "0"


def test_senza_restare_acceso_non_ascolta(home_alone, config):
    config.values["JARVIS_STAY"] = "0"
    assert wait(lambda: not Mic.last.on, 3)
    Ears.last.on_wake()
    time.sleep(.2)
    assert home_alone[3].opened == 0


@pytest.mark.parametrize("every, at, expected", [
    ("day", "2026-12-31T08:00:00", "2027-01-01T08:00:00"), ("weekdays", "2026-12-25T08:00:00", "2026-12-28T08:00:00"),
    ("week", "2026-12-21T08:00:00", "2026-12-28T08:00:00"), ("month", "2027-01-31T08:00:00", "2027-02-28T08:00:00")])
def test_ricorrenze(ctx, every, at, expected):
    first = datetime.fromisoformat(at)
    ctx.reminders.add({"text": "x", "at": at, "every": every, "day": first.day})
    assert len(daily.due(ctx.reminders, first)) == 1 and daily.due(ctx.reminders, first) == []
    assert ctx.reminders.all()[0]["at"] == expected


def test_il_31_torna_31_e_i_giorni_persi_suonano_una_volta(ctx):
    ctx.reminders.add({"text": "affitto", "at": "2027-01-31T08:00:00", "every": "month", "day": 31})
    assert len(daily.due(ctx.reminders, datetime(2027, 3, 1))) == 1
    assert ctx.reminders.all()[0]["at"] == "2027-03-31T08:00:00"


def test_promemoria_ricorrente_a_parole(ctx):
    at = (datetime.now() + timedelta(days=1)).isoformat(timespec="minutes")
    out = TOOLS["reminder"].handler(ctx, action="add", text="acqua", at=at, every="day")
    assert "ogni giorno" in out and "ogni giorno" in TOOLS["reminder"].handler(ctx, action="list")


def test_avvio_con_windows(monkeypatch):
    monkeypatch.setattr(autostart, "KEY", r"Software\JarvisProva")
    try:
        assert not autostart.is_on()
        autostart.set(True)
        assert autostart.is_on() and "--nascosto" in autostart.command()
        autostart.set(False)
        autostart.set(False)
        assert not autostart.is_on()
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\JarvisProva")
