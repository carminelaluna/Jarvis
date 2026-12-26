"""ChatGPT e Claude: le librerie vere parlano con servizi finti su questo computer. Nessuna chiave, nessuna rete."""

import asyncio
import base64
import json
import time

import numpy as np
import pytest
from test_voice import until
from websockets.asyncio.server import serve

from jarvis import chatgpt, claude, speech
from jarvis.brain import Brain
from jarvis.registry import TOOLS


def run(rig, config, provider, scenario, start):
    async def go():
        async with start() as service:
            config.values.update(JARVIS_PROVIDER=provider, OPENAI_API_KEY="finta", ANTHROPIC_API_KEY="finta")
            audio = []
            brain = Brain(config, rig, rig.ctx.memory, rig.events.append, audio.append)
            rig.notify = brain.say
            job = asyncio.create_task(brain.run())
            try:
                await scenario(brain, service, audio)
            finally:
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)
    asyncio.run(go())


def said(rig, who="jarvis"):
    return "".join(e["text"] for e in rig.events if e["type"] == "caption" and e["who"] == who)


def kinds(rig):
    return [e["type"] for e in rig.events]


# ---------- ChatGPT

class FakeOpenAI:
    def __init__(self, monkeypatch):
        self.patch, self.got, self.links, self.count = monkeypatch, [], [], 0

    async def __aenter__(self):
        self.server = await serve(self.link, "127.0.0.1", 0)
        port = self.server.sockets[0].getsockname()[1]
        self.patch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{port}/v1")
        return self

    async def __aexit__(self, *_):
        self.server.close()

    async def link(self, ws):
        self.links.append(ws)
        async for raw in ws:
            self.got.append(json.loads(raw))

    def types(self):
        return [m["type"] for m in self.got]

    async def push(self, type, **data):
        self.count += 1
        await self.links[-1].send(json.dumps({"type": type, "event_id": f"e{self.count}", **data}))

    async def voice(self, text, seconds, item="i1"):
        same = dict(item_id=item, response_id="r1", output_index=0, content_index=0)
        await self.push("response.output_audio_transcript.delta", delta=text, **same)
        await self.push("response.output_audio.delta", delta=base64.b64encode(bytes(int(48000 * seconds))).decode(), **same)

    async def done(self, status="completed", output=(), **details):
        await self.push("response.done", response={"id": "r1", "object": "realtime.response", "status": status,
                                                   "output": list(output), **details})


@pytest.fixture
def openai_service(monkeypatch):
    return lambda: FakeOpenAI(monkeypatch)


def call(name, args, id="c1"):
    return {"type": "function_call", "id": "f1", "call_id": id, "name": name, "status": "completed",
            "arguments": json.dumps(args)}


def test_chatgpt_si_presenta_e_parla(rig, config, openai_service):
    async def scenario(brain, service, audio):
        brain.set_mic(True)
        brain.hear(b"\1\0" * 640)
        await until(lambda: "input_audio_buffer.append" in service.types())
        request, setup = service.links[0].request, service.got[0]["session"]
        assert request.path == "/v1/realtime?model=gpt-realtime-2.1-mini"
        assert request.headers["Authorization"] == "Bearer finta"
        assert setup["type"] == "realtime" and setup["audio"]["input"]["format"]["rate"] == 24000
        assert "web_search" in [t["name"] for t in setup["tools"]]
        sent = next(m for m in service.got if m["type"] == "input_audio_buffer.append")
        assert len(base64.b64decode(sent["audio"])) == 1920       # 640 campioni a 16 kHz sono 960 a 24
        await service.voice("Buonasera.", .5)
        await service.push("conversation.item.input_audio_transcription.completed", item_id="u1", content_index=0,
                           transcript="ciao", usage={"type": "duration", "seconds": 1})
        await service.done()
        await until(lambda: "turn_complete" in kinds(rig))
        assert len(audio[0]) == 24000 and said(rig) == "Buonasera." and said(rig, "user") == "ciao"
    run(rig, config, "chatgpt", scenario, openai_service)


