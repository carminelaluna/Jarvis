import asyncio
from datetime import datetime, timedelta

import pytest

from jarvis.registry import CONFIRM_SECONDS, TOOLS, ToolError
from jarvis.store import JsonList
from jarvis.tools import apps, daily, files, system

run = asyncio.run


def use(name, ctx, **args):
    return TOOLS[name].handler(ctx, **args)


# Conferme

@pytest.fixture
def commands(monkeypatch):
    done = []
    monkeypatch.setattr(system, "powershell", lambda c, t=0: done.append(c) or "ok")
    return done


def test_rischioso_non_parte_senza_un_si(rig, commands):
    out = run(rig.call("run_command", {"command": "del tutto"}))
    assert out["status"] == "in_attesa_di_conferma" and commands == []
    assert "del tutto" in rig.events[-1]["text"]


def test_il_modello_non_puo_confermarsi_da_solo(rig, commands):
    out = run(rig.call("run_command", {"command": "x", "confirmed": True}))
    assert not out["ok"] and commands == [] and not rig.pending


def test_si_no_e_doppio_clic(rig, commands):
    async def go():
        await rig.call("run_command", {"command": "uno"})
        key = next(iter(rig.pending))
        await rig.resolve(key, True)
        await rig.resolve(key, True)
        await rig.call("run_command", {"command": "due"})
        await rig.resolve(next(iter(rig.pending)), False)
        await rig.resolve("inventata", True)
    run(go())
    assert commands == ["uno"]
    assert "Confermato" in rig.told[0] and "annullato" in rig.told[1]


def test_conferma_scaduta(rig, commands):
    async def go():
        await rig.call("run_command", {"command": "tardi"})
        key, p = next(iter(rig.pending.items()))
        p.at -= CONFIRM_SECONDS + 1
        await rig.resolve(key, True)
    run(go())
    assert commands == [] and "scaduta" in rig.told[0]


@pytest.mark.parametrize("action,needs", [("lock", False), ("sleep", True), ("shutdown", True), ("restart", True)])
def test_alimentazione(ctx, action, needs):
    assert bool(TOOLS["power"].confirm(ctx, action=action)) is needs


@pytest.mark.parametrize("name,args", [
    ("inesistente", {}), ("power", {}), ("power", {"action": "esplodi"}), ("volume", {"action": "set", "level": "alto"}),
    ("volume", {"action": "set", "level": True}), ("weather", {"altro": 1})])
def test_argomenti_sbagliati(rig, name, args):
    assert run(rig.call(name, args))["ok"] is False


def test_un_guasto_imprevisto_si_dice(rig, monkeypatch):
    monkeypatch.setattr(TOOLS["now"], "handler", lambda ctx: 1 / 0)
    out = run(rig.call("now", {}))
    assert out["ok"] is False and rig.events[-1]["status"] == "error"


# File

def test_fuori_dalle_cartelle_personali(home, tmp_path):
    (tmp_path / "segreto.txt").write_text("x")
    for path in ("download/../segreto.txt", str(tmp_path / "segreto.txt"), "C:\\Windows\\win.ini", "../x", "\\\\server\\x"):
        with pytest.raises(ToolError):
            files.locate(path)


def test_sposta_e_annulla(ctx, home):
    (home / "a.txt").write_text("ciao")
    (home / "sub").mkdir()
    use("manage_file", ctx, action="move", path="download/a.txt", destination="download/sub")
    assert (home / "sub/a.txt").exists() and not (home / "a.txt").exists()
    use("undo", ctx)
    assert (home / "a.txt").read_text() == "ciao"


def test_non_sovrascrive(ctx, home):
    (home / "a.txt").write_text("a")
    (home / "b.txt").write_text("b")
    for action, dest in (("rename", "b.txt"), ("copy", "download/b.txt"), ("rename", "..\\b.txt")):
        with pytest.raises(ToolError):
            use("manage_file", ctx, action=action, path="download/a.txt", destination=dest)
    assert (home / "b.txt").read_text() == "b"


def test_rinomina_tiene_estensione(ctx, home):
    (home / "a.pdf").write_text("x")
    use("manage_file", ctx, action="rename", path="download/a.pdf", destination="fattura")
    assert (home / "fattura.pdf").exists()


def test_cestino_e_programmi_chiedono(ctx, home):
    for name in ("a.txt", "a.exe", "a.PDF", "a.lnk"):
        (home / name).write_text("x")
    assert "a.txt" in TOOLS["manage_file"].confirm(ctx, action="trash", path="download/a.txt")
    assert TOOLS["open_file"].confirm(ctx, path="download/a.exe")
    assert TOOLS["open_file"].confirm(ctx, path="download/a.lnk")
    assert TOOLS["open_file"].confirm(ctx, path="download/a.PDF") is None
    with pytest.raises(ToolError):
        TOOLS["manage_file"].confirm(ctx, action="trash", path="download")


def test_cerca(ctx, home):
    (home / "Fattura luglio.pdf").write_text("x")
    assert "Fattura luglio.pdf" in use("find_files", ctx, query="luglio fattura")
    assert use("find_files", ctx, query="niente") == "Nessun file trovato."


# App e siti

def test_riconosce_le_app():
    names = ["Spotify", "Google Chrome", "Blocco note", "Word", "WordPad", "Impostazioni di avvio"]
    assert apps.match("spotifi", names) == ["Spotify"]
    assert apps.match("word", names)[0] == "Word"
    assert apps.match("chrome", names) == ["Google Chrome"]
    assert apps.match("", names) == [] and apps.match("photoshop", names) == []


@pytest.mark.parametrize("url", ["file:///C:/Windows", "javascript:alert(1)", "ms-settings://x", "", "http://", "http://[x"])
def test_solo_siti_web(ctx, monkeypatch, url):
    monkeypatch.setattr(apps.os, "startfile", lambda u: pytest.fail(u))
    with pytest.raises(ToolError):
        use("open_website", ctx, url=url)


def test_ricerca_sul_sito(ctx, monkeypatch):
    seen = []
    monkeypatch.setattr(apps.os, "startfile", seen.append)
    use("open_website", ctx, site="youtube", query="ac/dc & co")
    assert seen == ["https://www.youtube.com/results?search_query=ac%2Fdc+%26+co"]


# Promemoria e memoria

def test_promemoria(ctx):
    use("reminder", ctx, action="add", text="tè", minutes=5)
    assert daily.due(ctx.reminders, datetime.now()) == []
    late = datetime.now() + timedelta(minutes=6)
    assert [r["text"] for r in daily.due(ctx.reminders, late)] == ["tè"]
    assert daily.due(ctx.reminders, late) == []
    for bad in ({"at": "domani"}, {"at": "2020-01-01T10:00"}, {}, {"minutes": 1e30}):
        with pytest.raises(ToolError):
            use("reminder", ctx, action="add", **bad)


def test_memoria_resta_e_si_cancella(ctx, tmp_path):
    use("memory", ctx, action="remember", fact="Beve il caffè amaro")
    use("memory", ctx, action="remember", fact="beve il caffè amaro")
    again = JsonList(tmp_path / "m.json")
    assert [m["fact"] for m in again.all()] == ["Beve il caffè amaro"]
    use("memory", ctx, action="forget", id=1)
    assert JsonList(tmp_path / "m.json").all() == []


def test_archivio_rovinato_viene_conservato(tmp_path):
    (tmp_path / "m.json").write_text("{rotto")
    assert JsonList(tmp_path / "m.json").all() == []
    assert len(list(tmp_path.glob("m.rovinato-*"))) == 1
