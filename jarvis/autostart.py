"""Avvio insieme a Windows: una voce nell'elenco dell'utente, visibile anche in Gestione attività."""

from __future__ import annotations

import winreg

from .config import ROOT

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Jarvis"


def command() -> str:
    return f'"{ROOT / ".venv" / "Scripts" / "pythonw.exe"}" "{ROOT / "avvio.pyw"}" --nascosto'


def is_on() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return winreg.QueryValueEx(key, NAME)[0] == command()
    except OSError:
        return False


def set(on: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        if on:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
