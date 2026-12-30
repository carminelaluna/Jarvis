"""Il ponte fra la finestra e il cervello. Risponde solo a questo computer e solo alla propria pagina."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Callable

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response

from . import autostart, tools  # noqa: F401
from .alerts import Alerts, may_speak
from .away import Away
from .brain import Brain
from .clips import Clips
from .config import DATA, PORT, WEB, Config
from .dictation import Dictation
from .duck import Duck
from .masks import Masks, restart_spotify
from .panels import PANELS, Panels, Player, player
from .providers import PROVIDERS
from .registry import Context, Runner, ToolError
from .store import JsonList
from .tools import theme
from .tools.browser import Browser
from .tools.daily import briefing, due, rain_soon, weather_panel
from .tools.routines import PREFERENCES
from .tools.watches import ready
from .tools.system import telemetry
from .wake import WakeListener

log = logging.getLogger("jarvis.server")
FILES = {"": "index.html", "style.css": "style.css", "app.js": "app.js", "orb.js": "orb.js",
         "mic-worklet.js": "mic-worklet.js", "icon.svg": "icon.svg",
         "instruments.js": "instruments.js", "panels.js": "panels.js", "menu.js": "menu.js", "mask.js": "mask.js"}
# Quello che i pulsanti dei pannelli possono chiedere. Le conferme valgono come per la voce.
BUTTONS = {"notes", "reminder", "windows", "media", "volume", "open_file", "open_website", "theme", "browser", "routine", "preference", "watch", "dictation", "clipboard", "personality"}


class Hub:
    """Le finestre collegate. Ogni finestra ha la sua coda, così una lenta non ferma le altre."""

    def __init__(self):
        self.clients: set[asyncio.Queue] = set()
        self.state: dict[str, dict] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.confirms: dict[str, dict] = {}
        self.unseen: Callable[[dict], None] = lambda event: None      # cosa fare di un messaggio se non c'è nessuna finestra

    def emit(self, event: dict) -> None:
        if event["type"] in ("status", "mic", "wake_word", "weather", "dictation"):
            self.state[event["type"]] = event
        elif event["type"] == "panel":
            self.state["panel:" + event["name"]] = event
        elif event["type"] == "panel_closed":
            self.state.pop("panel:" + event["name"], None)
        elif event["type"] == "confirm":
            self.confirms[event["id"]] = event
        elif event["type"] == "confirm_closed":
            self.confirms.pop(event["id"], None)
        self._put(json.dumps(event, ensure_ascii=False))
        if not self.clients:
            self.unseen(event)

    def _put(self, item) -> None:
        for queue in self.clients:
            queue.put_nowait(item)


def create_app(config: Config | None = None, token: str | None = None, port: int = PORT,
               connect=None, data=DATA, on_empty=None, listener=WakeListener,
               shell=None, microphone=None) -> FastAPI:
    config = config or Config()
    token = token or secrets.token_urlsafe(32)
    hosts = {f"127.0.0.1:{port}"}
    origins = {f"http://{h}" for h in hosts}
    hub = Hub()
    memory, reminders = JsonList(data / "memory.json"), JsonList(data / "reminders.json")
    ctx = Context(config, memory, reminders, notes=JsonList(data / "notes.json"), browser=Browser(data / "browser"),
                  routines=JsonList(data / "routines.json"))
    ctx.masks = Masks(Player("Spotify"))
    # Gli strumenti lavorano in altri fili: gli eventi tornano nel ciclo principale.
    panels = ctx.panels = Panels(ctx, lambda event: hub.loop.call_soon_threadsafe(hub.emit, event))
    runner = Runner(ctx, hub.emit, lambda text: brain.say(text))

    def from_brain(event: dict) -> None:
        if event["type"] == "mic" and config["JARVIS_DUCK"] == "1":
            duck.set(event["on"])
        hub.emit(event)
    brain = Brain(config, runner, memory, from_brain, hub._put, connect, JsonList(data / "conversations.json"))
    keeper, alerts = theme.Keeper(), Alerts(data / "alerts.json")
    ducker, ctx.clips, dictation = Duck(data / "volumi.json", data / "finestra"), Clips(), Dictation(hub.emit)

    class duck:     # parlare con l'audio di Windows può richiedere un attimo: mai nel ciclo principale
        @staticmethod
        def set(low: bool) -> None:
            later(asyncio.to_thread(ducker.set, low))

    def dictate(on: bool) -> None:
        if on:
            brain.set_mic(False)
            wake.reset()
        dictation.set(on)
        away.tick()
        if on and not hub.clients and away.stays:
            shell.notify("Dettatura", "Parla: scrivo nel programma aperto. Per finire di' «fine dettatura».")
    ctx.dictate = lambda on: hub.loop.call_soon_threadsafe(dictate, on)

    def restyle(style: str) -> None:
        config.save(JARVIS_STYLE=style)
        brain.settings_changed()
        hub.emit(public_settings())
    ctx.restyle = lambda style: hub.loop.call_soon_threadsafe(restyle, style)
    app_state = {"dictate": lambda: dictate(not dictation.on)}

    def call_tool(name: str, args: dict) -> dict:
        return asyncio.run_coroutine_threadsafe(runner.call(name, args), hub.loop).result(60)
    ctx.call = call_tool

    def prefer(name: str, on: bool) -> None:
        if name == "autostart":
            try:
                autostart.set(on)
            except OSError as e:
                hub.emit({"type": "error", "text": f"Windows non mi lascia cambiare l'avvio automatico: {e}"})
                return
        config.save(**{PREFERENCES[name]: "1" if on else "0"})
        if name == "frames":
            keeper.set(on)
        elif name == "clipboard":
            ctx.clips.set(on)
        elif name == "duck" and not on:
            duck.set(False)
        elif name == "diary" and not on:
            brain.forget_talks()
        hub.emit(public_settings())
    ctx.prefer = lambda name, on: hub.loop.call_soon_threadsafe(prefer, name, on)

    def set_wake(on: bool) -> None:
        brain.wake_word = on
        wake.reset()
        hub.emit({"type": "wake_word", "on": on})

    def woken() -> None:
        # Fra il riconoscimento e questo momento la persona può aver già aperto o disattivato il microfono.
        if not brain.wake_word or brain.mic or dictation.on:
            return
        heard = wake.recent()
        if not hub.clients:
            if away.stays:
                away.call(heard)
            return
        hub.emit({"type": "woken"})
        brain.set_mic(True)
        for pcm in heard:
            brain.hear(pcm)

    def wake_failed(reason: str) -> None:
        set_wake(False)
        hub.emit({"type": "error", "text": f"Attivazione a voce non disponibile: {reason}"})

    def on_loop(fn):
        return lambda *args: hub.loop.call_soon_threadsafe(fn, *args)

    wake = listener(on_loop(woken), on_loop(wake_failed))
    away = Away(config, hub, brain, wake, dictation, shell, microphone)
    hub.unseen = away.tell

    async def clock():
        empty_since, opened = time.monotonic(), False
        while True:
            await asyncio.sleep(1)
            try:
                runner.expire()
                away.tick()
                # Se nessuno può vederlo il promemoria resta in attesa, invece di suonare a vuoto.
                for item in due(reminders, datetime.now()) if hub.clients or away.stays else []:
                    hub.emit({"type": "reminder", "text": item["text"]})
                    if config.has_key and hub.clients:
                        brain.say(f"[SISTEMA] È l'ora di questo promemoria ({item['at']}), avvisa la persona: {item['text']}")
                if hub.clients:
                    coming = min(reminders.all(), key=lambda r: r["at"], default=None)
                    hub.emit({"type": "telemetry", **telemetry(), "reminder": coming, "theme": theme.BACKUP.exists()})
                    empty_since, opened = time.monotonic(), True
                elif on_empty and not away.stays and time.monotonic() - empty_since > (6 if opened else 90):
                    on_empty()
            except Exception:
                log.exception("Controllo periodico")

    refresh = asyncio.Event()

    async def sky():
        """Il meteo del pannello: ogni venti minuti, e subito quando cambia la città."""
        while True:
            refresh.clear()
            pause = 1200
            if config["JARVIS_CITY"]:
                try:
                    hub.emit(await asyncio.to_thread(weather_panel, config["JARVIS_CITY"]))
                except ToolError as e:
                    hub.emit({"type": "weather", "city": config["JARVIS_CITY"], "error": str(e)})
                    pause = 120
                except Exception:
                    log.exception("Meteo del pannello")
            else:
                hub.emit({"type": "weather", "city": ""})
            try:
                await asyncio.wait_for(refresh.wait(), pause)
            except asyncio.TimeoutError:
                pass

    async def heed():
        """Gli avvisi spontanei: guarda ogni minuto, parla solo se non disturba."""
        turn, rain = 0, ""
        while True:
            await asyncio.sleep(5 if turn == 0 else 60)
            turn += 1
            if config["JARVIS_ALERTS"] != "1" or not (hub.clients or away.stays):
                continue
            try:
                if turn % 20 == 1:
                    city = config["JARVIS_CITY"]
                    try:
                        rain = await asyncio.to_thread(rain_soon, city) if city else ""
                    except ToolError:
                        rain = ""
                for name, text in alerts.check(datetime.now(), telemetry(), rain, bool(hub.clients)):
                    hub.emit({"type": "alert", "text": text})
                    if not config.has_key or not hub.clients or not may_speak(datetime.now()):
                        continue
                    for _ in range(12):
                        if not brain.talking:
                            break
                        await asyncio.sleep(5)
                    if name == "buongiorno":
                        facts = await asyncio.to_thread(briefing, ctx)
                        brain.say("[SISTEMA] Primo incontro della giornata. Dai il buongiorno e riassumi in due o tre frasi solo ciò che "
                                  f"conta oggi:\n{facts}")
                    else:
                        brain.say(f"[SISTEMA] Avviso spontaneo: dillo in una frase breve, senza chiedere altro. {text}")
            except Exception:
                log.exception("Avvisi")

    async def look_out():
        """Le cose da tenere d'occhio, un'occhiata ogni sei secondi."""
        while True:
            await asyncio.sleep(6)
            for w in list(ctx.watches) if hub.clients or away.stays else []:
                try:
                    if (text := await asyncio.to_thread(ready, w)) and w in ctx.watches:
                        ctx.watches.remove(w)
                        hub.emit({"type": "alert", "text": text})
                        if config.has_key and hub.clients and may_speak(datetime.now()):
                            brain.say(f"[SISTEMA] È successo quello che la persona aspettava, diglielo in una frase: {text}")
                except Exception:
                    log.exception("Controllo di %s", w["label"])

    @asynccontextmanager
    async def lifespan(app):
        loop = hub.loop = asyncio.get_running_loop()
        set_wake(config["JARVIS_WAKE"] == "1")
        ctx.standby = lambda: loop.call_soon_threadsafe(brain.set_mic, False)
        jobs = [asyncio.create_task(brain.run()), asyncio.create_task(clock()), asyncio.create_task(sky()),
                asyncio.create_task(panels.run(lambda: bool(hub.clients))), asyncio.create_task(heed()), asyncio.create_task(look_out())]
        keeper.set(config["JARVIS_FRAMES"] == "1")
        ctx.clips.set(config["JARVIS_CLIPBOARD"] == "1")
        duck.set(False)     # se l'ultima volta si è chiuso male, i volumi tornano com'erano
        yield
        brain.save_talk()
        keeper.set(False)
        ctx.clips.set(False)
        await asyncio.to_thread(ducker.set, False)
        player.stop()
        await asyncio.to_thread(ctx.masks.release)
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token, app.state.brain, app.state.hub, app.state.runner = token, brain, hub, runner
    app.state.dictate, app.state.away = app_state["dictate"], away

    def toggle_wake() -> None:
        on = not brain.wake_word
        config.save(JARVIS_WAKE="1" if on else "0")
        set_wake(on)
        away.tick()
    app.state.toggle_wake = toggle_wake

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Un sito che punta il proprio dominio a 127.0.0.1 arriva qui con un altro Host.
        if request.headers.get("host") not in hosts:
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; img-src 'self' data:; connect-src 'self' ws://127.0.0.1:{port}; "
            f"frame-src https://www.openstreetmap.org; frame-ancestors 'none'; base-uri 'none'")
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def allowed(origin, given) -> bool:
        return origin in origins and secrets.compare_digest((given or "").encode(), token.encode())

    @app.get("/{name}")
    async def page(name: str):
        return FileResponse(WEB / FILES[name]) if name in FILES else Response(status_code=404)

    @app.get("/")
    async def index():
        return FileResponse(WEB / FILES[""])

    @app.post("/settings")
    async def settings(request: Request):
        if not allowed(request.headers.get("origin"), request.headers.get("x-jarvis-token")):
            return Response(status_code=403)
        body = await request.json()
        before = config["JARVIS_PROVIDER"]
        chosen = body.get("provider", before)
        if chosen not in PROVIDERS:
            return JSONResponse({"error": "Servizio sconosciuto"}, 400)
        provider = PROVIDERS[chosen]
        names = {"key": provider.key, "city": "JARVIS_CITY", "voice": provider.voice}
        changes = {names[k]: v for k, v in body.items() if names.get(k) and isinstance(v, str)}
        if not changes.get(provider.key):
            changes.pop(provider.key, None)     # campo vuoto = tieni la chiave di prima
        try:
            config.save(JARVIS_PROVIDER=chosen, **changes)
            brain.settings_changed(chosen != before)
            refresh.set()
        except ValueError as e:
            return JSONResponse({"error": str(e)}, 400)
        return public_settings()

    def public_settings() -> dict:
        return {"type": "settings", "style": config["JARVIS_STYLE"], "has_key": config.has_key, "city": config["JARVIS_CITY"],
                "provider": config["JARVIS_PROVIDER"], "prefs": {n: config[k] == "1" for n, k in PREFERENCES.items()}, "providers": {
                    name: {"has_key": bool(config[p.key]), "voices": p.voices, "voice": config[p.voice] if p.voice else ""}
                    for name, p in PROVIDERS.items()}}

    @app.websocket("/ws")
    async def socket(ws: WebSocket):
        if ws.headers.get("host") not in hosts or not allowed(ws.headers.get("origin"), ws.query_params.get("t")):
            await ws.close(1008)
            return
        await ws.accept()
        queue: asyncio.Queue = asyncio.Queue()
        for event in [public_settings(), *hub.state.values(), *hub.confirms.values()]:
            queue.put_nowait(json.dumps(event, ensure_ascii=False))
        hub.clients.add(queue)
        away.joined()

        async def push():
            while True:
                item = await queue.get()
                await (ws.send_bytes(item) if isinstance(item, bytes) else ws.send_text(item))

        sender = asyncio.create_task(push())
        try:
            while True:
                frame = await ws.receive()
                if frame["type"] == "websocket.disconnect":
                    break
                if frame.get("bytes"):
                    away.window_heard()
                    if dictation.on:
                        dictation.feed(frame["bytes"])
                    elif brain.mic:
                        brain.hear(frame["bytes"])
                    elif brain.wake_word:
                        wake.feed(frame["bytes"])
                elif frame.get("text"):
                    await command(json.loads(frame["text"]))
        except (WebSocketDisconnect, json.JSONDecodeError, RuntimeError):
            pass
        finally:
            sender.cancel()
            hub.clients.discard(queue)
            if not hub.clients:
                brain.set_mic(False)
                dictation.set(False)
                away.left()

    background: set[asyncio.Task] = set()

    def later(work) -> None:
        task = asyncio.ensure_future(work)
        background.add(task)
        task.add_done_callback(background.discard)

    def show_panel(name: str, about: str, big: bool) -> None:
        try:
            panels.show(name, about, big)
        except ToolError:
            pass    # il motivo è già scritto nel pannello

    def touch(msg: dict) -> None:
        """La persona usa la maschera con le sue mani: qui non servono conferme, e il modello da qui non passa."""
        masks, do, text = ctx.masks, msg.get("do"), str(msg.get("text", ""))[:20000]
        try:
            node = masks.nodes.get(str(msg.get("id")))
            if do == "search":
                masks.search(text)
            elif do == "send":
                masks.send(text, str(msg.get("was")))
                hub.loop.call_soon_threadsafe(hub.emit, {"type": "mask_sent"})
            elif do == "latest":
                masks.latest()
            elif do == "real":
                masks.show_real()
                return panels.close("app")
            elif do == "restart" and masks.kind == "spotify":
                app, hwnd = masks.app, masks.hwnd
                hub.loop.call_soon_threadsafe(hub.emit, {"type": "alert", "text": "Riavvio Spotify, un momento."})
                restart_spotify(hwnd)
                masks.open(app, tools.masks.await_window(app, set(), exe="spotify.exe"))
            elif node is None:
                raise ToolError("L'app è cambiata nel frattempo: riprova.")
            elif do == "write":
                if node.kind == "document" and msg.get("was") != node.shown:
                    raise ToolError("Il testo nell'app nel frattempo è cambiato: non ho scritto niente.")
                masks.write(node, text)
                masks.settle()
            elif do == "press":
                masks.press(node)
                masks.settle()
            panels.load("app")
        except ToolError as e:
            hub.loop.call_soon_threadsafe(hub.emit, {"type": "error", "text": str(e)})

    async def command(msg: dict) -> None:
        kind = msg.get("type")
        if kind == "mic":
            wake.reset()
            dictation.set(False)
            brain.set_mic(bool(msg.get("on")))
        elif kind == "wake_word":
            on = msg.get("on") is True
            if on and wake.failed:
                hub.emit({"type": "error", "text": "Attivazione a voce non disponibile: riavvia Jarvis."})
                return
            config.save(JARVIS_WAKE="1" if on else "0")
            set_wake(on)
        elif kind == "text" and str(msg.get("text", "")).strip():
            brain.say(str(msg["text"]).strip()[:4000])
        elif kind == "confirm":
            # In un compito a parte: un comando lungo non deve bloccare il microfono.
            later(runner.resolve(str(msg.get("id")), msg.get("ok") is True))
        elif kind == "panel" and msg.get("name") in PANELS:
            if msg.get("on") is True:
                later(asyncio.to_thread(show_panel, msg["name"], str(msg.get("about", ""))[:200], msg.get("big") is True))
            else:
                panels.close(msg["name"])
        elif kind == "mask":
            later(asyncio.to_thread(touch, msg))
        elif kind == "use" and msg.get("tool") in BUTTONS and isinstance(msg.get("args"), dict):
            later(runner.call(msg["tool"], msg["args"]))

    return app
