"""Avvisi, routine, memoria delle conversazioni, dettatura, appunti e «avvisami quando»."""
import asyncio
import json
import time
from datetime import datetime, timedelta

import numpy as np
import pytest
from fake_live import FakeGoogle
from fastapi.testclient import TestClient

from jarvis import dictation as D
from jarvis import duck as K
from jarvis.alerts import Alerts
from jarvis.brain import Brain
from jarvis.clips import Clips
from jarvis.registry import TOOLS, ToolError
from jarvis.server import create_app
from jarvis.store import JsonList
from jarvis.tools import watches as W

NOON = datetime(2026, 3, 4, 14, 0)
CHECK, DUCK = Alerts.check, K.Duck.set      # quelli veri: conftest li spegne nel programma intero


def use(tool_name, ctx, **args):
    return TOOLS[tool_name].handler(ctx, **args)


def state(**more):
    return {"battery": 80, "plugged": False, "disk": 50, "ram": 50, **more}


# Avvisi

def test_la_batteria_avvisa_una_volta_per_soglia(tmp_path):
    a = Alerts(tmp_path / "a.json")
    names = [[n for n, _ in CHECK(a, NOON, state(battery=b))] for b in (30, 20, 18, 10, 9)]
    assert names == [[], ["batteria"], [], ["batteria"], []]
    CHECK(a, NOON, state(battery=9, plugged=True))
    assert CHECK(a, NOON, state(battery=9))
    assert not CHECK(a, NOON, state(battery=None, plugged=None))


def test_disco_e_buongiorno_una_volta_al_giorno_anche_dopo_un_riavvio(tmp_path):
    morning = NOON.replace(hour=8)
    first = CHECK(Alerts(tmp_path / "a.json"), morning, state(disk=95))
    assert [n for n, _ in first] == ["buongiorno", "disco"]
    assert not CHECK(Alerts(tmp_path / "a.json"), morning, state(disk=95))
    assert len(CHECK(Alerts(tmp_path / "a.json"), morning + timedelta(days=1), state(disk=95))) == 2


def test_memoria_solo_se_resta_piena_e_pioggia_senza_insistere(tmp_path):
    a = Alerts(tmp_path / "a.json")
    assert not CHECK(a, NOON, state(ram=95))
    assert [n for n, _ in CHECK(a, NOON + timedelta(minutes=6), state(ram=95), "15:00")] == ["memoria", "pioggia"]
    assert not CHECK(a, NOON + timedelta(minutes=9), state(ram=95), "15:00")


# Routine

def steps(*rows):
    return json.dumps([{"tool": t, "args": a} for t, a in rows])


def test_routine_si_salva_si_avvia_e_si_annulla(ctx):
    done = []
    ctx.call = lambda name, args: done.append((name, args)) or {"ok": True, "result": ""}
    use("routine", ctx, action="save", name="Lavoro", steps=steps(("open_app", {"name": "Word"}), ("volume", {"action": "set", "level": 30})))
    use("routine", ctx, action="save", name="lavoro", steps=steps(("open_app", {"name": "Excel"})))
    assert len(ctx.routines.all()) == 1
    assert "fatto" in use("routine", ctx, action="run", name="lavoro") and done == [("open_app", {"name": "Excel"})]
    use("routine", ctx, action="remove", name="lavoro")
    ctx.undo.pop()[1]()
    assert ctx.routines.all()[0]["name"] == "lavoro"


@pytest.mark.parametrize("bad", ["ciao", "[]", "[1]", steps(("run_command", {"command": "dir"})), steps(("power", {"action": "shutdown"})),
                                 steps(("routine", {"action": "run"})), steps(("volume", {"action": "esplodi"}))])
def test_routine_rifiuta_passi_non_ammessi(ctx, bad):
    with pytest.raises(ToolError):
        use("routine", ctx, action="save", name="x", steps=bad)
    assert not ctx.routines.all()


# Memoria delle conversazioni e personalità

def brain_for(rig, config, tmp_path):
    return Brain(config, rig, rig.ctx.memory, rig.events.append, lambda b: None, FakeGoogle(), JsonList(tmp_path / "c.json"))


def test_ricorda_la_conversazione_di_ieri_ma_solo_con_lo_stesso_servizio(rig, config, tmp_path):
    b = brain_for(rig, config, tmp_path)
    b._note("user", "Il gatto si chiama Pixel")
    b._note("jarvis", "Annotato")
    b.save_talk()
    assert "Pixel" not in b._past()         # è ancora nella conversazione in corso
    assert "Pixel" in brain_for(rig, config, tmp_path)._past()
    saved = b.diary.all()[0]
    b.diary.update(saved["id"], **{"with": "Altra azienda"})
    assert not brain_for(rig, config, tmp_path)._past()
    b.forget_talks()
    assert not b.diary.all()


