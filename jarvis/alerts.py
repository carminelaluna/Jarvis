"""Gli avvisi che Jarvis dà per primo. Ognuno scatta una volta e non insiste finché la situazione non cambia."""

from __future__ import annotations

import ctypes
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger("jarvis.alerts")
SILENT = (23, 7)        # di notte gli avvisi si vedono e basta


class Alerts:
    def __init__(self, path: Path):
        self.path = path
        try:
            self.days = json.loads(path.read_text("utf-8")) if path.exists() else {}
        except ValueError:
            self.days = {}      # si perde solo «già detto oggi»
        self.battery = 100      # ultima soglia annunciata
        self.full_since: datetime | None = None
        self.quiet_until: dict[str, datetime] = {}

    def _once_a_day(self, name: str, now: datetime) -> bool:
        today = f"{now:%Y-%m-%d}"
        if self.days.get(name) == today:
            return False
        self.days[name] = today
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.days), "utf-8")
        return True

    def _again_after(self, name: str, hours: float, now: datetime) -> bool:
        if now < self.quiet_until.get(name, now):
            return False
        self.quiet_until[name] = now + timedelta(hours=hours)
        return True

    def check(self, now: datetime, t: dict, rain: str = "", greet: bool = True) -> list[tuple[str, str]]:
        """Nome e testo degli avvisi da dare adesso. t è la telemetria, rain l'ora in cui comincia a piovere."""
        found = []
        if t["battery"] is not None:
            if t["plugged"]:
                self.battery = 100
            else:
                limit = next((x for x in (10, 20) if t["battery"] <= x), 100)
                if limit < self.battery:
                    self.battery = limit
                    found.append(("batteria", f"Batteria al {t['battery']:.0f}%: conviene collegare l'alimentatore."))
        if t["disk"] >= 92 and self._once_a_day("disco", now):
            found.append(("disco", f"Il disco è pieno al {t['disk']:.0f}%."))
        if t["ram"] < 92:
            self.full_since = None
        else:
            self.full_since = self.full_since or now
            if now - self.full_since >= timedelta(minutes=5) and self._again_after("memoria", 3, now):
                found.append(("memoria", f"La memoria del computer è piena al {t['ram']:.0f}% da qualche minuto."))
        if rain and self._again_after("pioggia", 6, now):
            found.append(("pioggia", f"Pioggia prevista verso le {rain}."))
        if greet and 5 <= now.hour < 12 and self._once_a_day("buongiorno", now):
            found.insert(0, ("buongiorno", "Buongiorno."))
        return found


def may_speak(now: datetime) -> bool:
    """Niente voce di notte, durante giochi, film a schermo intero e presentazioni."""
    if now.hour >= SILENT[0] or now.hour < SILENT[1]:
        return False
    state = ctypes.c_int()
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0 or state.value == 5:
        return True
    title = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetWindowTextW(ctypes.windll.user32.GetForegroundWindow(), title, 64)
    return title.value.startswith("Jarvis") and state.value == 2      # a schermo intero c'è Jarvis stesso
