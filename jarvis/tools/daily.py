"""Ora, meteo, promemoria, memoria, briefing e riposo."""

from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta

import httpx

from ..registry import ToolError, tool

DAYS = "lunedì martedì mercoledì giovedì venerdì sabato domenica".split()
WEATHER = {0: "sereno", 1: "quasi sereno", 2: "poco nuvoloso", 3: "coperto", 45: "nebbia", 48: "nebbia gelata",
           51: "pioviggine leggera", 53: "pioviggine", 55: "pioviggine fitta", 56: "pioviggine gelata",
           57: "pioviggine gelata", 61: "pioggia leggera", 63: "pioggia", 65: "pioggia forte", 66: "pioggia gelata",
           67: "pioggia gelata", 71: "neve leggera", 73: "neve", 75: "neve forte", 77: "nevischio",
           80: "rovesci leggeri", 81: "rovesci", 82: "rovesci violenti", 85: "rovesci di neve",
           86: "rovesci di neve", 95: "temporale", 96: "temporale con grandine", 99: "temporale con grandine"}


def spoken(when: datetime) -> str:
    return f"{DAYS[when.weekday()]} {when:%d/%m/%Y alle %H:%M}"


@tool("now", "Ora", "Data e ora esatte. Usalo prima di calcolare un promemoria o se ti chiedono l'ora.")
def now(ctx):
    return spoken(datetime.now())


@tool("weather", "Meteo", "Meteo attuale e previsioni fino a 7 giorni.",
      {"city": {"type": "string", "description": "Città; vuoto = città di casa"},
       "days": {"type": "integer", "description": "Giorni di previsione, 1-7"}}, timeout=25)
def weather(ctx, city="", days=2):
    city = city or ctx.config["JARVIS_CITY"]
    if not city:
        raise ToolError("Non so in che città si trova: chiedila, o si può impostare nelle impostazioni.")
    place, c, d = forecast(city, days)
    lines = [f"{place['name']} ({place.get('admin1') or place.get('country', '')}) ora: "
             f"{WEATHER.get(c['weather_code'], 'variabile')}, {c['temperature_2m']:.0f}° "
             f"(percepiti {c['apparent_temperature']:.0f}°), vento {c['wind_speed_10m']:.0f} km/h"]
    for i, day in enumerate(d["time"]):
        when = datetime.fromisoformat(day)
        rain = d["precipitation_probability_max"][i]
        lines.append(f"{DAYS[when.weekday()]} {when:%d/%m}: {WEATHER.get(d['weather_code'][i], 'variabile')}, "
                     f"{d['temperature_2m_min'][i]:.0f}°/{d['temperature_2m_max'][i]:.0f}°"
                     + (f", pioggia {rain}%" if rain is not None else ""))
    return "\n".join(lines)


def forecast(city: str, days: int) -> tuple[dict, dict, dict]:
    """Luogo, tempo attuale e giorni a venire da Open-Meteo."""
    try:
        with httpx.Client(timeout=10) as web:
            places = web.get("https://geocoding-api.open-meteo.com/v1/search",
                             params={"name": city, "count": 1, "language": "it"}).raise_for_status().json()
            if not places.get("results"):
                raise ToolError(f"Non trovo la città «{city}».")
            place = places["results"][0]
            data = web.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
                "forecast_days": max(1, min(7, days)),
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
            }).raise_for_status().json()
    except httpx.HTTPError as e:
        raise ToolError(f"Il servizio meteo non risponde ({type(e).__name__}).") from e
    return place, data["current"], data["daily"]


def weather_panel(city: str) -> dict:
    place, c, d = forecast(city, 1)
    return {"type": "weather", "city": place["name"], "code": c["weather_code"], "temp": c["temperature_2m"],
            "text": WEATHER.get(c["weather_code"], "variabile"),
            "min": d["temperature_2m_min"][0], "max": d["temperature_2m_max"][0]}


def rain_soon(city: str) -> str:
    """L'ora in cui comincia a piovere entro tre ore, se adesso è asciutto."""
    place, now, _ = forecast(city, 1)
    if now["weather_code"] >= 51:
        return ""
    try:
        h = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=10, params={
            "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_hours": 4,
            "hourly": "precipitation_probability,precipitation"}).raise_for_status().json()["hourly"]
    except (httpx.HTTPError, ValueError, KeyError):
        return ""
    return next((at[11:16] for at, p, mm in list(zip(h["time"], h["precipitation_probability"], h["precipitation"]))[1:]
                 if (p or 0) >= 60 and (mm or 0) >= .2), "")


EVERY = {"day": "ogni giorno", "weekdays": "dal lunedì al venerdì", "week": "ogni settimana", "month": "ogni mese"}


def repeat(item: dict, now: datetime) -> str:
    """La prossima volta dopo adesso. Il 31 nei mesi corti diventa l'ultimo giorno, poi torna 31."""
    when = datetime.fromisoformat(item["at"])
    while when <= now:
        if item["every"] == "month":
            year, month = (when.year + 1, 1) if when.month == 12 else (when.year, when.month + 1)
            when = when.replace(year=year, month=month, day=min(item["day"], monthrange(year, month)[1]))
        else:
            when += timedelta(days=7 if item["every"] == "week" else 1)
            while item["every"] == "weekdays" and when.weekday() > 4:
                when += timedelta(days=1)
    return when.isoformat(timespec="seconds")


