"""Groq, an optional second language model for when Gemini is busy or down.

https://console.groq.com/docs/structured-outputs
"""

import httpx

from server import pricing
from server.config import Settings
from server.models import CostMeter
from server.providers.http import Rejected, Temporary, client, post
from server.providers.model import Prompt

URL = "https://api.groq.com/openai/v1/chat/completions"

# These models always reason a little. The answer needs room after that.
_REASONING_ROOM = 400


class GroqBackend:
    name = "groq"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._key = settings.groq_api_key.get_secret_value()
        self._model = settings.groq_model
        self._effort = settings.groq_reasoning_effort
        self._http = client(settings.model_timeout_s, transport)

    async def close(self) -> None:
        await self._http.aclose()

    async def complete(self, prompt: Prompt, meter: CostMeter) -> str:
        messages = [{"role": "system", "content": prompt.system}]
        messages += [
            {"role": "assistant" if m.from_model else "user", "content": m.text}
            for m in prompt.messages
        ]
        body = {
            "model": self._model,
            "messages": messages,
            "max_completion_tokens": prompt.max_tokens + _REASONING_ROOM,
            "reasoning_effort": self._effort,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": prompt.schema},
            },
        }
        headers = {"Authorization": f"Bearer {self._key}"}
        try:
            response = await post(self._http, "groq", URL, json=body, headers=headers)
        except Rejected as error:
            # Groq answers 400 when the model wrote invalid JSON, even in strict
            # mode. That varies from run to run, so it is worth another try.
            if error.provider_status == 400:
                raise Temporary() from None
            raise
        try:
            data = response.json()
            usage = data["usage"]
            meter.add(
                pricing.model(self._model, usage["prompt_tokens"], usage["completion_tokens"])
            )
            # Any reasoning comes back in a separate field, which is ignored.
            return data["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, TypeError, IndexError):
            raise Temporary() from None
