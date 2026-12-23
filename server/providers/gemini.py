"""Gemini, the main language model.

Uses generateContent because it is stateless: the conversation stays in this
app's memory. https://aistudio.google.com/api-reference/generate-content
"""

import httpx

from server import pricing
from server.config import Settings
from server.errors import ContentBlocked
from server.models import CostMeter
from server.providers.http import Temporary, client, post
from server.providers.model import Prompt

URL = "https://generativelanguage.googleapis.com/v1beta/models"

_CATEGORIES = ("HARASSMENT", "HATE_SPEECH", "SEXUALLY_EXPLICIT", "DANGEROUS_CONTENT")
_UNFINISHED = {"MAX_TOKENS", "MALFORMED_RESPONSE", "FINISH_REASON_UNSPECIFIED"}


class GeminiBackend:
    name = "gemini"

    def __init__(
        self, settings: Settings, model: str, transport: httpx.AsyncBaseTransport | None = None
    ):
        self._key = settings.gemini_api_key.get_secret_value()
        self._thinking = settings.gemini_thinking_level
        self._model = model
        self._http = client(settings.model_timeout_s, transport)

    async def close(self) -> None:
        await self._http.aclose()

    async def complete(self, prompt: Prompt, meter: CostMeter) -> str:
        block = "OFF" if prompt.sensitive else "BLOCK_ONLY_HIGH"
        body = {
            "systemInstruction": {"parts": [{"text": prompt.system}]},
            "contents": [
                {"role": "model" if m.from_model else "user", "parts": [{"text": m.text}]}
                for m in prompt.messages
            ],
            "generationConfig": {
                "maxOutputTokens": prompt.max_tokens,
                "responseMimeType": "application/json",
                "responseJsonSchema": prompt.schema,
                "thinkingConfig": {"thinkingLevel": self._thinking},
            },
            "safetySettings": [
                {"category": f"HARM_CATEGORY_{name}", "threshold": block} for name in _CATEGORIES
            ],
        }
        response = await post(
            self._http,
            self._model,
            f"{URL}/{self._model}:generateContent",
            json=body,
            headers={"x-goog-api-key": self._key},
        )
        try:
            return self._read(response.json(), meter)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise Temporary() from None

    def _read(self, body: dict, meter: CostMeter) -> str:
        usage = body.get("usageMetadata", {})
        # Billed whether or not the answer turns out to be usable. Cached input
        # is counted at the full rate, so this never understates.
        output = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
        meter.add(pricing.model(self._model, usage.get("promptTokenCount", 0), output))
        candidates = body.get("candidates")
        if not candidates:
            raise ContentBlocked()
        reason = candidates[0].get("finishReason", "STOP")
        if reason != "STOP" and reason not in _UNFINISHED:
            raise ContentBlocked()
        parts = candidates[0]["content"]["parts"]
        return "".join(part["text"] for part in parts if not part.get("thought"))