def test_memoria_spenta_non_salva(rig, config, tmp_path):
    config.values["JARVIS_DIARY"] = "0"
    b = brain_for(rig, config, tmp_path)
    b._note("user", "segreto")
    b.save_talk()
    assert not b.diary.all()


def test_preferenze_personalita_e_appunti_passano_dalla_finestra(config, tmp_path):
    app = create_app(config, "t", 8765, FakeGoogle(), tmp_path / "d")
    with TestClient(app, base_url="http://127.0.0.1:8765") as c, c.websocket_connect("/ws?t=t", headers={"origin": "http://127.0.0.1:8765", "host": "127.0.0.1:8765"}) as ws:
        def until(test):
            for _ in range(80):
                m = ws.receive()
                if m.get("text") and test(m := json.loads(m["text"])):
                    return m
            raise AssertionError("mai arrivato")
        ws.send_json({"type": "use", "tool": "personality", "args": {"style": "conciso"}})
        assert until(lambda m: m["type"] == "settings" and m["style"] == "conciso")
        ws.send_json({"type": "use", "tool": "preference", "args": {"name": "alerts", "on": False}})
        assert until(lambda m: m["type"] == "settings" and not m["prefs"]["alerts"])
        assert config["JARVIS_ALERTS"] == "0"


def test_appunti(ctx):
    ctx.clips = Clips()
    with pytest.raises(ToolError):
        use("clipboard", ctx, action="list")
    ctx.clips._stop = object()
    for t in ("uno", "due", "uno", "  "):
        ctx.clips.add(t)
    assert [c["text"] for c in ctx.clips.items] == ["uno", "due"]
    use("clipboard", ctx, action="clear")
    assert not ctx.clips.items


# Dettatura: orecchie finte, il resto vero

def test_dettatura_scrive_e_si_ferma_a_voce(monkeypatch):
    said = iter(["Buongiorno a tutti.", "Ci vediamo domani. Fine dettatura."])
    written, events = [], []

    class Turns:
        talking = False

        def __init__(self, vad): pass

        def feed(self, pcm): return ["start", np.zeros(10)]
    monkeypatch.setattr(D.speech, "Turns", Turns)

    async def go():
        d = D.Dictation(events.append, written.append, lambda report: (None, lambda s: next(said)))
        d.set(True)
        d.feed(b"1")
        d.feed(b"2")
        await asyncio.wait_for(d._task, 3)
        assert not d.on
    asyncio.run(go())
    assert written == ["Buongiorno a tutti. ", "Ci vediamo domani. "]
    assert events[-1] == {"type": "dictation", "on": False}


# Volumi delle altre app

def test_abbassa_e_rimette_i_volumi_ma_rispetta_le_scelte_a_mano(tmp_path, monkeypatch):
    class Volume:
        def __init__(self, v): self.v = v
        def GetMasterVolume(self): return self.v
        def SetMasterVolume(self, v, _): self.v = v
    music, video = Volume(.8), Volume(1)
    monkeypatch.setattr(K.Duck, "_sessions", lambda self: iter([("musica", music), ("video", video)]))
    d = K.Duck(tmp_path / "v.json", tmp_path)
    DUCK(d, True)
    DUCK(d, True)
    assert music.v == pytest.approx(.2) and video.v == .25
    video.v = .6
    DUCK(K.Duck(tmp_path / "v.json", tmp_path), False)      # anche dopo un riavvio
    assert music.v == pytest.approx(.8) and video.v == .6


# Avvisami quando

def test_avvisami_quando(ctx, home, monkeypatch):
    with pytest.raises(ToolError):
        use("watch", ctx, action="add", kind="program_closes", target="programma-che-non-esiste")
    (home / "film.crdownload").write_text("x")
    use("watch", ctx, action="add", kind="download_done")
    w = ctx.watches[0]
    assert not W.ready(w)
    (home / "film.crdownload").unlink()
    assert "finito" in W.ready(w)
    use("watch", ctx, action="cancel", id=w["id"])
    assert not ctx.watches


def test_pagina_che_cambia(ctx, monkeypatch):
    page = ["Biglietti esauriti"]
    monkeypatch.setattr(W, "page_text", lambda url: page[0])
    use("watch", ctx, action="add", kind="page", target="esempio.it")
    use("watch", ctx, action="add", kind="page", target="esempio.it", text="disponibili")
    for w in ctx.watches:
        w["at"] = time.monotonic() - 999
        assert not W.ready(w)
    page[0] = "Biglietti disponibili"
    for w in ctx.watches:
        assert not W.ready(w)       # non è ancora ora di riguardare
        w["at"] = time.monotonic() - 999
        assert W.ready(w)


@pytest.mark.parametrize("url", ["http://127.0.0.1:8765/", "http://localhost/", "http://192.168.1.1/", "file:///c:/windows/win.ini", "http://[::1]/"])
def test_le_pagine_di_casa_non_si_controllano(url):
    with pytest.raises(ToolError):
        W.page_text(url)