def test_chatgpt_usa_gli_strumenti_e_risponde_una_volta_sola(rig, config, openai_service, monkeypatch):
    monkeypatch.setattr(TOOLS["now"], "handler", lambda ctx: "mezzogiorno")

    async def scenario(brain, service, audio):
        brain.say("che ore sono?")
        await until(lambda: "response.create" in service.types())
        await service.done(output=[call("now", {}, "a"), call("now", {}, "b")])
        await until(lambda: service.types().count("response.create") == 2)
        results = [m["item"] for m in service.got if m.get("item", {}).get("type") == "function_call_output"]
        assert {r["call_id"] for r in results} == {"a", "b"} and "mezzogiorno" in results[0]["output"]
        await asyncio.sleep(.1)
        assert service.types().count("response.create") == 2
    run(rig, config, "chatgpt", scenario, openai_service)


def test_chatgpt_interrotto_non_esegue_strumenti_a_meta(rig, config, openai_service, monkeypatch):
    done = []
    monkeypatch.setattr(TOOLS["now"], "handler", lambda ctx: done.append(1) or "x")

    async def scenario(brain, service, audio):
        brain.say("racconta")
        await until(lambda: "response.create" in service.types())
        await service.voice("Una lunga storia", 10)
        await until(lambda: audio)
        await service.push("input_audio_buffer.speech_started", audio_start_ms=0, item_id="u1")
        await service.done("cancelled", [call("now", {})])
        await until(lambda: "conversation.item.truncate" in service.types())
        cut = next(m for m in service.got if m["type"] == "conversation.item.truncate")
        assert cut["item_id"] == "i1" and cut["audio_end_ms"] < 2000 and "interrupted" in kinds(rig)
        await asyncio.sleep(.1)
        assert done == []
    run(rig, config, "chatgpt", scenario, openai_service)


def test_chatgpt_avviso_durante_una_risposta_aspetta(rig, config, openai_service):
    async def scenario(brain, service, audio):
        brain.say("ciao")
        await until(lambda: "response.create" in service.types())
        brain.say("[SISTEMA] promemoria")
        await until(lambda: service.types().count("conversation.item.create") == 2)
        assert service.types().count("response.create") == 1 and "response.cancel" not in service.types()
        await service.done()
        await until(lambda: service.types().count("response.create") == 2)
    run(rig, config, "chatgpt", scenario, openai_service)


def test_chatgpt_ricollegato_ricorda_la_conversazione(rig, config, openai_service):
    async def scenario(brain, service, audio):
        brain.say("mi chiamo Ada")
        await until(lambda: "response.create" in service.types())
        await service.voice("Piacere, Ada.", .1)
        await until(lambda: audio)
        await service.links[0].close()
        await until(lambda: len(service.links) == 2 and service.types().count("session.update") == 2, 6)
        prompt = [m for m in service.got if m["type"] == "session.update"][1]["session"]["instructions"]
        assert "Persona: mi chiamo Ada" in prompt and "Tu: Piacere, Ada." in prompt
    run(rig, config, "chatgpt", scenario, openai_service)


def test_chatgpt_senza_credito_si_ferma(rig, config, openai_service):
    async def scenario(brain, service, audio):
        brain.say("ciao")
        await until(lambda: "response.create" in service.types())
        await service.push("error", error={"type": "insufficient_quota", "code": "insufficient_quota",
                                           "message": "You exceeded your current quota"})
        await until(lambda: "error" in kinds(rig))
        assert "OpenAI" in next(e for e in rig.events if e["type"] == "error")["text"]
    run(rig, config, "chatgpt", scenario, openai_service)


def test_da_16_a_24_khz():
    wave = (np.sin(np.arange(16000) * 2 * np.pi * 440 / 16000) * 9000).astype("<i2")
    up = chatgpt.Upsampler()
    out = np.frombuffer(b"".join(up(wave[i:i + 640].tobytes()) for i in range(0, 16000, 640)), "<i2")
    assert len(out) == 24000
    assert np.argmax(np.abs(np.fft.rfft(out))) == 440


# ---------- Claude

