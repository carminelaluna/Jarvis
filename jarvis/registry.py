"""Gli strumenti di Jarvis e il cancello delle conferme.

Uno strumento rischioso non viene eseguito quando il modello lo chiede: resta in
attesa, e solo la persona può approvarlo dall'interfaccia. Il modello non ha
nessun parametro né strumento con cui confermare da solo.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger("jarvis.tools")

CONFIRM_SECONDS = 120
_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool}


class ToolError(Exception):
    """Errore previsto: il messaggio va detto alla persona così com'è."""


@dataclass
class Context:
    config: Any
    memory: Any
    reminders: Any
    standby: Callable[[], None] = lambda: None
    notes: Any = None
    panels: Any = None
    browser: Any = None
    routines: Any = None
    masks: Any = None
    call: Callable[[str, dict], dict] | None = None     # usa un altro strumento, con le sue conferme
    watches: list[dict] = field(default_factory=list)
    clips: Any = None
    dictate: Callable[[bool], None] | None = None
    restyle: Callable[[str], None] | None = None
    prefer: Callable[[str, bool], None] | None = None
    undo: list[tuple[str, Callable[[], None]]] = field(default_factory=list)


@dataclass
class Tool:
    name: str
    label: str
    description: str
    params: dict[str, dict]
    required: tuple[str, ...]
    handler: Callable[..., str]
    # Dice in parole cosa sta per succedere se serve un sì; None se si può fare subito.
    confirm: Callable[..., str | None] | None
    timeout: float

    def schema(self) -> dict:
        return {"type": "object", "properties": self.params, "required": list(self.required)}


TOOLS: dict[str, Tool] = {}


def tool(name, label, description, params=None, required=(), confirm=None, timeout=20):
    def wrap(fn):
        TOOLS[name] = Tool(name, label, description, params or {}, tuple(required), fn, confirm, timeout)
        return fn
    return wrap


def check_args(t: Tool, args: dict) -> dict:
    clean = {}
    for key, value in (args or {}).items():
        spec = t.params.get(key)
        if spec is None:
            raise ToolError(f"Parametro sconosciuto: {key}")
        if value is None:
            continue
        kind = spec["type"]
        if kind == "integer" and isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, _TYPES[kind]) or (kind != "boolean" and isinstance(value, bool)):
            raise ToolError(f"{key} deve essere di tipo {kind}")
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError(f"{key} deve essere uno fra: {', '.join(spec['enum'])}")
        clean[key] = value
    missing = [k for k in t.required if clean.get(k) in (None, "")]
    if missing:
        raise ToolError(f"Manca: {', '.join(missing)}")
    return clean


@dataclass
class Pending:
    tool: Tool
    args: dict
    summary: str
    at: float


class Runner:
    def __init__(self, ctx: Context, emit: Callable[[dict], None], notify: Callable[[str], None]):
        self.ctx = ctx
        self.emit = emit
        self.notify = notify
        self.pending: dict[str, Pending] = {}

    async def call(self, name: str, args: dict) -> dict:
        t = TOOLS.get(name)
        if t is None:
            return {"ok": False, "error": f"Lo strumento {name} non esiste."}
        try:
            args = check_args(t, args)
            summary = await asyncio.to_thread(t.confirm, self.ctx, **args) if t.confirm else None
        except ToolError as e:
            self.emit({"type": "action", "label": t.label, "status": "error", "text": str(e)})
            return {"ok": False, "error": str(e)}
        except Exception as e:
            log.exception("Controllo di %s", name)
            return {"ok": False, "error": f"Errore imprevisto: {e}"}
        if summary:
            key = secrets.token_hex(8)
            self.pending[key] = Pending(t, args, summary, time.monotonic())
            self.emit({"type": "confirm", "id": key, "label": t.label, "text": summary,
                       "seconds": CONFIRM_SECONDS})
            return {"ok": False, "status": "in_attesa_di_conferma",
                    "note": "NON ancora eseguito. Chiedi in una frase di confermare sullo schermo. "
                            "La voce non basta. Riceverai l'esito in un messaggio [SISTEMA]."}
        return await self._execute(t, args)

    async def resolve(self, key: str, accepted: bool) -> None:
        p = self.pending.pop(key, None)
        if p is None:
            return
        self.emit({"type": "confirm_closed", "id": key})
        if time.monotonic() - p.at > CONFIRM_SECONDS:
            self.notify(f"[SISTEMA] Conferma scaduta, non eseguito: {p.summary}")
        elif not accepted:
            self.emit({"type": "action", "label": p.tool.label, "status": "cancelled", "text": "Annullato"})
            self.notify(f"[SISTEMA] La persona ha annullato: {p.summary}. Non riproporlo.")
        else:
            result = await self._execute(p.tool, p.args)
            self.notify(f"[SISTEMA] Confermato dalla persona. Esito di «{p.summary}»: {result}")

    def expire(self) -> None:
        now = time.monotonic()
        for key in [k for k, p in self.pending.items() if now - p.at > CONFIRM_SECONDS]:
            p = self.pending.pop(key)
            self.emit({"type": "confirm_closed", "id": key})
            self.emit({"type": "action", "label": p.tool.label, "status": "cancelled", "text": "Conferma scaduta"})

    async def _execute(self, t: Tool, args: dict) -> dict:
        self.emit({"type": "action", "label": t.label, "status": "running", "text": ""})
        try:
            text = await asyncio.wait_for(asyncio.to_thread(t.handler, self.ctx, **args), t.timeout)
            result, status = {"ok": True, "result": text}, "done"
        except asyncio.TimeoutError:
            text = f"Nessuna risposta entro {t.timeout:.0f} secondi; potrebbe essere ancora in corso."
            result, status = {"ok": False, "error": text}, "error"
        except ToolError as e:
            text = str(e)
            result, status = {"ok": False, "error": text}, "error"
        except Exception as e:
            log.exception("Strumento %s", t.name)
            text = f"Errore imprevisto: {e}"
            result, status = {"ok": False, "error": text}, "error"
        self.emit({"type": "action", "label": t.label, "status": status, "text": text[:600]})
        return result
