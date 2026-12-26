import asyncio
import time

import pytest
from fake_live import FakeGoogle, api_error
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from jarvis import brain as brain_module
from jarvis.brain import Brain
from jarvis.config import Config
from jarvis.registry import TOOLS
from jarvis.server import create_app

BASE = "http://127.0.0.1:8765"


async def until(test, seconds=3):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "attesa scaduta"
        await asyncio.sleep(.01)


def play(rig, config, scenario):
    """Fa girare il cervello vero contro un Gemini finto."""
    async def go():
        google, audio = FakeGoogle(), []
        brain = Brain(config, rig, rig.ctx.memory, rig.events.append, audio.append, google)
        rig.notify = brain.say
        job = asyncio.create_task(brain.run())
        try:
            await scenario(brain, google, audio)
        finally:
            job.cancel()
    asyncio.run(go())


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    real = asyncio.sleep
    monkeypatch.setattr(brain_module.asyncio, "sleep", lambda s: real(min(s, .02)))


def kinds(rig):
    return [e["type"] for e in rig.events]


def test_parla_e_risponde(rig, config):
    async def scenario(brain, google, audio):
        brain.set_mic(True)
        brain.hear(b"\1\0" * 640)
        brain.say("ciao")
        await until(lambda: audio and "turn_complete" in kinds(rig))
        assert any("audio" in s for s in google.sessions[0].sent)
    play(rig, config, scenario)


def test_microfono_spento_non_manda_audio(rig, config):
    async def scenario(brain, google, audio):
        brain.hear(b"\1\0" * 640)
        brain.say("ciao")
        await until(lambda: audio)
        assert not any("audio" in s for s in google.sessions[0].sent)
    play(rig, config, scenario)


def test_strumento_e_conferma(rig, config, monkeypatch):
    off = []
    monkeypatch.setattr(TOOLS["power"], "handler", lambda ctx, action: off.append(action) or "ok")

    async def scenario(brain, google, audio):
        brain.say("spegni")
        await until(lambda: google.sessions and google.sessions[0].responses)
        assert google.sessions[0].responses[0].response["ok"] is False and off == []
        await rig.resolve(next(iter(rig.pending)), True)
        await until(lambda: any("Confermato" in s.get("text", "") for s in google.sessions[0].sent))
        assert off == ["shutdown"]
    play(rig, config, scenario)


def test_se_cade_riprende_la_stessa_conversazione(rig, config):
    from google.genai import types

    async def scenario(brain, google, audio):
        brain.say("ciao")
        await until(lambda: audio)
        google.sessions[0].push(session_resumption_update=types.LiveServerSessionResumptionUpdate(
            new_handle="h1", resumable=True))
        google.sessions[0].inbox.put_nowait(api_error(1006, "Abnormal closure."))
        await until(lambda: len(google.sessions) == 2)
        assert google.sessions[1].config.session_resumption.handle == "h1"
        google.sessions[1].push(go_away=types.LiveServerGoAway(time_left="5s"))
        await until(lambda: len(google.sessions) == 3)
    play(rig, config, scenario)


def test_chiave_rifiutata_si_ferma_e_lo_dice(rig, config):
    async def scenario(brain, google, audio):
        google.refuse = [api_error(1007, "API key not valid. Please pass a valid API key.")] * 9
        brain.set_mic(True)
        await until(lambda: "error" in kinds(rig))
        await asyncio.sleep(.1)
        assert len(google.refuse) == 8 and brain.mic is False
        assert [e for e in rig.events if e["type"] == "error"][0]["need_key"]
    play(rig, config, scenario)


def test_senza_rete_si_arrende_dopo_un_po(rig, config):
    async def scenario(brain, google, audio):
        google.refuse = [OSError("rete")] * 9
        brain.say("ciao")
        await until(lambda: "error" in kinds(rig))
        assert len(google.refuse) == 9 - brain_module.MAX_ATTEMPTS
    play(rig, config, scenario)


def test_si_addormenta_e_si_risveglia(rig, config, monkeypatch):
    monkeypatch.setattr(brain_module, "MUTED_CLOSE", .05)

    async def scenario(brain, google, audio):
        brain.say("ciao")
        await until(lambda: {"type": "status", "value": "asleep"} in rig.events)
        brain.say("ancora")
        await until(lambda: len(google.sessions) == 2)
    play(rig, config, scenario)


