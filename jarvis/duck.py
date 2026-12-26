"""Abbassa musica e video delle altre app mentre si parla con Jarvis, poi rimette i volumi di prima."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

import psutil

log = logging.getLogger("jarvis.duck")
SHARE = .25


class Duck:
    def __init__(self, path: Path, own: Path):
        self.path, self.own = path, str(own).lower()
        self._lock = threading.Lock()

    def _sessions(self):
        from pycaw.pycaw import AudioUtilities
        for s in AudioUtilities.GetAllSessions():
            if s.Process is None:
                continue
            try:
                if self.own in " ".join(s.Process.cmdline()).lower():
                    continue    # la voce di Jarvis
                yield s.Process.name(), s.SimpleAudioVolume
            except psutil.Error:
                continue

    def set(self, low: bool) -> None:
        """I volumi di prima stanno su disco: se Jarvis si chiude male, li rimette alla riapertura."""
        import comtypes
        with self._lock:
            comtypes.CoInitialize()
            try:
                if low and not self.path.exists():
                    before = {}
                    found = list(self._sessions())
                    for name, volume in found:
                        before.setdefault(name, volume.GetMasterVolume())
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text(json.dumps(before), "utf-8")
                    for name, volume in found:
                        volume.SetMasterVolume(volume.GetMasterVolume() * SHARE, None)
                elif not low and self.path.exists():
                    before = json.loads(self.path.read_text("utf-8"))
                    for name, volume in self._sessions():
                        # Se nel frattempo qualcuno ha spostato il volume a mano, vince quella scelta.
                        if name in before and abs(volume.GetMasterVolume() - before[name] * SHARE) < .02:
                            volume.SetMasterVolume(before[name], None)
                    self.path.unlink()
            except Exception:
                log.exception("Volumi delle altre app")
            finally:
                found = volume = None
                comtypes.CoUninitialize()
