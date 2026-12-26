"""Le maschere, con un'app finta al posto di quelle vere."""

import asyncio
import functools

import pytest

from conftest import *  # noqa: F401,F403
import fake_chats as chats
from jarvis import chats as chats_engine
from jarvis import masks as engine
from jarvis.masks import Masks
from jarvis.registry import TOOLS, ToolError
from jarvis.tools import apps
from jarvis.tools import masks as tool
from jarvis.uia import Node


def sync(test):
    return functools.wraps(test)(lambda *a, **k: asyncio.run(test(*a, **k)))


class FakeUia:
    def __init__(self, tree):
        self.root, self.done = tree, []

    def tree(self, hwnd, limit=0, timeout=0):
        return self.root

    def press(self, node):
        self.done.append(("press", node.name))

    def write(self, node, text):
        self.done.append(("write", node.name, text))

    def text(self, node):
        return node.value


def n(kind, name, *children, id=None, rect=(), **more):
    return Node(kind, name, id or f"{kind}:{name}", rect=rect, active=kind in ("button", "link", "check", "item", "tab"), children=list(children), **more)


@pytest.fixture
def worn(ctx, monkeypatch):
    def make(app, tree, kind="generica"):
        monkeypatch.setattr(engine, "user32", type("U", (), {"IsWindow": lambda s, h: 1})())
        ctx.masks = Masks(None, FakeUia(tree))
        ctx.masks.app, ctx.masks.hwnd, ctx.masks.kind = app, 1, kind
        ctx.masks.refresh()
        ctx.panels = type("P", (), {"load": lambda s, n: None, "close": lambda s, n: True, "show": lambda s, *a: {}})()
        return ctx.masks
    return make


async def ask(rig, **args):
    return await rig.call("app_mask", args)


