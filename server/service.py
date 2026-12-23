"""Runs a session: one method per API action.

Each turn is transcribe -> check distress -> update trust -> reply -> speak.
Nothing is written to the session until a reply exists, so a turn that fails
partway can simply be tried again.
"""

import base64
import hashlib
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace

from server import distress, feedback, margaret, rules
from server.errors import ApiError, ContentBlocked, NoSpeech
from server.models import (
    Assessment,
    Decision,
    Distress,
    Feedback,
    Line,
    ReplyDraft,
    Speaker,
    Speech,
    Status,
    Timings,
)
from server.providers import Providers
from server.sessions import Session, SessionStore

log = logging.getLogger("margaret")


@dataclass(frozen=True)
class Outcome:
    """Everything the API needs to describe the result of an action."""

    session: Session
    reply_text: str
    speaker: Speaker
    speech: Speech | None
    timings: Timings
    student_text: str | None = None

    @property
    def audio_b64(self) -> str | None:
        return base64.b64encode(self.speech.audio).decode() if self.speech else None


class RolePlayService:
    def __init__(self, providers: Providers, store: SessionStore):
        self._providers = providers
        self._store = store
        # Audio for our own fixed lines only, never anything a student said or
        # a generated reply. Saves money, and keeps the safety message speakable
        # during an outage once it has been spoken once.
        self._fixed_speech: dict[tuple[str, Speaker], Speech] = {}

    async def start(self) -> Outcome:
        timings = Timings()
        session = self._store.create()
        with _timed(timings, "total"):
            session.lines.append(Line(margaret.OPENING, by_student=False))
            speech = await self._speak(
                session, margaret.OPENING, Speaker.MARGARET, timings, fixed=True
            )
        return self._finish(
            "start", Outcome(session, margaret.OPENING, Speaker.MARGARET, speech, timings)
        )

    async def turn(
        self, session_id: str, *, audio: bytes | None = None, mime: str = "", text: str = ""
    ) -> Outcome:
        session = self._store.get(session_id)
        async with session.lock:
            session.require_active()
            timings = Timings()
            with _timed(timings, "total"):
                if audio is not None:
                    with _timed(timings, "stt"):
                        text = await self._providers.stt.transcribe(audio, mime, session.meter)
                text = text.strip()
                if not any(char.isalnum() for char in text):
                    raise NoSpeech()

                with _timed(timings, "classify"):
                    assessment = await self._assess(session, text)
                if assessment.distress is not Distress.NONE:
                    reply, speaker = self._pause(session, assessment.distress)
                    fixed = True
                else:
                    reply = await self._reply(session, text, assessment, timings)
                    speaker, fixed = Speaker.MARGARET, False
                speech = await self._speak(session, reply, speaker, timings, fixed=fixed)
            return self._finish("turn", Outcome(session, reply, speaker, speech, timings, text))

    async def resume(self, session_id: str) -> Outcome:
        session = self._store.get(session_id)
        async with session.lock:
            session.require_not_ended()
            timings = Timings()
            with _timed(timings, "total"):
                if session.status is Status.PAUSED:
                    session.status = Status.ACTIVE
                    session.lines.append(Line(margaret.WELCOME_BACK, by_student=False))
                speech = await self._speak(
                    session, margaret.WELCOME_BACK, Speaker.MARGARET, timings, fixed=True
                )
            return self._finish(
                "resume",
                Outcome(session, margaret.WELCOME_BACK, Speaker.MARGARET, speech, timings),
            )

    async def end(self, session_id: str) -> tuple[Session, Feedback]:
        """End the session. Safe to repeat: the same feedback is returned."""
        session = self._store.get(session_id)
        async with session.lock:
            if session.feedback is None:
                timings = Timings()
                with _timed(timings, "feedback"):
                    session.feedback = await self._feedback(session)
                session.status = Status.ENDED
                log.info(
                    "end session=%s feedback_ms=%d turns=%d cost_usd=%.6f",
                    _tag(session), timings.feedback,
                    len(feedback.student_lines(session.lines)), session.meter.usd,
                )  # fmt: skip
                # Only the feedback is needed from here on.
                session.lines.clear()
            return session, session.feedback

    async def _assess(self, session: Session, text: str) -> Assessment:
        """Classify the turn, with the more worried distress check winning.

        If the classifier is down this raises, so Margaret never replies to
        something that was not checked. Clear phrases are caught before that.
        """
        phrases = distress.screen(text)
        if distress.is_certain(phrases):
            return Assessment(distress=phrases)
        try:
            result = await self._providers.llm.classify(text, session.lines, session.meter)
        except ContentBlocked:
            # Too sensitive for the model to read means unsure, so ask.
            return Assessment(distress=Distress.POSSIBLE)
        worst = distress.most_serious(phrases, result.distress)
        return replace(result, distress=worst)

    def _pause(self, session: Session, level: Distress) -> tuple[str, Speaker]:
        # The student's words are deliberately left out of the history: they are
        # not part of the role-play and must not be replayed or quoted.
        session.status = Status.PAUSED
        return distress.MESSAGES[level], Speaker.SYSTEM

    async def _reply(
        self, session: Session, text: str, assessment: Assessment, timings: Timings
    ) -> str:
        state, direction = rules.advance(session.state, assessment)
        turn = len(session.lines)
        with _timed(timings, "reply"):
            try:
                draft = await self._providers.llm.reply(
                    text, session.lines, direction, session.meter
                )
            except ContentBlocked:
                draft = ReplyDraft("", Decision.REFUSES)
        approved = margaret.approve(draft, direction, turn)
        session.state = rules.record_decision(state, approved.decision)
        session.lines += [
            Line(text, by_student=True, assessment=assessment),
            Line(approved.text, by_student=False),
        ]
        return approved.text

    async def _feedback(self, session: Session) -> Feedback:
        if feedback.is_too_short(session.lines):
            return feedback.TOO_SHORT
        try:
            draft = await self._providers.llm.feedback(session.lines, session.meter)
        except (ApiError, ContentBlocked) as error:
            log.warning(
                "feedback fallback session=%s reason=%s", _tag(session), type(error).__name__
            )
            return feedback.from_signals(session.lines)
        return feedback.validate(draft, session.lines)

    async def _speak(
        self, session: Session, text: str, speaker: Speaker, timings: Timings, *, fixed: bool
    ) -> Speech | None:
        """Speak the text, or return None so the reply still arrives as text."""
        if fixed and (speech := self._fixed_speech.get((text, speaker))):
            return speech
        with _timed(timings, "tts"):
            try:
                speech = await self._providers.tts.speak(text, speaker, session.meter)
            except Exception as error:  # noqa: BLE001 - speech is optional, whatever failed
                log.warning("tts failed session=%s reason=%s", _tag(session), type(error).__name__)
                return None
        if fixed:
            self._fixed_speech[text, speaker] = speech
        return speech

    def _finish(self, action: str, outcome: Outcome) -> Outcome:
        """Log numbers and states only. Never log what anyone said."""
        session, t = outcome.session, outcome.timings
        log.info(
            "%s session=%s status=%s trust=%d willingness=%s stt=%d classify=%d reply=%d tts=%d total=%d"
            " audio=%s cost_usd=%.6f",
            action, _tag(session), session.status, session.state.trust, session.state.willingness,
            t.stt, t.classify, t.reply, t.tts, t.total,
            outcome.speech is not None, session.meter.usd,
        )  # fmt: skip
        return outcome


def _tag(session: Session) -> str:
    """A short label for logs. The real ID would let a reader join the session."""
    return hashlib.sha256(session.id.encode()).hexdigest()[:8]


@contextmanager
def _timed(timings: Timings, stage: str) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        setattr(timings, stage, round((time.perf_counter() - started) * 1000))
