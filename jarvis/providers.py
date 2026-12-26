"""I servizi fra cui si può scegliere il cervello, e gli errori che hanno in comune."""

from __future__ import annotations

import importlib
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    title: str
    company: str
    key: str                    # nome della chiave in .env
    module: str
    voice: str = ""             # nome dell'impostazione della voce, se si può scegliere
    voices: tuple[str, ...] = ()

    @property
    def link(self):
        """Il collegamento si importa solo quando serve: le librerie sono pesanti."""
        return importlib.import_module(self.module, __package__).Link

    def see(self, config, images: list[bytes], prompt: str) -> str:
        return importlib.import_module(self.module, __package__).see(config, images, prompt)


PROVIDERS = {
    "gemini": Provider("Gemini", "Google", "GEMINI_API_KEY", ".gemini", "JARVIS_VOICE",
                       ("Charon", "Orus", "Iapetus", "Algieba", "Schedar")),
    "chatgpt": Provider("ChatGPT", "OpenAI", "OPENAI_API_KEY", ".chatgpt", "JARVIS_OPENAI_VOICE",
                        ("cedar", "marin", "ash", "ballad", "echo", "verse")),
    "claude": Provider("Claude", "Anthropic", "ANTHROPIC_API_KEY", ".claude"),
}


class Fatal(Exception):
    """Inutile riprovare finché la persona non cambia qualcosa."""


class Reconnect(Exception):
    pass


def explain(error: BaseException, provider: Provider) -> str | None:
    """Messaggio per la persona se l'errore non si risolve riprovando."""
    text = str(error).lower()
    if any(s in text for s in ("quota", "resource_exhausted", "billing", "credit balance")) or re.search(r"\b429\b", text):
        return (f"Credito esaurito o limite di utilizzo raggiunto per la tua chiave {provider.company}. "
                "Riprova più tardi o controlla il piano.")
    if any(s in text for s in ("api key", "api_key", "api-key", "unauthenticated", "authentication", "permission_denied")) \
            or re.search(r"\b40[13]\b", text):
        return f"{provider.company} non accetta la chiave. Controllala nelle impostazioni."
    if "not found" in text or "not_found" in text or "not supported for" in text:
        return f"Il modello impostato per {provider.title} non è disponibile per la tua chiave."
    return None
