"""Un Gemini finto: stessi messaggi del vero, nessuna rete. Avviato da solo apre l'interfaccia di prova."""

import asyncio
import math
import struct

from google.genai import errors, types

M = types.LiveServerMessage
C = types.LiveServerContent


def tone(seconds: float) -> bytes:
    n = int(24000 * seconds)
    return struct.pack(f"<{n}h", *(int(6000 * math.sin(i * .05) * abs(math.sin(i / 2600))) for i in range(n)))


class FakeSession:
    def __init__(self, config):
        self.config, self.inbox, self.sent, self.responses = config, asyncio.Queue(), [], []

    def push(self, **kw):
        self.inbox.put_nowait(M(**kw))

    def call(self, name, args, id="c1"):
        self.push(tool_call=types.LiveServerToolCall(function_calls=[types.FunctionCall(id=id, name=name, args=args)]))

    def talk(self, text, seconds=0.0):
        self.push(server_content=C(output_transcription=types.Transcription(text=text)))
        if seconds:
            self.push(server_content=C(model_turn=types.Content(role="model", parts=[
                types.Part(inline_data=types.Blob(data=tone(seconds), mime_type="audio/pcm;rate=24000"))])))
        self.push(server_content=C(turn_complete=True))

    async def receive(self):
        while True:
            item = await self.inbox.get()
            if isinstance(item, Exception):
                raise item
            yield item
            if item.server_content and item.server_content.turn_complete:
                return

    async def send_realtime_input(self, **kw):
        self.sent.append(kw)
        text = kw.get("text", "")
        if not text:
            return
        if text.startswith("[SISTEMA]"):
            self.talk("Molto bene, signore. Ne prendo atto.", 2)
        elif "pannelli" in text:
            self.call("panel", {"action": "show", "name": "meteo", "about": "Bologna"})
        elif text.startswith("apri "):
            self.call("open_app", {"name": text[5:]})
        elif text.startswith("maschera "):
            self.call("app_mask", dict(zip(("action", "target", "text"), text[9:].split("/"))))
        elif "spegni" in text:
            self.call("power", {"action": "shutdown"})
        elif "stato" in text:
            self.call("system_status", {})
        elif "ricorda" in text:
            self.call("reminder", {"action": "add", "text": "Chiamare lo studio", "minutes": 25})
        elif "tempo" in text:
            self.call("weather", {"city": "Bologna"})
        else:
            self.talk("Buonasera, signore. Tutti i sistemi sono operativi, il che è quasi sospetto.", 5)

    async def send_tool_response(self, function_responses):
        self.responses += function_responses
        ok = function_responses[0].response["ok"]
        self.talk("Ecco fatto, signore." if ok else "Mi serve la sua conferma sullo schermo, signore.", 2)


class FakeGoogle:
    def __init__(self):
        self.sessions: list[FakeSession] = []
        self.refuse: list[Exception] = []

    def __call__(self, config):
        google = self

        class Connection:
            async def __aenter__(self):
                if google.refuse:
                    raise google.refuse.pop(0)
                google.sessions.append(FakeSession(config))
                return google.sessions[-1]

            async def __aexit__(self, *_):
                return False
        return Connection()


def api_error(code, message):
    return errors.APIError(code, {"error": {"message": message, "status": ""}})


if __name__ == "__main__":
    import tempfile
    from pathlib import Path

    import uvicorn

    from jarvis.config import Config
    from jarvis.server import create_app
    folder = Path(tempfile.mkdtemp())
    config = Config(folder / ".env")
    config.values["GEMINI_API_KEY"] = "finta"
    config.values["JARVIS_CITY"] = "Bologna"
    config.values["JARVIS_FRAMES"] = config.values["JARVIS_DUCK"] = config.values["JARVIS_ALERTS"] = "0"
    uvicorn.run(create_app(config, "prova", 8766, FakeGoogle(), folder), host="127.0.0.1", port=8766)
