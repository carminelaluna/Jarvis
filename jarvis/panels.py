"""I pannelli che si aprono nella finestra. Ognuno è una funzione che restituisce dati veri; la pagina li disegna."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from xml.etree import ElementTree

import httpx
import psutil

from .registry import ToolError
from .tools import apps, daily, files

log = logging.getLogger("jarvis.panels")
WEB = {"User-Agent": "JarvisDesktop/1.0"}


def agenda(ctx, arg):
    return {"items": sorted(ctx.reminders.all(), key=lambda r: r["at"]), "watching": [{"id": w["id"], "label": w["label"]} for w in ctx.watches]}


def notes(ctx, arg):
    return {"items": ctx.notes.all()}


def routines(ctx, arg):
    from .tools.routines import describe
    return {"items": [{"name": r["name"], "steps": [describe(s) for s in r["steps"]]} for r in ctx.routines.all()]}


def clips(ctx, arg):
    return {"on": ctx.clips.on, "items": [{**c, "text": c["text"][:300]} for c in ctx.clips.items]}


def app(ctx, arg):
    return ctx.masks.refresh()


def forecast(ctx, arg):
    city = arg or ctx.config["JARVIS_CITY"]
    if not city:
        raise ToolError("Manca la città: impostala, oppure chiedi «mostra il meteo di Bologna».")
    place, _, d = daily.forecast(city, 7)
    return {"place": place["name"], "days": [
        {"day": day, "code": d["weather_code"][i], "text": daily.WEATHER.get(d["weather_code"][i], "variabile"),
         "min": d["temperature_2m_min"][i], "max": d["temperature_2m_max"][i],
         "rain": d["precipitation_probability_max"][i]} for i, day in enumerate(d["time"])]}


def processes(ctx, arg):
    use: dict[str, list[float]] = {}
    for p in psutil.process_iter(["name", "cpu_percent", "memory_info"]):
        if p.info["memory_info"] and p.pid:
            row = use.setdefault(p.info["name"], [0, 0])
            row[0] += (p.info["cpu_percent"] or 0) / (psutil.cpu_count() or 1)
            row[1] += p.info["memory_info"].rss
    top = sorted(use.items(), key=lambda x: (-round(x[1][0]), -x[1][1]))[:10]
    return {"items": [{"name": n.removesuffix(".exe"), "cpu": round(c, 1), "mb": round(m / 1e6)} for n, (c, m) in top]}


def windows(ctx, arg):
    return {"items": list(apps.open_windows())}


def disks(ctx, arg):
    found = []
    for part in psutil.disk_partitions():
        try:
            use = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue    # lettore vuoto
        found.append({"name": part.mountpoint, "percent": use.percent, "free": round(use.free / 1e9), "total": round(use.total / 1e9)})
    net = psutil.net_io_counters()
    return {"items": found, "down": round(net.bytes_recv / 1e9, 1), "up": round(net.bytes_sent / 1e9, 1)}


class Player:
    """Il brano in riproduzione, letto da Windows con un solo PowerShell che resta acceso finché serve."""

    SCRIPT = r"""
$ErrorActionPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function W($o,$t){$k=$as.MakeGenericMethod($t).Invoke($null,@($o));[void]$k.Wait(3000);$k.Result}
$M=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
# PowerShell non distingue le maiuscole: $P e $p sarebbero la stessa variabile.
$props=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$m=W ($M::RequestAsync()) $M
[void][Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$read=[IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead',[type[]]@([Windows.Storage.Streams.IInputStream,Windows.Storage.Streams,ContentType=WindowsRuntime]))
while(Get-Process -Id PARENT){
 if('APP'){$s=$m.GetSessions()|?{$_.SourceAppUserModelId -match 'APP'}|Select-Object -First 1}else{$s=$m.GetCurrentSession()}; $r=@{}
 if($s){$p=W ($s.TryGetMediaPropertiesAsync()) $props;$t=$s.GetTimelineProperties()
  $r=@{title=$p.Title;artist=$p.Artist;playing=($s.GetPlaybackInfo().PlaybackStatus -eq 'Playing');pos=[int]$t.Position.TotalSeconds;len=[int]$t.EndTime.TotalSeconds}
  if($r.playing -and $r.len){$r.pos=[Math]::Min($r.len,[Math]::Max(0,[int]($r.pos+([DateTimeOffset]::Now-$t.LastUpdatedTime).TotalSeconds)))}
  if('APP'){if("$($p.Title)$($p.Artist)" -ne $seen -or !$cover){$seen="$($p.Title)$($p.Artist)";$cover='';if($p.Thumbnail){
    $x=W ($p.Thumbnail.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime])
    $b=New-Object IO.MemoryStream;$i=$read.Invoke($null,@($x));$i.CopyTo($b);$i.Dispose();$a=$b.ToArray()
    if($a.Length -gt 99 -and $a.Length -lt 900000){$cover="data:image/$(if($a[0] -eq 137){'png'}else{'jpeg'});base64,"+[Convert]::ToBase64String($a)}}}
   $r.cover=$cover}}
 [Console]::WriteLine(($r|ConvertTo-Json -Compress)); Start-Sleep -Milliseconds 1500
}"""

    def __init__(self, app: str = ""):
        self.app = app      # vuoto = il lettore che sta suonando adesso
        self.process = None
        self.latest: dict = {}
        self.first = threading.Event()

    def now(self) -> dict:
        if self.process is None or self.process.poll() is not None:
            self.first.clear()
            self.process = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", self.SCRIPT.replace("PARENT", str(psutil.Process().pid)).replace("APP", self.app)],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW)
            threading.Thread(target=self._read, args=[self.process], daemon=True).start()
        self.first.wait(8)
        return self.latest

    def _read(self, process) -> None:
        for line in process.stdout:
            try:
                self.latest = json.loads(line)
                self.first.set()
            except ValueError:
                continue

    def stop(self) -> None:
        if self.process:
            self.process.terminate()
        self.process, self.latest = None, {}


player = Player()


def music(ctx, arg):
    from .tools.system import volume
    try:
        level = int("".join(c for c in volume(ctx, "get") if c.isdigit()))
    except Exception:
        level = None    # nessun altoparlante collegato
    return {**player.now(), "volume": level}


def recent(ctx, arg):
    hits, _ = files.search(arg)
    return {"items": [{"name": Path(p).name, "path": p, "folder": Path(p).parent.name, "at": datetime.fromtimestamp(t).isoformat()}
                      for t, p in hits[:20]]}


_ANSA = "https://www.ansa.it/sito/notizie/{0}/{0}_rss.xml"
FEEDS = {"": ("ANSA", "https://www.ansa.it/sito/ansait_rss.xml"), "inglese": ("BBC", "https://feeds.bbci.co.uk/news/rss.xml"),
         **{t: ("ANSA", _ANSA.format(t)) for t in ("mondo", "economia", "sport", "tecnologia", "cultura")}}


def news(ctx, arg):
    topic = arg.lower().strip()
    if topic not in FEEDS:
        raise ToolError(f"Ho questi temi: {', '.join(t for t in FEEDS if t)}. Per il resto cerca sul web.")
    source, url = FEEDS[topic]
    try:
        raw = httpx.get(url, headers=WEB, timeout=10, follow_redirects=True).raise_for_status().content
        # Un documento con entità proprie non è una rassegna normale: potrebbe gonfiarsi fino a bloccare il computer.
        if len(raw) > 2_000_000 or b"<!ENTITY" in raw:
            raise ValueError("formato inatteso")
        rows = ElementTree.fromstring(raw).iter("item")
    except (httpx.HTTPError, ElementTree.ParseError, ValueError) as e:
        raise ToolError(f"{source} non risponde ({type(e).__name__}).") from e
    items = [{"title": (r.findtext("title") or "").strip(), "url": (r.findtext("link") or "").strip()} for r in rows]
    return {"source": source, "topic": topic, "items": [i for i in items if i["title"] and i["url"].startswith("https://")][:14]}


def where(ctx, arg):
    query = arg or ctx.config["JARVIS_CITY"]
    if not query:
        raise ToolError("Di quale luogo vuole la mappa?")
    try:
        found = httpx.get("https://nominatim.openstreetmap.org/search", headers=WEB, timeout=10, params={
            "format": "jsonv2", "limit": 1, "accept-language": "it", "q": query}).raise_for_status().json()
    except (httpx.HTTPError, ValueError) as e:
        raise ToolError(f"La mappa non risponde ({type(e).__name__}).") from e
    if not found:
        raise ToolError(f"Non trovo «{query}» sulla mappa.")
    south, north, west, east = map(float, found[0]["boundingbox"])
    dy, dx = max(.004 - (north - south) / 2, 0), max(.006 - (east - west) / 2, 0)      # un indirizzo da solo sarebbe troppo vicino
    return {"place": found[0]["display_name"], "lat": float(found[0]["lat"]), "lon": float(found[0]["lon"]),
            "box": [round(v, 5) for v in (west - dx, south - dy, east + dx, north + dy)]}


@dataclass
class Panel:
    title: str
    load: Callable[[Any, str], dict]
    every: float = 0    # secondi fra un aggiornamento e l'altro; 0 = solo su richiesta


PANELS = {
    "agenda": Panel("Promemoria", agenda, 1), "note": Panel("Note", notes, 1),
    "meteo": Panel("Meteo", forecast, 1800), "programmi": Panel("Programmi", processes, 5),
    "finestre": Panel("Finestre aperte", windows, 2), "dischi": Panel("Dischi e rete", disks, 30),
    "musica": Panel("In riproduzione", music, 2), "file": Panel("File", recent), "notizie": Panel("Notizie", news, 900),
    "mappa": Panel("Mappa", where), "routine": Panel("Routine", routines, 2),
    "appunti": Panel("Appunti", clips, 1), "app": Panel("App", app, 2),
}


class Panels:
    """Quali pannelli sono aperti, con quali dati. show() e close() si chiamano da qualunque filo."""

    def __init__(self, ctx, emit: Callable[[dict], None]):
        self.ctx, self.emit = ctx, emit
        self.open: dict[str, dict] = {}
        self._busy: set[str] = set()

    def show(self, name: str, arg: str = "", big: bool = False) -> dict:
        if big:
            for other in [o for o in self.open if o != name and self.open[o]["big"]]:
                self.open[other]["big"] = False
                self._send(other)
        view = self.open[name] = {"arg": arg, "big": big, "data": None, "error": "", "at": time.monotonic()}
        self._send(name)
        self.load(name)
        if view["error"]:
            raise ToolError(view["error"])
        return view["data"] or {}

    def close(self, name: str) -> bool:
        if self.open.pop(name, None) is None:
            return False
        if name == "musica":
            player.stop()
        elif name == "app":
            self.ctx.masks.release()
        self.emit({"type": "panel_closed", "name": name})
        return True

    def load(self, name: str) -> None:
        view = self.open.get(name)
        if view is None:
            return
        view["at"] = time.monotonic()
        try:
            data, error = PANELS[name].load(self.ctx, view["arg"]), ""
        except ToolError as e:
            data, error = None, str(e)
        except Exception as e:
            log.exception("Pannello %s", name)
            data, error = None, f"Errore imprevisto: {e}"
        # Nel frattempo può essere stato chiuso, o riaperto con un'altra richiesta.
        if self.open.get(name) is view and (data, error) != (view["data"], view["error"]):
            view["data"], view["error"] = data, error
            self._send(name)

    def _send(self, name: str) -> None:
        view = self.open.get(name)
        if view:
            self.emit({"type": "panel", "name": name, "title": PANELS[name].title,
                       **{k: view[k] for k in ("arg", "big", "data", "error")}})

    async def run(self, watched: Callable[[], bool]) -> None:
        """Aggiorna i pannelli aperti, solo se qualcuno li sta guardando."""
        async def refresh(name):
            try:
                await asyncio.to_thread(self.load, name)
            finally:
                self._busy.discard(name)
        tasks = set()
        while True:
            await asyncio.sleep(.5)
            for name, view in list(self.open.items()) if watched() else []:
                every = PANELS[name].every
                if every and name not in self._busy and time.monotonic() - view["at"] >= every:
                    self._busy.add(name)
                    task = asyncio.create_task(refresh(name))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
