"""Routine: più azioni con un comando solo. E le preferenze che si cambiano parlando."""

from __future__ import annotations

import json
import time

from ..registry import TOOLS, ToolError, check_args, tool

# Solo azioni innocue o annullabili. Quelle che chiedono conferma la chiedono anche dentro una routine.
ALLOWED = ("open_app", "open_website", "open_file", "windows", "media", "volume", "brightness", "panel", "theme", "preference", "weather", "briefing")
PREFERENCES = {"alerts": "JARVIS_ALERTS", "frames": "JARVIS_FRAMES", "diary": "JARVIS_DIARY", "duck": "JARVIS_DUCK", "clipboard": "JARVIS_CLIPBOARD", "masks": "JARVIS_MASKS",
               "stay": "JARVIS_STAY", "autostart": "JARVIS_AUTOSTART"}
LABELS = {"alerts": "Avvisi spontanei", "frames": "Cornici su tutte le finestre", "diary": "Memoria delle conversazioni",
          "duck": "Musica più bassa mentre si parla", "clipboard": "Cronologia degli appunti",
          "masks": "Maschera di Jarvis sulle app che apro",
          "stay": "Acceso anche a finestra chiusa", "autostart": "Avvio insieme a Windows"}


def find(ctx, name: str) -> dict:
    from .apps import match
    table = {r["name"]: r for r in ctx.routines.all()}
    hit = match(name, list(table))
    if not hit:
        raise ToolError(f"Non ho la routine «{name}». Ci sono: {', '.join(table) or 'nessuna'}.")
    return table[hit[0]]


def parse(steps: str) -> list[dict]:
    try:
        rows = json.loads(steps)
        assert isinstance(rows, list) and 0 < len(rows) <= 15 and all(isinstance(r, dict) for r in rows)
    except (ValueError, AssertionError):
        raise ToolError("steps deve essere un elenco JSON da 1 a 15 passi, ognuno con tool e args.") from None
    clean = []
    for i, r in enumerate(rows, 1):
        if r.get("tool") not in ALLOWED:
            raise ToolError(f"Passo {i}: in una routine posso usare solo {', '.join(ALLOWED)}.")
        args = r.get("args") or {}
        if not isinstance(args, dict):
            raise ToolError(f"Passo {i}: args deve essere un oggetto.")
        clean.append({"tool": r["tool"], "args": check_args(TOOLS[r["tool"]], args)})
    return clean


@tool("routine", "Routine", "Crea, avvia, elenca o cancella una routine: più azioni con un comando, come «modalità lavoro». "
      f"I passi possono usare: {', '.join(ALLOWED)}. Per affiancare le finestre usa windows con left e right dopo open_app con real=true. "
      "Prima di salvarne una riassumi i passi alla persona. Se chiede una modalità che non conosci, guarda l'elenco e poi proponi di crearla.",
      {"action": {"type": "string", "enum": ["save", "run", "list", "remove"]},
       "name": {"type": "string"},
       "steps": {"type": "string", "description": 'Per save, JSON: [{"tool":"open_app","args":{"name":"Spotify"}},{"tool":"volume","args":{"action":"set","level":30}}]'}},
      ["action"], timeout=150)
def routine(ctx, action, name="", steps=""):
    if action == "list":
        return "\n".join(f"{r['name']}: " + ", ".join(describe(s) for s in r["steps"]) for r in ctx.routines.all()) or "Nessuna routine."
    if not name.strip():
        raise ToolError("Come si chiama la routine?")
    if action == "save":
        clean = parse(steps)
        for old in [r for r in ctx.routines.all() if r["name"].lower() == name.strip().lower()]:
            ctx.routines.remove(old["id"])
        ctx.routines.add({"name": name.strip()[:60], "steps": clean})
        return f"Routine «{name.strip()[:60]}» salvata: " + ", ".join(describe(s) for s in clean)
    r = find(ctx, name)
    if action == "remove":
        ctx.routines.remove(r["id"])
        ctx.undo.append((f"cancellazione della routine {r['name']}", lambda: ctx.routines.add({"name": r["name"], "steps": r["steps"]})))
        return f"Cancellata «{r['name']}». Si può annullare."
    lines = []
    for step in r["steps"]:
        end = time.monotonic() + 10
        while True:
            out = ctx.call(step["tool"], step["args"])
            # La finestra di un'app appena aperta ci mette qualche secondo a comparire.
            if out["ok"] or step["tool"] != "windows" or "status" in out or time.monotonic() > end:
                break
            time.sleep(1)
        lines.append(f"{describe(step)}: " + ("fatto" if out["ok"] else "aspetta conferma" if "status" in out else out["error"]))
    return f"Routine «{r['name']}»:\n" + "\n".join(lines)


def describe(step: dict) -> str:
    detail = " ".join(str(v) for v in step["args"].values())
    return f"{TOOLS[step['tool']].label} {detail}".strip()


@tool("preference", "Preferenza", "Accende o spegne una preferenza di Jarvis. alerts = avvisi spontanei e buongiorno, frames = cornici "
      "turchesi su tutte le finestre, diary = ricordare le conversazioni passate (spegnendolo si cancellano quelle salvate), duck = abbassa le altre app mentre si parla, clipboard = cronologia dei testi copiati, masks = aprire le app dentro la maschera di Jarvis.",
      {"name": {"type": "string", "enum": list(PREFERENCES)}, "on": {"type": "boolean"}}, ["name", "on"])
def preference(ctx, name, on):
    ctx.prefer(name, on)
    return f"{LABELS[name]}: {'sì' if on else 'no'}"
