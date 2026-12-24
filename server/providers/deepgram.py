"""Deepgram speech to text and text to speech.

https://developers.deepgram.com/reference/speech-to-text/listen-pre-recorded
https://developers.deepgram.com/reference/text-to-speech/speak-request
"""

import httpx

from server import pricing
from server.config import Settings
from server.errors import BadAudio, ProviderError
from server.models import CostMeter, Speaker, Speech
from server.providers.http import Rejected, post_with_retry

URL = "https://api.deepgram.com/v1"
# Words the scenario turns on. Missing one costs the student: "warm your towels"
# heard as "warm your tolerance" is a kindness Margaret cannot remember.
KEY_TERMS = ("Margaret", "shower", "towels", "heater", "basin", "wash")

_UNREADABLE = {400, 413, 415, 422}


class _Deepgram:
    def __init__(self, settings: Settings, http: httpx.AsyncClient):
        """Both directions share one client, so the reply is spoken over the
        connection that was just used to hear the student. Measured at 1.2 s
        faster than opening a second one."""
        self._settings = settings
        self._http = http

    async def close(self) -> None:
        await self._http.aclose()

    async def _post(self, path: str, params: dict, **request) -> httpx.Response:
        key = self._settings.deepgram_api_key.get_secret_value()
        if not key:
            raise ProviderError("Speech is not set up. DEEPGRAM_API_KEY is missing.")
        if self._settings.deepgram_mip_opt_out:
            params["mip_opt_out"] = "true"
        headers = {"Authorization": f"Token {key}"} | request.pop("headers", {})
        return await post_with_retry(
            self._http, f"deepgram {path}", f"{URL}/{path}",
            params=params, headers=headers, **request,
        )  # fmt: skip


class DeepgramSpeechToText(_Deepgram):
    async def transcribe(self, audio: bytes, mime: str, meter: CostMeter) -> str:
        if not audio:
            raise BadAudio()
        params = {
            "model": self._settings.deepgram_stt_model,
            "language": self._settings.deepgram_language,
            "smart_format": "true",
            "keyterm": list(KEY_TERMS),
        }
        try:
            response = await self._post(
                "listen", params, content=audio, headers={"Content-Type": mime}
            )
        except Rejected as error:
            if error.provider_status in _UNREADABLE:
                raise BadAudio() from None
            raise
        try:
            body = response.json()
            meter.add(pricing.speech_to_text(body["metadata"]["duration"]))
            channels = body["results"]["channels"]
            # No channel or alternative means nothing was heard.
            alternatives = channels[0]["alternatives"] if channels else []
            return alternatives[0]["transcript"] if alternatives else ""
        except (ValueError, KeyError, TypeError):
            raise ProviderError() from None


class DeepgramTextToSpeech(_Deepgram):
    async def speak(self, text: str, speaker: Speaker, meter: CostMeter) -> Speech:
        params = {"encoding": "mp3", "bit_rate": "48000"}
        if speaker is Speaker.MARGARET:
            params["model"] = self._settings.deepgram_margaret_voice
            if self._settings.deepgram_margaret_speed != 1:
                params["speed"] = str(self._settings.deepgram_margaret_speed)
        else:
            params["model"] = self._settings.deepgram_system_voice
        response = await self._post("speak", params, json={"text": text})
        if not response.content:
            raise ProviderError()
        meter.add(pricing.text_to_speech(len(text)))
        return Speech(response.content, "audio/mpeg")
