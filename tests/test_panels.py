import asyncio
import time
import winreg

import pytest
from fastapi.testclient import TestClient

from fake_live import FakeGoogle
from jarvis import panels as P
from jarvis.registry import TOOLS, ToolError
from jarvis.server import create_app
from jarvis.tools import browser as B
from jarvis.tools import theme

run = asyncio.run


@pytest.fixture
def seen(ctx, monkeypatch):
    events = []
    ctx.panels = P.Panels(ctx, events.append)
    return events


def use(tool_name, ctx, **args):
    return TOOLS[tool_name].handler(ctx, **args)


# Pannelli e note

def test_i_nomi_dello_strumento_sono_quelli_dei_pannelli():
    assert set(TOOLS["panel"].params["name"]["enum"]) == set(P.PANELS) - {"app"}     # la maschera ha il suo strumento


def test_mostra_ingrandisce_uno_alla_volta_e_chiude(ctx, seen, monkeypatch):
    monkeypatch.setattr(P.PANELS["finestre"], "load", lambda c, a: {"items": ["Uno"]})
    assert "Uno" in use("panel", ctx, action="show", name="finestre")
    use("panel", ctx, action="enlarge", name="finestre")
    use("panel", ctx, action="enlarge", name="note")
    assert not ctx.panels.open["finestre"]["big"] and ctx.panels.open["note"]["big"]
    assert "chiuso" in use("panel", ctx, action="close", name="note")
    assert "non era aperto" in use("panel", ctx, action="close", name="note")
    use("panel", ctx, action="close_all")
    assert not ctx.panels.open and seen[-1] == {"type": "panel_closed", "name": "finestre"}


def test_ingrandire_la_mappa_non_dimentica_il_luogo(ctx, seen, monkeypatch):
    asked = []
    monkeypatch.setattr(P.PANELS["mappa"], "load", lambda c, a: asked.append(a) or {})
    use("panel", ctx, action="show", name="mappa", about="Roma")
    use("panel", ctx, action="enlarge", name="mappa")
    assert asked == ["Roma", "Roma"]


def test_un_errore_si_vede_nel_pannello_e_arriva_a_jarvis(ctx, seen):
    with pytest.raises(ToolError, match="città"):
        use("panel", ctx, action="show", name="meteo")
    assert "città" in seen[-1]["error"]


def test_una_risposta_lenta_non_riapre_un_pannello_chiuso(ctx, seen, monkeypatch):
    monkeypatch.setattr(P.PANELS["note"], "load", lambda c, a: ctx.panels.close("note") and {"items": []})
    use("panel", ctx, action="show", name="note")
    assert seen[-1]["type"] == "panel_closed"


def test_notizie_rifiuta_documenti_gonfiabili(ctx, monkeypatch):
    class Answer:
        content = b'<!DOCTYPE a [<!ENTITY x "y">]><rss/>'
        def raise_for_status(self): return self
    monkeypatch.setattr(P.httpx, "get", lambda *a, **k: Answer())
    with pytest.raises(ToolError):
        P.news(ctx, "")
    Answer.content = b"<rss><item><title>Buono</title><link>https://a.it/1</link></item><item><title>No</title><link>javascript:x</link></item></rss>"
    assert [i["title"] for i in P.news(ctx, "sport")["items"]] == ["Buono"]


def test_note_giro_completo(ctx):
    use("notes", ctx, action="add", text="Latte", kind="todo")
    use("notes", ctx, action="done", id=1)
    assert "(fatta): Latte" in use("notes", ctx, action="list")
    use("notes", ctx, action="remove", id=1)
    assert not ctx.notes.all()
    use("undo", ctx)
    assert ctx.notes.all()[0]["text"] == "Latte" and ctx.notes.all()[0]["done"]
    with pytest.raises(ToolError):
        use("notes", ctx, action="done", id=99)


# Pulsanti della finestra