def test_interrotto_ma_gia_partito(rig, config, monkeypatch):
    from google.genai import types
    monkeypatch.setattr(TOOLS["now"], "handler", lambda ctx: time.sleep(.2) or "mezzogiorno")

    async def scenario(brain, google, audio):
        brain.say("ciao")
        await until(lambda: audio)
        s = google.sessions[0]
        s.call("now", {}, "z")
        s.push(tool_call_cancellation=types.LiveServerToolCallCancellation(ids=["z"]))
        await until(lambda: any("mezzogiorno" in x.get("text", "") for x in s.sent))
        assert s.responses == []
    play(rig, config, scenario)


# Porta d'ingresso

@pytest.fixture
def web(tmp_path):
    config = Config(tmp_path / ".env")
    config.values["GEMINI_API_KEY"] = "finta"
    with TestClient(create_app(config, "giusto", connect=FakeGoogle(), data=tmp_path), base_url=BASE) as client:
        client.config = config
        yield client


@pytest.mark.parametrize("token,origin,host", [
    ("sbagliato", BASE, "127.0.0.1:8765"), ("", BASE, "127.0.0.1:8765"),
    ("giusto", "https://sito-cattivo.it", "127.0.0.1:8765"), ("giusto", BASE, "sito-cattivo.it")])
def test_estranei_fuori(web, token, origin, host):
    with pytest.raises(WebSocketDisconnect):
        with web.websocket_connect(f"/ws?t={token}", headers={"origin": origin, "host": host}) as ws:
            ws.receive_text()
    r = web.post("/settings", json={"key": "rubata"}, headers={"origin": origin, "host": host, "x-jarvis-token": token})
    assert r.status_code == 403 and web.config["GEMINI_API_KEY"] == "finta"


def test_conversazione_dalla_finestra(web):
    with web.websocket_connect("/ws?t=giusto", headers={"origin": BASE, "host": "127.0.0.1:8765"}) as ws:
        first = ws.receive_json()
        assert first["has_key"] and "finta" not in str(first)
        ws.send_json({"type": "text", "text": "ciao"})
        for _ in range(50):
            if ws.receive().get("bytes"):
                return
        pytest.fail("nessuna voce")


def test_impostazioni(web):
    head = {"origin": BASE, "x-jarvis-token": "giusto"}
    assert web.post("/settings", json={"key": "", "city": "Bologna"}, headers=head).status_code == 200
    assert web.config["GEMINI_API_KEY"] == "finta" and web.config["JARVIS_CITY"] == "Bologna"
    assert web.post("/settings", json={"city": "x\nGEMINI_API_KEY=y"}, headers=head).status_code == 400


def test_ogni_servizio_tiene_la_sua_chiave(web):
    head = {"origin": BASE, "x-jarvis-token": "giusto"}
    r = web.post("/settings", json={"provider": "claude", "key": "chiave-claude", "voice": "x"}, headers=head)
    assert r.status_code == 200 and r.json()["provider"] == "claude" and "chiave-claude" not in r.text
    assert web.config["ANTHROPIC_API_KEY"] == "chiave-claude" and web.config["GEMINI_API_KEY"] == "finta"
    assert web.config["JARVIS_VOICE"] == "Charon"
    r = web.post("/settings", json={"provider": "chatgpt"}, headers=head)
    assert r.json()["has_key"] is False and r.json()["providers"]["gemini"]["has_key"]
    assert web.post("/settings", json={"provider": "altro"}, headers=head).status_code == 400


def test_cambiare_citta_aggiorna_il_pannello(web):
    with web.websocket_connect("/ws?t=giusto", headers={"origin": BASE, "host": "127.0.0.1:8765"}) as ws:
        web.post("/settings", json={"city": "Lecce"}, headers={"origin": BASE, "x-jarvis-token": "giusto"})
        for _ in range(30):
            if '"city": "Lecce", "code"' in (ws.receive().get("text") or ""):
                return
        pytest.fail("il pannello non è cambiato")


def test_file_serviti(web):
    assert web.get("/").status_code == 200 and web.get("/orb.js").status_code == 200
    for bad in ("/.env", "/..%2f.env", "/config.py", "/docs"):
        assert web.get(bad).status_code == 404
