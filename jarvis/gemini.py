"""Gemini Live: voce in tempo reale di Google."""

from __future__ import annotations

import asyncio

from google import genai
from google.genai import errors, types

from .providers import Reconnect
from .registry import ToolError


class Link:
    has_search = True
    resumes = True      # Google conserva la conversazione: basta il segno che ha dato
    note = ""

    def __init__(self, config, prompt, tools, search, handle=None, connect=None, report=None):
        self.config, self.handle = config, handle
        declared = [types.Tool(function_declarations=[
            types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.schema(),
                                      behavior=types.Behavior.BLOCKING) for t in tools])]
        if search:
            declared.insert(0, types.Tool(google_search=types.GoogleSearch()))
        live = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=prompt,
            tools=declared,
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=config["JARVIS_VOICE"]))),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            session_resumption=types.SessionResumptionConfig(handle=handle),
            context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        )
        self._open = (connect or self._google)(live)

    def _google(self, live):
        client = genai.Client(api_key=self.config["GEMINI_API_KEY"], http_options={"api_version": "v1beta"})
        return client.aio.live.connect(model=self.config["JARVIS_MODEL"], config=live)

    async def __aenter__(self):
        self.session = await self._open.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self._open.__aexit__(*exc)

    async def text(self, text: str) -> None:
        await self.session.send_realtime_input(text=text)

    async def audio(self, pcm: bytes) -> None:
        await self.session.send_realtime_input(audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))

    async def audio_end(self) -> None:
        await self.session.send_realtime_input(audio_stream_end=True)

    async def result(self, id: str, name: str, result: dict) -> None:
        await self.session.send_tool_response(function_responses=[
            types.FunctionResponse(id=id, name=name, response=result)])

    async def events(self):
        while True:
            async for msg in self.session.receive():
                for event in self._read(msg):
                    yield event
            await asyncio.sleep(0)

    def _read(self, msg):
        update = msg.session_resumption_update
        if update and update.resumable and update.new_handle:
            yield "handle", update.new_handle
        if msg.go_away:
            raise Reconnect
        if msg.tool_call:
            for call in msg.tool_call.function_calls or []:
                yield "call", call.id, call.name, dict(call.args or {})
        if msg.tool_call_cancellation:
            yield "cancel", msg.tool_call_cancellation.ids or []
        content = msg.server_content
        if not content:
            return
        if content.interrupted:
            yield ("interrupted",)
        for who, piece in (("user", content.input_transcription), ("jarvis", content.output_transcription)):
            if piece and piece.text:
                yield "caption", who, piece.text
        for part in (content.model_turn.parts or []) if content.model_turn else []:
            if part.inline_data and part.inline_data.data:
                yield "audio", part.inline_data.data
        if content.turn_complete:
            yield ("done",)


def see(config, images, prompt):
    client = genai.Client(api_key=config["GEMINI_API_KEY"], http_options={"timeout": 40_000})
    parts = [types.Part.from_bytes(data=b, mime_type="image/jpeg") for b in images]
    try:
        return client.models.generate_content(model=config["JARVIS_VISION_MODEL"], contents=[*parts, prompt]).text or ""
    except errors.APIError as e:
        raise ToolError(f"Google non ha analizzato l'immagine: {e.code} {e.message}") from e
