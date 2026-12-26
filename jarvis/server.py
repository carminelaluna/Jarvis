"""Il ponte fra la finestra e il cervello. Risponde solo a questo computer e solo alla propria pagina."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response

from . import tools  # noqa: F401
from .brain import Brain
from .config import DATA, PORT, WEB, Config
from .panels import PANELS, Panels, player
from .providers import PROVIDERS
from .registry import Context, Runner, ToolError
from .store import JsonList
from .tools import theme
from .tools.browser import Browser
from .tools.daily import due, weather_panel
from .tools.system import telemetry
from .wake import WakeListener

log = logging.getLogger("jarvis.server")
FILES = {"": "index.html", "style.css": "style.css", "app.js": "app.js", "orb.js": "orb.js",
         "mic-worklet.js": "mic-worklet.js", "icon.svg": "icon.svg",
         "instruments.js": "instruments.js", "panels.js": "panels.js"}
# Quello che i pulsanti dei pannelli possono chiedere. Le conferme valgono come per la voce.
BUTTONS = {"notes", "reminder", "windows", "media", "volume", "open_file", "open_website", "theme"}


class Hub:
    """Le finestre collegate. Ogni finestra ha la sua coda, così una lenta non ferma le altre."""

    def __init__(self):
        self.clients: set[asyncio.Queue] = set()
        self.state: dict[str, dict] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.confirms: dict[str, dict] = {}

    def emit(self, event: dict) -> None:
        if event["type"] in ("status", "mic", "wake_word", "weather"):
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

    def _put(self, item) -> None:
        for queue in self.clients:
            queue.put_nowait(item)


def create_app(config: Config | None = None, token: str | None = None, port: int = PORT,
               connect=None, data=DATA, on_empty=None, listener=WakeListener) -> FastAPI:
    config = config or Config()
    token = token or secrets.token_urlsafe(32)
    hosts = {f"127.0.0.1:{port}"}
    origins = {f"http://{h}" for h in hosts}
    hub = Hub()
    memory, reminders = JsonList(data / "memory.json"), JsonList(data / "reminders.json")
    ctx = Context(config, memory, reminders, notes=JsonList(data / "notes.json"), browser=Browser(data / "browser"))
    # Gli strumenti lavorano in altri fili: gli eventi tornano nel ciclo principale.
    panels = ctx.panels = Panels(ctx, lambda event: hub.loop.call_soon_threadsafe(hub.emit, event))
    runner = Runner(ctx, hub.emit, lambda text: brain.say(text))
    brain = Brain(config, runner, memory, hub.emit, hub._put, connect)

    def set_wake(on: bool) -> None:
        brain.wake_word = on
        wake.reset()
        hub.emit({"type": "wake_word", "on": on})

    def woken() -> None:
        # Fra il riconoscimento e questo momento la persona può aver già aperto o disattivato il microfono.
        if not brain.wake_word or brain.mic:
            return
        heard = wake.recent()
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

    async def clock():
        empty_since, opened = time.monotonic(), False
        while True:
            await asyncio.sleep(1)
            try:
                runner.expire()
                # Senza una finestra aperta il promemoria resta in attesa, invece di suonare a vuoto.
                for item in due(reminders, datetime.now()) if hub.clients else []:
                    hub.emit({"type": "reminder", "text": item["text"]})
                    if config.has_key:
                        brain.say(f"[SISTEMA] È l'ora di questo promemoria ({item['at']}), avvisa la persona: {item['text']}")
                if hub.clients:
                    coming = min(reminders.all(), key=lambda r: r["at"], default=None)
                    hub.emit({"type": "telemetry", **telemetry(), "reminder": coming, "theme": theme.BACKUP.exists()})
                    empty_since, opened = time.monotonic(), True
                elif on_empty and time.monotonic() - empty_since > (6 if opened else 90):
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

    @asynccontextmanager
    async def lifespan(app):
        loop = hub.loop = asyncio.get_running_loop()
        set_wake(config["JARVIS_WAKE"] == "1")
        ctx.standby = lambda: loop.call_soon_threadsafe(brain.set_mic, False)
        jobs = [asyncio.create_task(brain.run()), asyncio.create_task(clock()), asyncio.create_task(sky()),
                asyncio.create_task(panels.run(lambda: bool(hub.clients)))]
        yield
        player.stop()
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token, app.state.brain, app.state.hub, app.state.runner = token, brain, hub, runner

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Un sito che punta il proprio dominio a 127.0.0.1 arriva qui con un altro Host.
        if request.headers.get("host") not in hosts:
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            f"default-src 'self'; connect-src 'self' ws://127.0.0.1:{port}; "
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
        return {"type": "settings", "has_key": config.has_key, "city": config["JARVIS_CITY"],
                "provider": config["JARVIS_PROVIDER"], "providers": {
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
                    if brain.mic:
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

    async def command(msg: dict) -> None:
        kind = msg.get("type")
        if kind == "mic":
            wake.reset()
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
        elif kind == "use" and msg.get("tool") in BUTTONS and isinstance(msg.get("args"), dict):
            later(runner.call(msg["tool"], msg["args"]))

    return app
