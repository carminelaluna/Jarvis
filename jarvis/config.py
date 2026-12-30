"""Percorsi e impostazioni. Le impostazioni stanno in .env, i dati personali in data/."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .providers import PROVIDERS, Provider

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WEB = ROOT / "web"
ENV_FILE = ROOT / ".env"
PORT = 8765

DEFAULTS = {
    "JARVIS_PROVIDER": "gemini",
    "GEMINI_API_KEY": "",
    "OPENAI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "JARVIS_MODEL": "gemini-live-1",
    "JARVIS_VISION_MODEL": "gemini-flash-latest",
    "JARVIS_VOICE": "Charon",
    "JARVIS_OPENAI_MODEL": "gpt-realtime-2.1-mini",
    "JARVIS_OPENAI_TEXT_MODEL": "gpt-6.1-terra",
    "JARVIS_OPENAI_VOICE": "cedar",
    "JARVIS_CLAUDE_MODEL": "claude-opus-5-6",
    "JARVIS_CITY": "",
    "JARVIS_WEB_SEARCH": "1",
    "JARVIS_WAKE": "1",
    "JARVIS_ALERTS": "1",
    "JARVIS_FRAMES": "1",
    "JARVIS_DIARY": "1",
    "JARVIS_DUCK": "1",
    "JARVIS_CLIPBOARD": "0",
    "JARVIS_MASKS": "1",
    "JARVIS_STAY": "1",
    "JARVIS_AUTOSTART": "0",
    "JARVIS_STYLE": "maggiordomo",
}


class Config:
    def __init__(self, env_file: Path = ENV_FILE):
        self.env_file = env_file
        self.values = dict(DEFAULTS)
        if env_file.exists():
            for line in env_file.read_text("utf-8").splitlines():
                name, sep, value = line.partition("=")
                name = {"JARVIS_GOOGLE_SEARCH": "JARVIS_WEB_SEARCH"}.get(name.strip(), name)     # nome di prima
                if sep and name.strip() in DEFAULTS:
                    self.values[name.strip()] = value.strip().strip('"')

    def __getitem__(self, name: str) -> str:
        return self.values[name]

    @property
    def provider(self) -> Provider:
        return PROVIDERS.get(self["JARVIS_PROVIDER"], PROVIDERS["gemini"])

    @property
    def has_key(self) -> bool:
        return bool(self[self.provider.key])

    def save(self, **changes: str) -> None:
        for name, value in changes.items():
            if name not in DEFAULTS or re.search(r"[\r\n]", value):
                raise ValueError(f"Impostazione non valida: {name}")
            self.values[name] = value.strip()
        text = "".join(f"{k}={v}\n" for k, v in self.values.items())
        tmp = self.env_file.with_suffix(".tmp")
        tmp.write_text(text, "utf-8")
        os.replace(tmp, self.env_file)
