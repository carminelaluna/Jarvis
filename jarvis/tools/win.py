"""Piccole funzioni di Windows condivise dagli strumenti."""

from __future__ import annotations

import subprocess

from ..registry import ToolError


def powershell(command: str, timeout: float = 15) -> str:
    """Esegue PowerShell senza finestra. Un'uscita diversa da zero diventa un ToolError."""
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise ToolError(f"Il comando non è finito entro {timeout:.0f} secondi: interrotto.") from None
    if done.returncode:
        raise ToolError((done.stderr or done.stdout or f"codice {done.returncode}").strip()[:2000])
    return done.stdout.strip()
