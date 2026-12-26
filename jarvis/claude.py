"""Claude: ragiona e usa gli strumenti; ascolto e voce restano su questo computer."""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time

import anthropic

from . import speech
from .registry import ToolError

STEPS = 12              # giri di strumenti per una sola richiesta
BETAS = ["server-side-fallback-2026-07-01"]     # se un filtro rifiuta per errore, risponde un altro modello Claude
_TAG = re.compile(r"\s*\[(\w+)\]\s*")


class Link:
    has_search = True
    resumes = False
    note = """

QUESTO COLLEGAMENTO
La tua voce è una sintesi: scrivi solo parole da pronunciare, con numeri e sigle come si leggono.
Comincia ogni risposta con la sigla della lingua in cui parli, così: [it] oppure [en]. Le lingue con una voce sono it, en, es, fr, pt.
Le parole della persona arrivano da un riconoscimento vocale e possono contenere errori: interpreta il senso probabile.
Se quello che senti chiaramente non è rivolto a te, scrivi soltanto [silenzio]."""

    def __init__(self, config, prompt, tools, search, handle=None, connect=None, report=None):
        self.config = config
        self.report = report or (lambda text: None)
        self.request = {
            "model": config["JARVIS_CLAUDE_MODEL"],
            "max_tokens": 8000,
            "system": prompt,
            "output_config": {"effort": "low"},     # in una conversazione conta la prontezza
            "cache_control": {"type": "ephemeral"},
            "betas": BETAS, "fallbacks": "default",
            "tools": [{"name": t.name, "description": t.description, "eager_input_streaming": True,
                       "input_schema": t.schema()} for t in tools],
        }
        if search:
            self.request["tools"].append({"type": "web_search_20260318", "name": "web_search", "max_uses": 4,
                                          "allowed_callers": ["direct"]})
        self._connect = connect or self._anthropic
        self.client = None
        self.history: list[dict] = []
        self.language = "it"
        self.pending: list[str] = []            # richieste non ancora servite, da ripetere se la rete cade
        self._out: asyncio.Queue = asyncio.Queue()
        self._inbox: asyncio.Queue[str] = asyncio.Queue()
        self._said: asyncio.Queue = asyncio.Queue()
        self._speech: asyncio.Queue = asyncio.Queue()
        self._results: dict[str, asyncio.Future] = {}
        self._turn: asyncio.Task | None = None
        self._streaming = False
        self._listening = 0                     # frasi in corso di trascrizione
        self._epoch = 0                         # cresce a ogni interruzione: ciò che è di prima non si pronuncia
        self._spoken: list[tuple[float, str]] = []
        self._ends = 0.0
        self._cut = ""

    def _anthropic(self, request):
        if self.client is None:
            self.client = anthropic.AsyncAnthropic(api_key=self.config["ANTHROPIC_API_KEY"], timeout=60)
        return self.client.beta.messages.stream(**request)

    async def __aenter__(self):
        loop = asyncio.get_running_loop()
        self.engine = await asyncio.to_thread(speech.load, lambda t: loop.call_soon_threadsafe(self.report, t))
        self.turns = speech.Turns(self.engine.vad)
        self._jobs = [asyncio.create_task(self._guard(j)) for j in (self._think, self._transcribe, self._talk)]
        return self

    async def __aexit__(self, *exc):
        for job in [*self._jobs, *([self._turn] if self._turn else [])]:
            job.cancel()
        await asyncio.gather(*self._jobs, return_exceptions=True)
        if self.client:
            await self.client.close()
        return False

    async def _guard(self, job) -> None:
        try:
            await job()
        except Exception as e:
            self._out.put_nowait(e)

    async def events(self):
        while True:
            event = await self._out.get()
            if isinstance(event, Exception):
                raise event
            yield event

    # Ingresso

    async def text(self, text: str) -> None:
        if not text.startswith("[SISTEMA]"):
            self._interrupt()
        self._inbox.put_nowait(text)

    async def audio(self, pcm: bytes) -> None:
        for event in self.turns.feed(pcm):
            if isinstance(event, str):
                self._interrupt()
            else:
                self._listening += 1
                self._said.put_nowait(event)

    async def audio_end(self) -> None:
        if self.turns.talking:
            self._listening += 1
            self._said.put_nowait(self.turns.finish())
        else:
            self.turns.reset()

    async def result(self, id: str, name: str, result: dict) -> None:
        if id not in self._results or self._results[id].done():
            raise ConnectionError("sessione chiusa")
        self._results[id].set_result(result)

    def _interrupt(self) -> None:
        busy = self._streaming or not self._speech.empty() or self._ends > time.monotonic()
        if not busy:
            return
        self._epoch += 1
        self._ends = 0.0
        if not self._streaming:     # aveva già finito di scrivere: deve sapere che non è stato ascoltato tutto
            heard = [t for at, t in self._spoken if at <= time.monotonic()]
            self._cut = f"[SISTEMA] La persona ti ha interrotto: ha sentito solo fino a «{heard[-1]}»." if heard else \
                "[SISTEMA] La persona ti ha interrotto prima di sentire la risposta."
        # Uno strumento già partito finisce comunque: si ferma solo quello che Claude sta scrivendo.
        if self._streaming and self._turn:
            self._turn.cancel()
        self._out.put_nowait(("interrupted",))

    async def _transcribe(self) -> None:
        while True:
            samples = await self._said.get()
            try:
                text = await asyncio.to_thread(self.engine.listen, samples)
                if any(c.isalnum() for c in text):
                    self._out.put_nowait(("caption", "user", text))
                    self._inbox.put_nowait(text)
            finally:
                self._listening -= 1

    # Ragionamento

    async def _think(self) -> None:
        while True:
            texts = [await self._inbox.get(), *self._waiting_texts()]
            self.pending = texts
            self._add_user([{"type": "text", "text": t} for t in [self._cut, *texts] if t])
            self._cut = ""
            self._turn = asyncio.create_task(self._answer())
            # Annullare il turno è un'interruzione normale; se invece si chiude tutto, è questo compito ad annullarsi.
            await asyncio.wait([self._turn])
            if not self._turn.cancelled() and self._turn.exception():
                raise self._turn.exception()
            self.pending = []

    def _waiting_texts(self) -> list[str]:
        texts = []
        while not self._inbox.empty():
            texts.append(self._inbox.get_nowait())
        return texts

    def _add_user(self, blocks: list[dict]) -> None:
        self.history.append({"role": "user", "content": blocks})

    async def _answer(self) -> None:
        broken = 0
        for _ in range(STEPS):
            # Se la persona ha ripreso a parlare mentre uno strumento lavorava, prima si ascolta.
            while self.turns.talking or self._listening:
                await asyncio.sleep(.05)
            if more := self._waiting_texts():
                self.pending += more
                self._add_user([{"type": "text", "text": t} for t in more])
            try:
                message = await self._write()
                broken = 0
            except ValueError:      # argomenti illeggibili: la risposta non è arrivata intera, si richiede
                broken += 1
                if broken > 2:
                    raise
                continue
            calls = [b for b in message.content if b.type == "tool_use"]
            if message.stop_reason == "pause_turn":
                self.history.append({"role": "assistant", "content": message.content})
            elif message.stop_reason == "tool_use" and calls:
                self.history.append({"role": "assistant", "content": message.content})
                self.pending = []   # da qui in poi ripetere la richiesta ripeterebbe anche le azioni
                self._add_user(await self._use(calls))
            else:
                self._close(message)
                return
        self._say("Mi fermo qui: la richiesta ha bisogno di troppi passaggi." if self.language == "it"
                  else "I must stop here: this is taking too many steps.")
        self._speech.put_nowait((self._epoch, None, ""))

    def _close(self, message) -> None:
        if message.stop_reason == "end_turn" and message.content:
            self.history.append({"role": "assistant", "content": message.content})
        elif text := "".join(b.text for b in message.content if b.type == "text"):
            self.history.append({"role": "assistant", "content": text})     # troncata: si tiene solo il testo
        if message.stop_reason == "refusal":
            self._say("Con questo non posso aiutarla." if self.language == "it" else "I'm afraid I can't help with that.")
        links = {c.url: c.title for b in message.content if b.type == "text" for c in b.citations or []
                 if getattr(c, "url", None)}
        if links:
            self._out.put_nowait(("sources", "\n".join(f"{title}: {url}" for url, title in list(links.items())[:5])))
        self._speech.put_nowait((self._epoch, None, ""))    # segna la fine, dopo l'ultima frase

    async def _write(self):
        """Una risposta di Claude, pronunciata frase per frase mentre arriva."""
        buffer, tagged, mute = "", False, False
        self._spoken = []
        self._streaming = True
        try:
            async with self._connect({**self.request, "messages": self.history}) as stream:
                async for event in stream:
                    if event.type != "text":
                        continue
                    buffer += event.text
                    if not tagged:
                        tag = _TAG.match(buffer)
                        if not tag and buffer.lstrip().startswith("[") and len(buffer) < 16:
                            continue
                        if tag:
                            buffer = buffer[tag.end():]
                            mute = tag[1].lower().startswith("silen")
                            if len(tag[1]) == 2:
                                self.language = tag[1].lower()
                        tagged = bool(buffer) or mute
                    if not mute:
                        ready, buffer = speech.sentences(buffer)
                        for s in ready:
                            self._say(s)
                message = await stream.get_final_message()
            if not mute:
                for s in speech.sentences(buffer, final=True)[0]:
                    self._say(s)
            return message
        except asyncio.CancelledError:
            heard = " ".join(t for at, t in self._spoken if at <= time.monotonic())
            if heard:
                self.history.append({"role": "assistant", "content": heard + " [interrotto dalla persona]"})
            raise
        finally:
            self._streaming = False

    async def _use(self, calls) -> list[dict]:
        loop = asyncio.get_running_loop()
        waits = []
        for c in calls:
            waits.append(loop.create_future())
            self._results[c.id] = waits[-1]
            self._out.put_nowait(("call", c.id, c.name, dict(c.input) if isinstance(c.input, dict) else {"?": c.input}))
        results = await asyncio.gather(*waits)
        for c in calls:
            del self._results[c.id]
        return [{"type": "tool_result", "tool_use_id": c.id, "is_error": r.get("ok") is False and "status" not in r,
                 "content": json.dumps(r, ensure_ascii=False)} for c, r in zip(calls, results)]

    # Voce

    def _say(self, text: str) -> None:
        if text := speech.plain(text):
            self._speech.put_nowait((self._epoch, self.language, text))

    async def _talk(self) -> None:
        while True:
            epoch, language, text = await self._speech.get()
            if epoch != self._epoch:
                continue
            if language is None:
                self._out.put_nowait(("done",))
                continue
            pcm = await asyncio.to_thread(self.engine.speak, text, language)
            if epoch != self._epoch:
                continue
            start = max(self._ends, time.monotonic())
            self._ends = start + len(pcm) / 48000
            self._spoken.append((start, text))
            self._out.put_nowait(("caption", "jarvis", text + " "))
            self._out.put_nowait(("audio", pcm))


def see(config, images, prompt):
    client = anthropic.Anthropic(api_key=config["ANTHROPIC_API_KEY"], timeout=40, max_retries=1)
    pictures = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(b).decode()}} for b in images]
    try:
        answer = client.beta.messages.create(
            model=config["JARVIS_CLAUDE_MODEL"], max_tokens=8000, output_config={"effort": "low"}, betas=BETAS,
            fallbacks="default", messages=[{"role": "user", "content": [*pictures, {"type": "text", "text": prompt}]}])
    except anthropic.AnthropicError as e:
        raise ToolError(f"Claude non ha analizzato l'immagine: {e}") from e
    return "".join(b.text for b in answer.content if b.type == "text")
