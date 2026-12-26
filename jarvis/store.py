"""Archivio JSON su disco: scrittura atomica, e un file rovinato si mette da parte invece di perderlo."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger("jarvis.store")


class JsonList:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self.items: list[dict] = []
        if path.exists():
            try:
                loaded = json.loads(path.read_text("utf-8"))
                if not isinstance(loaded, list):
                    raise ValueError("non è un elenco")
                self.items = loaded
            except ValueError as e:
                backup = path.with_suffix(f".rovinato-{int(time.time())}")
                os.replace(path, backup)
                log.error("%s illeggibile (%s): conservato in %s", path.name, e, backup.name)

    def add(self, item: dict) -> dict:
        with self.lock:
            item = {"id": max((i["id"] for i in self.items), default=0) + 1, **item}
            self.items.append(item)
            self._save()
            return item

    def remove(self, item_id: int) -> dict | None:
        with self.lock:
            for item in self.items:
                if item["id"] == item_id:
                    self.items.remove(item)
                    self._save()
                    return item
            return None

    def update(self, item_id: int, **changes) -> dict | None:
        with self.lock:
            for item in self.items:
                if item["id"] == item_id:
                    item.update(changes)
                    self._save()
                    return dict(item)
            return None

    def all(self) -> list[dict]:
        with self.lock:
            return [dict(i) for i in self.items]

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, self.path)