def keypad():
    size = 40
    digits = [n("button", w, rect=(i % 3 * size, i // 3 * size, size, size)) for i, w in enumerate(("Sette", "Otto", "Nove", "Quattro", "Cinque", "Sei"))]
    signs = [n("button", w, rect=(120, i * size, size, size)) for i, w in enumerate(("Meno", "Più"))]
    return n("window", "", n("group", "Operatori", *signs), n("group", "Cifre", *reversed(digits)), n("text", "Lo schermo è 0"))


def test_un_tastierino_diviso_in_gruppi_torna_intero_e_in_ordine(worn):
    m = worn("Calcolatrice", keypad())
    assert [[x["short"] for x in r] for r in m.view["blocks"][0]["rows"]] == [["7", "8", "9", "−"], ["4", "5", "6", "+"]]
    assert "Lo schermo è 0" in m.describe()


@sync
async def test_calcolatrice_preme_piu_tasti_senza_chiedere(worn, rig):
    m = worn("Calcolatrice", keypad())
    out = await ask(rig, action="press", target="Sette; Più; Otto")
    assert out["ok"] and [d[1] for d in m.uia.done] == ["Sette", "Più", "Otto"]


@pytest.mark.parametrize("name,asks", [("Apri file", False), ("Elimina", True), ("Invia", True), ("Zorp", True), ("", True)])
@sync
async def test_solo_i_pulsanti_innocui_partono_subito(worn, rig, name, asks):
    m = worn("Posta", n("window", "", n("button", name, id="b"), n("text", "x")))
    if not name:
        m.nodes["b"] = m._tree().children[0]
    out = await ask(rig, action="press", target=name or "#1") if name else await ask(rig, action="press", target="#2")
    assert (out.get("status") == "in_attesa_di_conferma") == asks and bool(m.uia.done) != asks
    if asks and name:
        await rig.resolve(next(iter(rig.pending)), True)
        assert m.uia.done == [("press", name)]


@pytest.mark.parametrize("name", ["Paga ora", "Acquista", "Passa a Premium", "Subscribe"])
@sync
async def test_pagamenti_mai(worn, rig, name):
    m = worn("Negozio", n("window", "", n("button", name)))
    out = await ask(rig, action="press", target=name)
    assert not out["ok"] and "persona" in out["error"] and not rig.pending and not m.uia.done


@sync
async def test_password_mai_mostrate_ne_scritte(worn, rig):
    m = worn("Posta", n("window", "", n("field", "Password", password=True, editable=True)))
    leaf = m.view["blocks"][0]["rows"][0][0]
    assert leaf["secret"] and not leaf["write"] and not leaf["value"]
    assert not (await ask(rig, action="write", target="Password", text="x"))["ok"]
    with pytest.raises(ToolError):
        m.write(m.nodes["field:Password"], "x")


@sync
async def test_sostituire_un_testo_chiede_conferma(worn, rig):
    m = worn("Blocco note", n("window", "", n("document", "Editor", editable=True, value="caro diario")))
    assert (await ask(rig, action="write", target="Editor", text="nuovo"))["status"] == "in_attesa_di_conferma" and not m.uia.done
    assert "nuovo" in next(iter(rig.pending.values())).summary


@sync
async def test_se_la_maschera_cambia_la_conferma_non_vale_piu(worn, rig):
    m = worn("Posta", n("window", "", n("button", "Elimina")))
    await ask(rig, action="press", target="Elimina")
    m.forget()
    m.app, m.hwnd, m.kind = "Altra", 1, "generica"
    await rig.resolve(next(iter(rig.pending)), True)
    assert not m.uia.done


def spotify(playing="Play"):
    row = n("item", "Volare", n("button", "Riproduci Volare"), n("link", "Volare"), n("link", "Modugno"), n("button", "Altre opzioni per Volare"))
    card = n("item", "Estate", n("button", "Estate Playlist • Io"), n("button", "Riproduci Estate"))
    player = n("group", "Controlli Player", *[n("button", x) for x in ("Casuale", "Indietro", playing, "Avanti")], n("check", "Ripeti"), n("slider", "Stato"))
    return n("window", "", n("combo", "Cosa vuoi ascoltare?", editable=True, value="volare+oh"), n("grid", "La tua libreria", card),
             n("group", "", n("group", "Stai ascoltando", n("link", "Azzurro"), n("link", "Celentano")), player, n("button", "Coda")), n("grid", "Search results", row))


def test_spotify_brano_comandi_risultati_e_libreria(worn):
    v = worn("Spotify", spotify(), "spotify").view
    assert (v["now"]["title"], v["now"]["artist"]) == ("Azzurro", "Celentano")
    assert [k["label"] for k in v["keys"]] == ["Casuale", "Indietro", "Play", "Avanti", "Ripeti"]
    assert v["sections"][0]["title"] == "Risultati per «volare oh»" and v["sections"][0]["rows"][0]["sub"] == "Modugno"
    assert v["library"][0]["sub"] == "Playlist • Io" and v["library"][0]["play"]


@sync
async def test_play_cerca_e_avvia_il_primo(worn, rig, monkeypatch):
    m = worn("Spotify", spotify(), "spotify")
    monkeypatch.setattr(m, "search", lambda words: m.refresh())
    assert "Volare" in (await ask(rig, action="play", text="volare"))["result"] and m.uia.done == [("press", "Riproduci Volare")]


def test_spotify_non_leggibile_lo_dice(worn):
    m = worn("Spotify", n("window", ""), "spotify")
    assert m.view["limited"] and "Riavvia Spotify" in m.describe()
    with pytest.raises(ToolError, match="Riavvia Spotify"):
        m.search("volare")


@pytest.mark.parametrize("app,ok", [("Spotify", True), ("Calcolatrice", True), ("Word", False), ("Microsoft Edge", False), ("KeePass", False), ("Visual Studio Code", False)])
def test_quali_app_prendono_la_maschera(app, ok):
    assert tool.can_mask(app, "x") is ok


def test_se_la_maschera_non_riesce_resta_la_finestra_vera(ctx, monkeypatch):
    ctx.masks = Masks(None, FakeUia(n("window", "")))
    monkeypatch.setattr(ctx.masks, "open", lambda app, hwnd: (_ for _ in ()).throw(ToolError("non si legge")))
    monkeypatch.setattr(apps, "installed_apps", lambda: [{"Name": "Gioco", "AppID": "g"}])
    monkeypatch.setattr(apps, "top_windows", lambda: {})
    monkeypatch.setattr(tool, "await_window", lambda *a: 5)
    monkeypatch.setattr(tool.os, "startfile", lambda x: None)
    assert "senza maschera" in TOOLS["open_app"].handler(ctx, name="gioco")


def test_le_chiavi_non_arrivano_al_modello(worn):
    m = worn("Blocco note", n("window", "", n("tab", "sk-" + "a1b2" * 8), n("document", "Editor", value="token ghp_" + "x9" * 16 + " fine")))
    text = m.describe()
    assert "a1b2" not in text and "x9x9" not in text and text.count("[chiave nascosta]") == 2 and "fine" in text


def test_aprire_un_app_non_ne_manda_il_contenuto_al_modello(worn, ctx, monkeypatch):
    m = worn("Blocco note", n("window", "", n("document", "Editor", value="caro diario")))
    monkeypatch.setattr(m, "open", lambda app, hwnd: None)
    monkeypatch.setattr(tool, "await_window", lambda *a: 5)
    monkeypatch.setattr(tool.os, "startfile", lambda x: None)
    assert "diario" not in tool.wear(ctx, "Blocco note", "id", set())


def test_nelle_playlist_il_titolo_viene_dal_pulsante(worn):
    row = n("item", "1", n("button", "Riproduci Volare di Modugno"), n("link", "Modugno"), n("link", "Sanremo"))
    m = worn("Spotify", spotify(), "spotify")
    assert m._rows(n("grid", "x", row), 5)[0] | {"play": "", "open": ""} == {"title": "Volare", "sub": "Modugno, Sanremo", "play": "", "open": ""}


def test_i_clic_della_persona_partono_subito_e_un_testo_cambiato_non_si_sovrascrive(config, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from fake_live import FakeGoogle
    from jarvis.server import create_app
    monkeypatch.setattr(engine, "user32", type("U", (), {"IsWindow": lambda s, h: 1})())
    app = create_app(config, "t", 8765, FakeGoogle(), tmp_path / "d")
    m = app.state.runner.ctx.masks
    m.uia = FakeUia(n("window", "", n("button", "Elimina"), n("document", "Editor", editable=True, value="uno")))
    m.app, m.hwnd, m.kind = "Posta", 1, "generica"
    m.refresh()
    with TestClient(app, base_url="http://127.0.0.1:8765") as web:
        with web.websocket_connect("/ws?t=t", headers={"origin": "http://127.0.0.1:8765", "host": "127.0.0.1:8765"}) as ws:
            ws.send_json({"type": "mask", "do": "press", "id": "button:Elimina"})
            ws.send_json({"type": "mask", "do": "write", "id": "document:Editor", "text": "due", "was": "altro documento"})
            while (event := ws.receive_json())["type"] != "error":
                pass
    assert "cambiato" in event["text"]
    assert ("press", "Elimina") in m.uia.done and not any(d[0] == "write" for d in m.uia.done)


# ---------- Discord e Claude

@pytest.fixture
def chatting(worn, monkeypatch):
    def make(app, tree):
        monkeypatch.setattr(FakeUia, "scrolled", lambda s, node, to_end=False: 100.0, raising=False)
        return worn(app, tree, app.lower())
    return make


def test_discord_dice_chi_parla_e_dove_ci_sono_novita(chatting):
    v = chatting("Discord", chats.discord(chats.NIGHT)).view
    assert v["title"] == "#osservazioni · Astrofili"
    assert [(m["who"], m["when"]) for m in v["messages"]] == [("Vega", "26/12/2026 21:02"), ("Altair", "26/12/2026 21:04"), ("Altair", ""), ("Rigel", "26/12/2026 21:11")]
    assert "Reply" not in str(v["messages"])
    rooms, servers = v["places"]
    assert [r["label"] for r in rooms["rows"] if r["new"]] == ["strumenti", "Vega"]
    assert [(r["label"], r["new"]) for r in servers["rows"]] == [("Astrofili", True), ("Cucina di quartiere", False)]


def test_claude_separa_le_domande_dalle_risposte(chatting):
    v = chatting("Claude", chats.claude(busy=True)).view
    assert [m["who"] for m in v["messages"]] == ["Tu", "Claude", "Tu", "Claude"]
    assert "• Aglio" in v["messages"][1]["text"] and "Copia" not in v["messages"][1]["text"]
    assert v["messages"][3]["text"].startswith("I pomodori") and v["busy"] and v["older"]


@sync
async def test_un_messaggio_parte_solo_dopo_la_conferma_e_nella_stessa_conversazione(chatting, rig, monkeypatch):
    m, sent = chatting("Discord", chats.discord(chats.NIGHT, draft="bozza mia")), []
    monkeypatch.setattr(m, "send", lambda text, to: sent.append((text, to)))
    assert not (await ask(rig, action="send", text="Arrivo"))["ok"]
    shown = str([e for e in rig.events if e["type"] == "confirm"][-1])
    assert "#osservazioni" in shown and "Arrivo" in shown and "bozza mia" in shown and not sent
    await rig.resolve(next(iter(rig.pending)), True)
    assert sent == [("Arrivo", "#osservazioni · Astrofili")]


@pytest.mark.parametrize("app,tree,text,to", [
    ("Discord", chats.discord(chats.NIGHT), "ciao", "un'altra"),
    ("Discord", chats.discord(chats.NIGHT), "/nick re", "#osservazioni · Astrofili"),
    ("Discord", chats.discord(chats.NIGHT), "a" * 1901, "#osservazioni · Astrofili"),
    ("Discord", chats.discord(chats.NIGHT), "  ", "#osservazioni · Astrofili"),
    ("Claude", chats.claude(ask=True), "sì", "Orto sul balcone")])
def test_invii_rifiutati_prima_di_toccare_la_tastiera(chatting, monkeypatch, app, tree, text, to):
    m = chatting(app, tree)
    monkeypatch.setattr(engine.keys, "_send", lambda strokes: pytest.fail("ha usato la tastiera"))
    with pytest.raises(ToolError):
        m.send(text, to)


@sync
async def test_i_permessi_di_claude_non_li_da_jarvis(chatting, rig):
    m = chatting("Claude", chats.claude(ask=True))
    assert m.view["asks"] and "solo la persona" in m.describe()
    out = await asyncio.wait_for(ask(rig, action="press", target="Consenti una volta"), 3)
    assert not out["ok"] and not m.uia.done


def test_i_messaggi_tengono_la_loro_struttura(chatting):
    v = chatting("Claude", chats.claude()).view
    blocks = v["messages"][1]["blocks"]
    assert [b["t"] for b in blocks] == ["p", "li", "li", "li", "h", "tr", "tr", "tr", "act", "p", "code"]
    assert blocks[9]["runs"] == [["", "Ho salvato il promemoria in "], ["code", "orto.txt"], ["", ", così lo ritrovi."]]
    assert blocks[5]["runs"][1] == ["", "Mese"] and "aglio: 12 gennaio\nfave" in blocks[10]["runs"][0][1]


def test_paragrafi_vicini_restano_uniti_e_lontani_si_dividono():
    page = chats_engine.Page()
    page.text("Prima riga.", (0, 0, 90, 20))
    page.text("Continua qui.", (0, 21, 90, 20))
    page.text("altro paragrafo", (0, 60, 90, 20))
    assert len(page.done()) == 2


def test_la_conversazione_aperta_e_segnata_nell_elenco(chatting):
    v = chatting("Discord", chats.discord(chats.NIGHT)).view
    assert [r["label"] for p in v["places"] for r in p["rows"] if r["on"]] == ["osservazioni"]
