"""File nelle cartelle personali. Fuori da quelle Jarvis non legge e non tocca niente."""

from __future__ import annotations

import os
import shutil
import winreg
from datetime import datetime
from pathlib import Path

from ..registry import ToolError, tool
from .apps import top_windows
from .theme import dress

_FOLDERS = {"desktop": "Desktop", "documenti": "Personal", "download": "{374DE290-123F-4565-9164-39C4925E467B}",
            "immagini": "My Pictures", "musica": "My Music", "video": "My Video"}
# Tutto ciò che non è in questo elenco potrebbe eseguire qualcosa: si apre solo con un sì.
SAFE_TO_OPEN = set(".pdf .txt .md .csv .docx .xlsx .pptx .odt .ods .rtf .png .jpg .jpeg .gif .webp .bmp .heic "
                   ".mp3 .wav .flac .m4a .ogg .mp4 .mkv .mov .avi .webm .epub".split())


def folders() -> dict[str, Path]:
    found = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
        for name, value in _FOLDERS.items():
            try:
                found[name] = Path(os.path.expandvars(winreg.QueryValueEx(key, value)[0])).resolve()
            except OSError:
                continue
    return found


def locate(text: str, must_exist: bool = True) -> Path:
    """Trasforma «download/fattura.pdf» o un percorso intero in un Path dentro le cartelle personali."""
    known = folders()
    head, _, rest = text.strip().replace("\\", "/").partition("/")
    path = (known[head.lower()] / rest if head.lower() in known else Path(text.strip())).resolve()
    if not path.is_absolute() or not any(path.is_relative_to(root) for root in known.values()):
        raise ToolError(f"Posso lavorare solo dentro: {', '.join(known)}. Usa percorsi come «download/nome.pdf».")
    if must_exist and not path.exists():
        raise ToolError(f"Non esiste: {path}")
    return path


def _protect_root(path: Path) -> None:
    if path in folders().values():
        raise ToolError("Le cartelle principali non si spostano e non si cancellano.")


@tool("find_files", "Cerca file", "Cerca file e cartelle per nome nelle cartelle personali; senza query elenca i più recenti.",
      {"query": {"type": "string", "description": "Parole contenute nel nome, o estensione come .pdf"},
       "folder": {"type": "string", "description": "desktop, documenti, download, immagini, musica, video o una sottocartella"}},
      timeout=25)
def find_files(ctx, query="", folder=""):
    hits, partial = search(query, folder)
    if ctx.panels and "file" in ctx.panels.open and not folder:
        ctx.panels.show("file", query, ctx.panels.open["file"]["big"])
    if not hits:
        return "Nessun file trovato."
    note = " (ricerca interrotta: troppi file, indica una cartella)" if partial else ""
    return f"{len(hits)} risultati{note}, dal più recente:\n" + "\n".join(
        f"{datetime.fromtimestamp(t):%d/%m/%Y %H:%M}  {p}" for t, p in hits[:15])


def search(query: str = "", folder: str = "") -> tuple[list[tuple[float, str]], bool]:
    """File e cartelle dal più recente, e se la ricerca si è fermata prima della fine."""
    roots = [locate(folder)] if folder else list(folders().values())
    words = query.lower().split()
    hits: list[tuple[float, str]] = []
    seen = 0
    for root in roots:
        for base, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
            for name in names + dirs:
                seen += 1
                if all(w in name.lower() for w in words):
                    full = os.path.join(base, name)
                    try:
                        hits.append((os.path.getmtime(full), full))
                    except OSError:
                        continue
            if seen > 200_000:
                break
    hits.sort(reverse=True)
    return hits, seen > 200_000


def confirm_open(ctx, path):
    p = locate(path)
    if p.is_dir() or p.suffix.lower() in SAFE_TO_OPEN:
        return None
    return f"Aprire questo file, che potrebbe eseguire un programma:\n{p}"


@tool("open_file", "Apri file", "Apre un file o una cartella con il programma predefinito.",
      {"path": {"type": "string"}}, ["path"], confirm=confirm_open)
def open_file(ctx, path):
    p = locate(path)
    before = set(top_windows())
    os.startfile(p)
    dress(before)
    return f"Aperto {p.name}"


def confirm_manage(ctx, action, path, destination=""):
    if action != "trash":
        return None
    p = locate(path)
    _protect_root(p)
    return f"Spostare nel Cestino {'la cartella' if p.is_dir() else 'il file'}:\n{p}"


@tool("manage_file", "Gestisci file", "Copia, sposta, rinomina, crea cartelle o mette nel Cestino. Non sovrascrive mai.",
      {"action": {"type": "string", "enum": ["copy", "move", "rename", "create_folder", "trash"]},
       "path": {"type": "string", "description": "File o cartella di partenza"},
       "destination": {"type": "string", "description": "Cartella di arrivo, o nuovo nome per rename"}},
      ["action", "path"], confirm=confirm_manage, timeout=60)
def manage_file(ctx, action, path, destination=""):
    if action == "create_folder":
        p = locate(path, must_exist=False)
        if p.exists():
            raise ToolError(f"Esiste già: {p}")
        p.mkdir(parents=True)
        ctx.undo.append((f"creazione di {p.name}", p.rmdir))
        return f"Creata {p}"

    source = locate(path)
    _protect_root(source)
    if action == "trash":
        from send2trash import send2trash
        send2trash(str(source))
        return f"{source.name} è nel Cestino; si recupera da lì"

    if not destination:
        raise ToolError("Manca la destinazione.")
    if action == "rename":
        if any(c in destination for c in '\\/:*?"<>|'):
            raise ToolError("Il nuovo nome contiene caratteri non validi.")
        target = source.with_name(destination if Path(destination).suffix or source.is_dir()
                                  else destination + source.suffix)
    else:
        target = locate(destination, must_exist=False)
        if target.is_dir():
            target = target / source.name
    if target.exists():
        raise ToolError(f"Esiste già {target}: non sovrascrivo.")
    if not target.parent.is_dir():
        raise ToolError(f"La cartella {target.parent} non esiste.")
    if source.is_dir() and target.is_relative_to(source):
        raise ToolError("Non posso mettere una cartella dentro sé stessa.")

    if action == "copy":
        shutil.copytree(source, target) if source.is_dir() else shutil.copy2(source, target)

        def undo_copy():
            from send2trash import send2trash
            send2trash(str(target))
        ctx.undo.append((f"copia di {source.name}", undo_copy))
        return f"Copiato in {target}"

    shutil.move(source, target)

    def undo_move():
        if source.exists():
            raise ToolError(f"Non posso annullare: {source} esiste di nuovo.")
        shutil.move(target, source)
    ctx.undo.append((f"spostamento di {source.name}", undo_move))
    return f"Ora è {target}"


@tool("undo", "Annulla", "Annulla l'ultima copia, spostamento, rinomina o creazione di cartella.")
def undo(ctx):
    if not ctx.undo:
        raise ToolError("Non c'è niente da annullare.")
    what, action = ctx.undo[-1]
    try:
        action()
    except OSError as e:
        raise ToolError(f"Non riesco ad annullare {what}: {e}") from e
    ctx.undo.pop()
    return f"Annullato: {what}"
