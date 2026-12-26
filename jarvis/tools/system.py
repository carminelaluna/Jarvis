"""Volume, luminosità, stato, alimentazione e comandi."""

from __future__ import annotations

import ctypes
import subprocess

import psutil

from ..registry import ToolError, tool
from .win import powershell


@tool("volume", "Volume", "Legge o cambia il volume del computer.",
      {"action": {"type": "string", "enum": ["get", "set", "up", "down", "mute", "unmute"]},
       "level": {"type": "integer", "description": "0-100, per set"}}, ["action"])
def volume(ctx, action, level=None):
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    try:
        end = AudioUtilities.GetSpeakers().EndpointVolume
        now = round(end.GetMasterVolumeLevelScalar() * 100)
        if action in ("mute", "unmute"):
            end.SetMute(action == "mute", None)
            return "Audio disattivato" if action == "mute" else f"Audio attivo al {now}%"
        if action == "set" and level is None:
            raise ToolError("Dimmi a che livello, da 0 a 100.")
        target = {"get": now, "set": level, "up": now + 10, "down": now - 10}[action]
        target = max(0, min(100, target))
        if action != "get":
            end.SetMasterVolumeLevelScalar(target / 100, None)
        return f"Volume al {round(end.GetMasterVolumeLevelScalar() * 100)}%"
    finally:
        end = None
        comtypes.CoUninitialize()


@tool("brightness", "Luminosità", "Imposta la luminosità dello schermo del portatile.",
      {"level": {"type": "integer", "description": "0-100"}}, ["level"])
def brightness(ctx, level):
    level = max(0, min(100, level))
    powershell("$ErrorActionPreference='Stop'; Get-CimInstance -Namespace root/WMI WmiMonitorBrightnessMethods | "
               f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1;Brightness={level}}} | Out-Null")
    return f"Luminosità al {level}%"


def telemetry() -> dict:
    battery, net = psutil.sensors_battery(), psutil.net_io_counters()
    return {"down": net.bytes_recv, "up": net.bytes_sent, "disk": psutil.disk_usage("C:\\").percent, "cpu": psutil.cpu_percent(), "ram": psutil.virtual_memory().percent,
            "battery": battery.percent if battery else None,
            "plugged": battery.power_plugged if battery else None}


@tool("system_status", "Stato del PC", "Stato del computer: processore, memoria, disco, batteria, scheda video "
      "e programmi più pesanti.")
def system_status(ctx):
    psutil.cpu_percent()
    procs = list(psutil.process_iter(["name", "memory_info"]))
    cpu = psutil.cpu_percent(interval=0.5)
    ram, disk, t = psutil.virtual_memory(), psutil.disk_usage("C:\\"), telemetry()
    use: dict[str, int] = {}
    for p in procs:
        if p.info["memory_info"]:
            use[p.info["name"]] = use.get(p.info["name"], 0) + p.info["memory_info"].rss
    top = sorted(use.items(), key=lambda x: -x[1])[:5]
    lines = [f"Processore {cpu:.0f}%", f"Memoria {ram.percent:.0f}% ({ram.available / 1e9:.1f} GB liberi)",
             f"Disco C: {disk.free / 1e9:.0f} GB liberi"]
    if t["battery"] is not None:
        lines.append(f"Batteria {t['battery']:.0f}% ({'in carica' if t['plugged'] else 'a batteria'})")
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                             creationflags=subprocess.CREATE_NO_WINDOW, check=True).stdout.split(",")
        lines.append(f"Scheda video {int(gpu[0])}%, {int(gpu[1])} gradi")
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass  # senza scheda NVIDIA la riga non c'è
    lines.append("Più memoria: " + ", ".join(f"{n} {b / 1e6:.0f} MB" for n, b in top))
    return "\n".join(lines)


POWER = {"sleep": "Sospendere il computer", "shutdown": "Spegnere il computer", "restart": "Riavviare il computer"}


@tool("power", "Alimentazione", "Blocca, sospende, spegne o riavvia il computer.",
      {"action": {"type": "string", "enum": ["lock", *POWER]}}, ["action"],
      confirm=lambda ctx, action: POWER.get(action))
def power(ctx, action):
    if action == "lock":
        if not ctypes.windll.user32.LockWorkStation():
            raise ToolError("Windows ha rifiutato il blocco dello schermo.")
        return "Schermo bloccato"
    if action == "sleep":
        if not ctypes.windll.powrprof.SetSuspendState(0, 0, 0):
            raise ToolError("Windows ha rifiutato la sospensione.")
        return "Computer sospeso"
    subprocess.run(["shutdown", "/s" if action == "shutdown" else "/r", "/t", "10"], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    return "Fra dieci secondi" + (" si spegne" if action == "shutdown" else " si riavvia")


@tool("run_command", "Comando PowerShell", "Esegue un comando PowerShell. Usalo solo se nessun altro strumento basta. "
      "La persona vede il comando esatto e deve approvarlo.",
      {"command": {"type": "string"}}, ["command"],
      confirm=lambda ctx, command: f"Eseguire in PowerShell:\n{command}", timeout=70)
def run_command(ctx, command):
    return powershell(command, 60)[:4000] or "Finito senza messaggi"
