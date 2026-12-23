"""Gemini as the classifier, as Margaret, and as the feedback writer.

Uses generateContent because it is stateless: the conversation stays in this
app's memory. https://aistudio.google.com/api-reference/generate-content
"""

import asyncio
import json
from collections.abc import Callable
from typing import TypeVar

import httpx

from server import pricing, prompts
from server.config import Settings
from server.errors import ContentBlocked, ProviderError
from server.models import (
    AREAS,
    AreaFeedback,
    Assessment,
    CostMeter,
    Decision,
    Direction,
    Distress,
    Feedback,
    Line,
    ReplyDraft,
    Signal,
    Tone,
)
from server.providers.http import RETRY_PAUSE_S, Temporary, client, post

URL = "https://generativelanguage.googleapis.com/v1beta/models"

_CATEGORIES = ("HARASSMENT", "HATE_SPEECH", "SEXUALLY_EXPLICIT", "DANGEROUS_CONTENT")
_UNFINISHED = {"MAX_TOKENS", "MALFORMED_RESPONSE", "FINISH_REASON_UNSPECIFIED"}

T = TypeVar("T")


class GeminiModel:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._http = client(settings.model_timeout_s, transport)

    async def close(self) -> None:
        await self._http.aclose()

    async def classify(self, text: str, history: list[Line], meter: CostMeter) -> Assessment:
        return await self._ask(
            system=prompts.CLASSIFY,
            contents=[_content("user", prompts.classify_input(text, history))],
            schema=prompts.CLASSIFY_SCHEMA,
            max_tokens=200,
            parse=_parse_assessment,
            meter=meter,
            # It has to read threats and distress in order to report them.
            block="OFF",
        )

    async def reply(
        self, text: str, history: list[Line], direction: Direction, meter: CostMeter
    ) -> ReplyDraft:
        return await self._ask(
            system=prompts.reply_system(direction),
            contents=_conversation(text, history),
            schema=prompts.REPLY_SCHEMA,
            max_tokens=250,
            parse=lambda data: ReplyDraft(str(data["text"]), Decision(data["decision"])),
            meter=meter,
        )

    async def feedback(self, history: list[Line], meter: CostMeter) -> Feedback:
        return await self._ask(
            system=prompts.feedback_system(),
            contents=[_content("user", prompts.feedback_input(history))],
            schema=prompts.FEEDBACK_SCHEMA,
            max_tokens=700,
            parse=_parse_feedback,
            meter=meter,
        )

    async def _ask(
        self,
        *,
        system: str,
        contents: list[dict],
        schema: dict,
        max_tokens: int,
        parse: Callable[[dict], T],
        meter: CostMeter,
        block: str = "BLOCK_ONLY_HIGH",
    ) -> T:
        """Ask once, then once more on the fallback model. A busy model tends to
        stay busy, so the second try is more useful somewhere else."""
        key = self._settings.gemini_api_key.get_secret_value()
        if not key:
            raise ProviderError("The language model is not set up. GEMINI_API_KEY is missing.")
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {
                "maxOutputTokens": max_tokens,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
                "thinkingConfig": {"thinkingLevel": self._settings.gemini_thinking_level},
            },
            "safetySettings": [
                {"category": f"HARM_CATEGORY_{name}", "threshold": block} for name in _CATEGORIES
            ],
        }

        async def attempt(model: str) -> T:
            response = await post(
                self._http, model, f"{URL}/{model}:generateContent",
                json=body, headers={"x-goog-api-key": key},
            )  # fmt: skip
            return _read(response, model, parse, meter)

        try:
            return await attempt(self._settings.gemini_model)
        except Temporary:
            await asyncio.sleep(RETRY_PAUSE_S)
            return await attempt(self._settings.gemini_fallback_model)


def _content(role: str, text: str) -> dict:
    return {"role": role, "parts": [{"text": text}]}


def _conversation(text: str, history: list[Line]) -> list[dict]:
    """The full history as alternating turns, starting with the user's."""
    contents = [_content("user", "(The student knocks and comes in.)")]
    for line in [*history, Line(text, by_student=True)]:
        role = "user" if line.by_student else "model"
        if contents[-1]["role"] == role:
            contents[-1]["parts"].append({"text": line.text})
        else:
            contents.append(_content(role, line.text))
    return contents


def _read(response: httpx.Response, model: str, parse: Callable[[dict], T], meter: CostMeter) -> T:
    try:
        body = response.json()
        usage = body.get("usageMetadata", {})
        # Billed whether or not the answer turns out to be usable. Cached input
        # is counted at the full rate, so this never understates.
        meter.add(
            pricing.gemini(
                model,
                usage.get("promptTokenCount", 0),
                usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
            )
        )
        candidates = body.get("candidates")
        if not candidates:
            raise ContentBlocked()
        reason = candidates[0].get("finishReason", "STOP")
        if reason != "STOP" and reason not in _UNFINISHED:
            raise ContentBlocked()
        parts = candidates[0]["content"]["parts"]
        return parse(json.loads("".join(p["text"] for p in parts if not p.get("thought"))))
    except (ValueError, KeyError, TypeError, AttributeError):
        # Cut short or malformed. "from None" keeps its content out of logs.
        raise Temporary() from None


def _known(kind, values: list[str]) -> frozenset:
    return frozenset(kind(value) for value in values if value in set(kind))


def _parse_assessment(data: dict) -> Assessment:
    return Assessment(
        tone=Tone(data["tone"]),
        signals=_known(Signal, data["signals"]),
        offers=_known(Decision, data["offers"]) - {Decision.REFUSES, Decision.UNDECIDED},
        distress=Distress(data["distress"]),
    )


def _parse_feedback(data: dict) -> Feedback:
    return Feedback(
        **{
            area: AreaFeedback(
                strength=str(data[area]["strength"]),
                improvement=str(data[area]["improvement"]),
                quote=data[area].get("quote"),
            )
            for area in AREAS
        }
    )