class FakeAnthropic:
    """Risponde alle richieste con i messaggi in fila, nello stesso formato a eventi del servizio vero."""

    def __init__(self, monkeypatch):
        self.patch, self.requests, self.replies, self.gate = monkeypatch, [], [], None

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", 0)
        self.patch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}")
        self.patch.setattr(speech, "load", lambda report: FakeEngine())
        return self

    async def __aexit__(self, *_):
        self.server.close()

    async def serve(self, reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode()
            size = next(int(x.split(":")[1]) for x in head.split("\r\n") if x.lower().startswith("content-length"))
            self.requests.append((head, json.loads(await reader.readexactly(size))))
            reply = self.replies.pop(0)
            if isinstance(reply, tuple):
                code, message = reply
                body = json.dumps({"type": "error", "error": {"type": "authentication_error" if code == 401 else "api_error", "message": message}}).encode()
                writer.write(f"HTTP/1.1 {code} x\r\ncontent-type: application/json\r\nx-should-retry: false\r\n"
                             f"content-length: {len(body)}\r\nconnection: close\r\n\r\n".encode() + body)
            else:
                writer.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\nconnection: close\r\n\r\n")
                await self.stream(writer, reply)
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    async def stream(self, writer, blocks):
        def send(type, **data):
            writer.write(f"event: {type}\ndata: {json.dumps({'type': type, **data})}\n\n".encode())
        send("message_start", message={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
             "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
        for i, block in enumerate(blocks):
            if isinstance(block, str):
                send("content_block_start", index=i, content_block={"type": "text", "text": ""})
                for k in range(0, len(block), 7):
                    send("content_block_delta", index=i, delta={"type": "text_delta", "text": block[k:k + 7]})
                    await writer.drain()
                if self.gate:
                    await self.gate.wait()
            else:
                name, args = block
                send("content_block_start", index=i, content_block={"type": "tool_use", "id": f"t{i}", "name": name, "input": {}})
                send("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": json.dumps(args)})
            send("content_block_stop", index=i)
        stop = "tool_use" if any(isinstance(b, tuple) for b in blocks) else "end_turn"
        send("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"output_tokens": 5})
        send("message_stop")


class FakeEngine:
    """Sente «parola» in ogni blocco pieno di uni, e per voce dà un decimo di secondo a carattere."""

    class vad:
        @staticmethod
        def run(_names, feed):
            return np.array([[float(feed["input"][0, -1] > 0)]]), feed["state"]

    def listen(self, samples):
        return "apri la musica"

    def speak(self, text, language):
        return bytes(4800 * len(text))


@pytest.fixture
def anthropic_service(monkeypatch):
    return lambda: FakeAnthropic(monkeypatch)


VOICE, SILENCE = np.full(640, 9000, "<i2").tobytes(), bytes(1280)


def test_claude_ascolta_ragiona_e_parla(rig, config, anthropic_service):
    async def scenario(brain, service, audio):
        service.replies = [["[it] Subito, signore. La musica sta partendo adesso."]]
        brain.set_mic(True)
        for pcm in [SILENCE] * 10 + [VOICE] * 20 + [SILENCE] * 25:
            brain.hear(pcm)
        await until(lambda: "turn_complete" in kinds(rig))
        head, body = service.requests[0]
        assert "authorization: bearer finta" in head.lower() and "/v1/messages" in head
        assert body["model"] == "claude-opus-5-6" and body["output_config"] == {"effort": "low"}
        assert body["messages"][0]["content"][0]["text"] == "apri la musica"
        names = [t["name"] for t in body["tools"]]
        assert names.count("web_search") == 1 and "look_at_screen" in names
        assert said(rig, "user") == "apri la musica" and len(audio) == 2
        assert said(rig) == "Subito, signore. La musica sta partendo adesso. "
    run(rig, config, "claude", scenario, anthropic_service)


def test_claude_strumento_e_conferma(rig, config, anthropic_service, monkeypatch):
    off = []
    monkeypatch.setattr(TOOLS["power"], "handler", lambda ctx, action: off.append(action) or "ok")

    async def scenario(brain, service, audio):
        service.replies = [[("power", {"action": "shutdown"})], ["[it] Confermi sullo schermo."], ["[it] Fatto."]]
        brain.say("spegni")
        await until(lambda: len(service.requests) == 2)
        messages = service.requests[1][1]["messages"]
        result = messages[2]["content"][0]
        assert messages[1]["content"][0]["type"] == "tool_use" and result["tool_use_id"] == "t0"
        assert "in_attesa_di_conferma" in result["content"] and off == []
        await rig.resolve(next(iter(rig.pending)), True)
        await until(lambda: len(service.requests) == 3)
        assert off == ["shutdown"]
    run(rig, config, "claude", scenario, anthropic_service)


def test_claude_interrotto_ricorda_solo_cio_che_ha_detto(rig, config, anthropic_service):
    async def scenario(brain, service, audio):
        service.replies = [["[it] Prima frase abbastanza lunga. Seconda frase che nessuno sentirà. "], ["[it] Va bene."]]
        service.gate = asyncio.Event()
        brain.say("racconta")
        await until(lambda: len(audio) == 2)
        brain.say("basta")
        await until(lambda: "interrupted" in kinds(rig))
        service.gate.set()
        await until(lambda: len(service.requests) == 2)
        messages = service.requests[1][1]["messages"]
        assert messages[1] == {"role": "assistant", "content": "Prima frase abbastanza lunga. [interrotto dalla persona]"}
        assert messages[2]["content"][0]["text"] == "basta"
    run(rig, config, "claude", scenario, anthropic_service)


def test_claude_interrotto_dopo_aver_finito_di_scrivere(rig, config, anthropic_service):
    async def scenario(brain, service, audio):
        service.replies = [["[it] Prima frase abbastanza lunga. Seconda frase che nessuno sentirà."], ["[it] Va bene."]]
        brain.say("racconta")
        await until(lambda: "turn_complete" in kinds(rig))
        brain.say("basta")
        await until(lambda: len(service.requests) == 2)
        note = service.requests[1][1]["messages"][2]["content"]
        assert "fino a «Prima frase abbastanza lunga.»" in note[0]["text"] and note[1]["text"] == "basta"
    run(rig, config, "claude", scenario, anthropic_service)


def test_claude_tace_se_non_si_parla_con_lui(rig, config, anthropic_service):
    async def scenario(brain, service, audio):
        service.replies = [["[silenzio]"]]
        brain.say("passami il sale")
        await until(lambda: "turn_complete" in kinds(rig))
        assert audio == [] and said(rig) == ""
    run(rig, config, "claude", scenario, anthropic_service)


def test_claude_chiave_rifiutata(rig, config, anthropic_service):
    async def scenario(brain, service, audio):
        service.replies = [(401, "invalid x-api-key")] * 5
        brain.say("ciao")
        await until(lambda: "error" in kinds(rig))
        error = next(e for e in rig.events if e["type"] == "error")
        assert "Anthropic" in error["text"] and error["need_key"] and len(service.requests) == 1
    run(rig, config, "claude", scenario, anthropic_service)


def test_claude_dopo_un_errore_ripete_la_domanda(rig, config, anthropic_service):
    async def scenario(brain, service, audio):
        service.replies = [(500, "guasto"), ["[it] Eccomi, signore."]]
        brain.say("ci sei?")
        await until(lambda: "turn_complete" in kinds(rig), 6)
        assert service.requests[1][1]["messages"][0]["content"][0]["text"] == "ci sei?"
    run(rig, config, "claude", scenario, anthropic_service)


# ---------- Scelta del servizio

def test_cambiare_servizio_non_porta_con_se_la_conversazione(rig, config):
    brain = Brain(config, rig, rig.ctx.memory, rig.events.append, lambda pcm: None)
    brain.say("un segreto")
    config.values["JARVIS_PROVIDER"] = "claude"
    brain._texts.clear()
    brain._link()
    assert not brain._said


def test_frasi():
    ready, rest = speech.sentences("Sì. Sono le tre e mezza. Vuole altro")
    assert ready == ["Sì. Sono le tre e mezza."] and rest == "Vuole altro"
    assert speech.plain("**Ecco** [il sito](https://x.it)") == "Ecco il sito"


@pytest.mark.skipif(any(not (speech.MODELS / f).exists() for f in speech.FILES), reason="modelli non scaricati")
def test_ascolto_e_voce_veri():
    engine = speech.load(lambda text: None)
    pcm = np.frombuffer(engine.speak("Che tempo farà domani a Bologna?", "it"), "<i2").astype(np.float32)
    pcm = np.interp(np.arange(0, len(pcm), 1.5), np.arange(len(pcm)), pcm)
    pcm = np.concatenate([np.zeros(16000), pcm, np.zeros(24000)]).astype("<i2").tobytes()
    turns, events = speech.Turns(engine.vad), []
    for i in range(0, len(pcm), 1280):
        events += turns.feed(pcm[i:i + 1280])
    assert events[0] == "start" and len(events) == 2
    start = time.monotonic()
    text = engine.listen(events[1]).lower()
    assert "domani" in text and "bologna" in text and time.monotonic() - start < 5