def test_i_pulsanti_usano_solo_gli_strumenti_previsti(config, tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(TOOLS["run_command"], "confirm", None)
    monkeypatch.setattr(TOOLS["run_command"], "handler", lambda ctx, **a: ran.append(a) or "")
    app = create_app(config, "t", 8765, FakeGoogle(), tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8765") as web:
        with web.websocket_connect("/ws?t=t", headers={"origin": "http://127.0.0.1:8765", "host": "127.0.0.1:8765"}) as ws:
            ws.send_json({"type": "use", "tool": "run_command", "args": {"command": "x"}})
            ws.send_json({"type": "use", "tool": "notes", "args": {"action": "add", "text": "Pane", "kind": "todo"}})
            ws.send_json({"type": "panel", "name": "note", "on": True})
            for _ in range(60):
                m = ws.receive_json()
                if m["type"] == "panel" and m["data"] and m["data"]["items"]:
                    break
            assert m["data"]["items"][0]["text"] == "Pane"
    assert not ran


# Browser

class FakeBrowser:
    def __init__(self, element):
        self.element, self.calls, self.agreed, self.opened = {"n": 1, "href": "", "secret": False, "pay": False, "host": "a.it", **element}, [], {}, []

    def page(self, **call):
        self.calls.append(call)
        return self.element

    def open(self, url):
        self.opened.append(url)
        return "Aperta"


@pytest.mark.parametrize("element", [{"kind": "campo", "label": "Password", "secret": True}, {"kind": "pulsante", "label": "Paga", "pay": True}])
def test_password_e_pagamenti_mai(rig, element):
    b = rig.ctx.browser = FakeBrowser(element)
    out = run(rig.call("browser", {"action": "type" if element["kind"] == "campo" else "press", "target": "1", "text": "x"}))
    assert not out["ok"] and "persona" in out["error"] and not rig.pending
    assert all(c["do"] == "info" for c in b.calls)


def test_scrivere_aspetta_un_si_e_agisce_su_cio_che_si_e_visto(rig):
    b = rig.ctx.browser = FakeBrowser({"kind": "campo", "label": "Nome"})

    async def go():
        out = await rig.call("browser", {"action": "type", "target": "1", "text": "Mario"})
        assert out["status"] == "in_attesa_di_conferma" and b.calls[-1]["do"] == "info"
        await rig.resolve(next(iter(rig.pending)), True)
    run(go())
    assert b.calls[-1]["do"] == "type" and b.calls[-1]["label"] == "Nome"


def test_seguire_solo_collegamenti_web(ctx):
    ctx.browser = FakeBrowser({"kind": "collegamento", "label": "Vai", "href": "javascript:alert(1)"})
    with pytest.raises(ToolError):
        use("browser", ctx, action="follow", target="1")
    ctx.browser.element["href"] = "https://b.it/"
    use("browser", ctx, action="follow", target="1")
    assert ctx.browser.opened == ["https://b.it/"]


def test_i_siti_vanno_nel_browser_di_jarvis(ctx, monkeypatch):
    from jarvis.tools import apps
    ctx.browser, outside = FakeBrowser({}), []
    monkeypatch.setattr(apps.os, "startfile", outside.append)
    use("open_website", ctx, url="ansa.it")
    use("open_website", ctx, url="ansa.it", outside=True)
    assert ctx.browser.opened == ["https://ansa.it"] and outside == ["https://ansa.it"]


# Tema

def test_il_tema_torna_esattamente_come_prima(ctx, tmp_path, monkeypatch):
    path = rf"Software\JarvisProva{time.time_ns()}"
    monkeypatch.setattr(theme, "BACKUP", tmp_path / "tema.json")
    monkeypatch.setattr(theme, "_announce", lambda: None)
    monkeypatch.setattr(theme, "THEME", {(path, "Numero"): (theme._NUMBER, 0), (path, "Byte"): (theme._BYTES, b"\1\2"), (path, "Assente"): (theme._NUMBER, 7)})
    try:
        theme._write(path, "Numero", [theme._NUMBER, 1])
        theme._write(path, "Byte", [theme._BYTES, b"\x09\xff"])
        use("theme", ctx, action="windows_on")
        use("theme", ctx, action="windows_on")      # due volte: non deve salvare il tema nuovo come vecchio
        assert theme._read(path, "Numero") == [theme._NUMBER, 0]
        use("theme", ctx, action="windows_off")
        assert theme._read(path, "Numero") == [theme._NUMBER, 1]
        assert theme._read(path, "Byte") == [theme._BYTES, "09ff"] and theme._read(path, "Assente") is None
        with pytest.raises(ToolError):
            use("theme", ctx, action="windows_off")
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)


def test_indirizzo_o_ricerca():
    pytest.importorskip("clr")
    from jarvis.window import address
    assert address("ansa.it") == "https://ansa.it" and address("http://a.it/x") == "http://a.it/x"
    for text in ("che tempo fa", "javascript:alert(1)", "file:///C:/x.txt"):
        assert address(text).startswith("https://www.google.com/search?q=")
