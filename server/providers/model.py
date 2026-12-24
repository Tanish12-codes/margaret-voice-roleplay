"""The language model: prompts in, checked answers out, whoever serves them.

Every backend gets the same prompts and passes the same checks, so Margaret and
the safety rules do not depend on which one happened to answer.
"""

import asyncio
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol, TypeVar

from server import prompts
from server.errors import ProviderError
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
from server.providers.http import RETRY_PAUSE_S, Temporary

T = TypeVar("T")


@dataclass(frozen=True)
class Message:
    text: str
    from_model: bool = False


@dataclass(frozen=True)
class Prompt:
    system: str
    messages: tuple[Message, ...]
    schema: dict
    max_tokens: int
    # The classifier has to read threats and distress in order to report them.
    sensitive: bool = False


class Backend(Protocol):
    name: str

    async def complete(self, prompt: Prompt, meter: CostMeter) -> str:
        """Return the JSON text. Raises ContentBlocked or ProviderError."""
        ...

    async def close(self) -> None: ...


class PromptedModel:
    """Asks the first backend, then the second once if that fails."""

    def __init__(self, backends: Sequence[Backend]):
        self._backends = backends

    async def close(self) -> None:
        for backend in self._backends:
            await backend.close()

    async def classify(self, text: str, history: list[Line], meter: CostMeter) -> Assessment:
        prompt = Prompt(
            system=prompts.CLASSIFY,
            messages=(Message(prompts.classify_input(text, history)),),
            schema=prompts.CLASSIFY_SCHEMA,
            max_tokens=200,
            sensitive=True,
        )
        return await self._ask(prompt, _parse_assessment, meter)

    async def reply(
        self, text: str, history: list[Line], direction: Direction, meter: CostMeter
    ) -> ReplyDraft:
        # Their latest words may hold a promise too, unless it came with force.
        latest = [] if direction.state.pressured else [Line(text, by_student=True)]
        known = [*history, *latest]
        prompt = Prompt(
            system=prompts.reply_system(direction, known),
            messages=_conversation(text, history),
            schema=prompts.reply_schema(known),
            max_tokens=250,
        )
        return await self._ask(prompt, _parse_reply, meter)

    async def feedback(self, history: list[Line], meter: CostMeter) -> Feedback:
        prompt = Prompt(
            system=prompts.feedback_system(),
            messages=(Message(prompts.feedback_input(history)),),
            schema=prompts.FEEDBACK_SCHEMA,
            max_tokens=700,
        )
        return await self._ask(prompt, _parse_feedback, meter)

    async def _ask(self, prompt: Prompt, parse: Callable[[dict], T], meter: CostMeter) -> T:
        if not self._backends:
            raise ProviderError("The language model is not set up. GEMINI_API_KEY is missing.")
        first, second = self._backends[0], self._backends[-1]
        try:
            return await _attempt(first, prompt, parse, meter)
        except ProviderError as error:
            # The same company will refuse the same request twice. Another may
            # not, and there is no need to wait before asking it. Each prompt
            # carries the whole conversation, so nothing is lost by switching.
            if first.name == second.name:
                if not isinstance(error, Temporary):
                    raise
                await asyncio.sleep(RETRY_PAUSE_S)
        return await _attempt(second, prompt, parse, meter)


async def _attempt(
    backend: Backend, prompt: Prompt, parse: Callable[[dict], T], meter: CostMeter
) -> T:
    answer = await backend.complete(prompt, meter)
    try:
        return parse(json.loads(answer))
    except (ValueError, KeyError, TypeError, AttributeError):
        # Cut short or malformed. "from None" keeps its content out of logs.
        raise Temporary() from None


def _conversation(text: str, history: list[Line]) -> tuple[Message, ...]:
    """The full history as strictly alternating turns, starting with the student."""
    messages = [Message("(The student knocks and comes in.)")]
    for line in [*history, Line(text, by_student=True)]:
        from_model = not line.by_student
        if messages[-1].from_model == from_model:
            messages[-1] = Message(f"{messages[-1].text}\n{line.text}", from_model)
        else:
            messages.append(Message(line.text, from_model))
    return tuple(messages)


def _known(kind, values: list[str]) -> frozenset:
    return frozenset(kind(value) for value in values if value in set(kind))


def _parse_assessment(data: dict) -> Assessment:
    return Assessment(
        tone=Tone(data["tone"]),
        signals=_known(Signal, data["signals"]),
        offers=_known(Decision, data["offers"]) - {Decision.REFUSES, Decision.UNDECIDED},
        distress=Distress(data["distress"]),
    )


def _parse_reply(data: dict) -> ReplyDraft:
    return ReplyDraft(str(data["text"]), Decision(data["decision"]), data.get("recall"))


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
