import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]

from jarvis import server, tools  # noqa: E402,F401
from jarvis.config import Config  # noqa: E402
from jarvis.registry import Context, Runner  # noqa: E402
from jarvis.store import JsonList  # noqa: E402
from jarvis.tools import apps, files, theme  # noqa: E402


@pytest.fixture(autouse=True)
def offline_weather(monkeypatch):
    """Il pannello del meteo non deve mai uscire in rete durante i test."""
    monkeypatch.setattr(server, "weather_panel", lambda city: {"type": "weather", "city": city, "code": 0})


@pytest.fixture(autouse=True)
def plain_windows(monkeypatch):
    """I test non devono colorare le finestre vere di chi li esegue."""
    monkeypatch.setattr(apps, "dress", lambda before: None)
    monkeypatch.setattr(files, "dress", lambda before: None)
    monkeypatch.setattr(theme.Keeper, "set", lambda self, on: None)
    monkeypatch.setattr(server.Duck, "set", lambda self, low: None)
    monkeypatch.setattr(server.Alerts, "check", lambda self, *a: [])


@pytest.fixture
def config(tmp_path):
    c = Config(tmp_path / ".env")
    c.values["GEMINI_API_KEY"] = "finta"
    return c


@pytest.fixture
def ctx(tmp_path, config):
    return Context(config, JsonList(tmp_path / "m.json"), JsonList(tmp_path / "r.json"),
                   notes=JsonList(tmp_path / "n.json"), routines=JsonList(tmp_path / "ro.json"))


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "download"
    root.mkdir()
    monkeypatch.setattr(files, "folders", lambda: {"download": root.resolve()})
    return root


@pytest.fixture
def rig(ctx):
    events, told = [], []
    r = Runner(ctx, events.append, told.append)
    r.events, r.told = events, told
    return r