@tool("reminder", "Promemoria", "Timer e promemoria, anche ricorrenti: li crea, elenca o cancella. A finestra chiusa arrivano come notifica; "
      "se Jarvis è spento vengono annunciati alla riaccensione. Per più giorni della settimana creane uno per giorno.",
      {"action": {"type": "string", "enum": ["add", "list", "cancel"]},
       "text": {"type": "string", "description": "Cosa ricordare"},
       "minutes": {"type": "number", "description": "Fra quanti minuti"},
       "at": {"type": "string", "description": "Oppure data e ora locale ISO, es. 2026-05-01T09:30"},
       "every": {"type": "string", "enum": list(EVERY), "description": "Se si ripete; at è la prima volta"},
       "id": {"type": "integer", "description": "Numero da cancellare"}}, ["action"])
def reminder(ctx, action, text="", minutes=None, at="", every="", id=None):
    if action == "list":
        items = sorted(ctx.reminders.all(), key=lambda r: r["at"])
        return "\n".join(f"n. {r['id']}: {r['text']}, {spoken(datetime.fromisoformat(r['at']))}" + (f", {EVERY[r['every']]}" if r.get("every") else "")
                         for r in items) or "Nessun promemoria."
    if action == "cancel":
        gone = ctx.reminders.remove(id) if id is not None else None
        if not gone:
            raise ToolError("Quel promemoria non esiste: guarda prima l'elenco.")
        return f"Cancellato: {gone['text']}"
    try:
        when = datetime.now() + timedelta(minutes=minutes) if minutes is not None else datetime.fromisoformat(at)
        if when.tzinfo:
            when = when.astimezone().replace(tzinfo=None)
    except (ValueError, OverflowError):
        raise ToolError("Serve quando: minuti, oppure data e ora.") from None
    if when < datetime.now() - timedelta(seconds=5):
        raise ToolError(f"{spoken(when)} è già passato.")
    if every == "weekdays" and when.weekday() > 4:
        when += timedelta(days=7 - when.weekday())
    item = ctx.reminders.add({"text": text or "Timer finito", "at": when.isoformat(timespec="seconds"),
                              **({"every": every, "day": when.day} if every else {})})
    return f"Promemoria n. {item['id']} per {spoken(when)}{', poi ' + EVERY[every] if every else ''}: {item['text']}"


def due(reminders, when: datetime) -> list[dict]:
    """Restituisce i promemoria arrivati all'ora. Quelli che si ripetono passano alla prossima volta, gli altri si tolgono."""
    ready = [r for r in reminders.all() if datetime.fromisoformat(r["at"]) <= when]
    return [r for r in ready if (reminders.update(r["id"], at=repeat(r, when)) if r.get("every") else reminders.remove(r["id"]))]


@tool("memory", "Memoria", "Ricorda in modo permanente un fatto sulla persona, li elenca o ne dimentica uno. "
      "Mai password, codici o dati di pagamento.",
      {"action": {"type": "string", "enum": ["remember", "list", "forget"]},
       "fact": {"type": "string", "description": "Una frase completa"},
       "id": {"type": "integer"}}, ["action"])
def memory(ctx, action, fact="", id=None):
    if action == "list":
        return "\n".join(f"n. {m['id']}: {m['fact']}" for m in ctx.memory.all()) or "Non ricordo ancora niente."
    if action == "forget":
        gone = ctx.memory.remove(id) if id is not None else None
        if not gone:
            raise ToolError("Quel ricordo non esiste: guarda prima l'elenco.")
        return f"Dimenticato: {gone['fact']}"
    if not fact.strip():
        raise ToolError("Cosa devo ricordare?")
    if any(m["fact"].lower() == fact.strip().lower() for m in ctx.memory.all()):
        return "Lo ricordavo già"
    ctx.memory.add({"fact": fact.strip()[:500], "date": f"{datetime.now():%Y-%m-%d}"})
    return f"Memorizzato: {fact.strip()[:500]}"


@tool("briefing", "Briefing", "Riassunto della giornata: data, meteo, promemoria e stato del PC. "
      "Se chiede anche le notizie, cercale con Google.", timeout=30)
def briefing(ctx):
    from .system import telemetry
    parts = [now(ctx)]
    try:
        parts.append(weather(ctx, days=1))
    except ToolError as e:
        parts.append(f"Meteo non disponibile: {e}")
    parts.append("Promemoria:\n" + reminder(ctx, "list"))
    t = telemetry()
    parts.append(f"PC: memoria {t['ram']:.0f}%" + (f", batteria {t['battery']:.0f}%" if t["battery"] is not None else ""))
    return "\n".join(parts)


@tool("standby", "Riposo", "Chiude la conversazione quando la persona ti congeda o dice di riposare.")
def standby(ctx):
    ctx.standby()
    return "Conversazione chiusa: non senti più la persona finché non ti richiama. Saluta in poche parole."
