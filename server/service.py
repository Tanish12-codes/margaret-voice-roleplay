"""Runs a session: one method per API action.

Each turn is transcribe -> check distress -> update trust -> reply -> speak.
A turn is written to the session only once it is completely finished, so one that
fails or is abandoned partway can simply be sent again. The exception is a pause for
distress, which takes hold at once.
"""

import asyncio
import base64
import hashlib
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace

from server import distress, feedback, margaret, retry, rules
from server.errors import (
    ApiError,
    ContentBlocked,
    NoSpeech,
    RetryUnavailable,
    SessionPaused,
    TurnLimit,
)
from server.models import (
    Assessment,
    Attempt,
    Comparison,
    CostMeter,
    Decision,
    Distress,
    Feedback,
    KeyMoment,
    Line,
    ReplyDraft,
    Speaker,
    Speech,
    State,
    Status,
    Timings,
)
from server.providers import Providers
from server.sessions import Session, SessionStore

log = logging.getLogger("margaret")

# Someone in distress must not sit in silence while audio is made. After this
# long the safety message goes out as text, and the page can show it.
SAFETY_WAIT_S = 1.5


@dataclass(frozen=True)
class Outcome:
    """Everything the API needs to describe the result of an action."""

    session: Session
    reply_text: str
    speaker: Speaker
    speech: Speech | None
    timings: Timings
    student_text: str | None = None
    comparison: Comparison | None = None

    @property
    def audio_b64(self) -> str | None:
        return base64.b64encode(self.speech.audio).decode() if self.speech else None


class RolePlayService:
    def __init__(self, providers: Providers, store: SessionStore, turns_per_session: int = 0):
        self._turns_per_session = turns_per_session
        self._providers = providers
        self._store = store
        # Audio for our own fixed lines only, never anything a student said or a
        # generated reply. Made once and shared, so its cost belongs to the
        # server rather than to any one session.
        self._fixed: dict[tuple[str, Speaker], asyncio.Task[Speech | None]] = {}
        self._shared_meter = CostMeter()

    async def close(self) -> None:
        for task in list(self._fixed.values()):
            task.cancel()
        await self._providers.close()

    async def start(self) -> Outcome:
        timings = Timings()
        session = self._store.create()
        # Get the safety messages ready before anyone could need them.
        for message in distress.MESSAGES.values():
            self._fixed_speech(message, Speaker.SYSTEM)
        with _timed(timings, "total"):
            session.lines.append(Line(margaret.OPENING, by_student=False))
            speech = await self._speak(
                session, margaret.OPENING, Speaker.MARGARET, timings, fixed=True
            )
        return self._finish(
            "start", Outcome(session, margaret.OPENING, Speaker.MARGARET, speech, timings)
        )

    async def turn(
        self,
        session_id: str,
        *,
        audio: bytes | None = None,
        mime: str = "",
        text: str = "",
        turn_id: str = "",
    ) -> Outcome:
        stored = self._store.get(session_id)
        async with stored.lock:
            session = stored.current
            if turn_id and session.last_turn and session.last_turn[0] == turn_id:
                return session.last_turn[1]  # Its reply was lost. It must not count twice.
            session.require_active()
            self._require_turns_left(session, text)
            timings = Timings()
            comparison = None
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
                    stored.key_moment = None  # Not offered again, even after a resume.
                    speech = await self._speak(session, reply, speaker, timings, fixed=True)
                else:
                    reply, state = await self._reply(session, text, assessment, timings)
                    speaker = Speaker.MARGARET
                    speech = await self._speak(session, reply, speaker, timings, fixed=False)
                    # Nothing below here waits, so these always change together.
                    session.meter.turns += 1
                    moment = KeyMoment(
                        Attempt(text, reply, session.state.trust, state.trust, assessment),
                        session.state,
                        tuple(session.lines),
                    )
                    session.state = state
                    session.lines += [
                        Line(text, by_student=True, assessment=assessment),
                        Line(reply, by_student=False),
                    ]
                    if session.retry_of:
                        comparison = self._finish_retry(stored, session, moment.attempt)
                    elif not session.was_paused:
                        session.key_moment = retry.worst(session.key_moment, moment)
            outcome = Outcome(session, reply, speaker, speech, timings, text, comparison)
            session.last_turn = (turn_id, outcome)
            return self._finish("turn", outcome)

    def _require_turns_left(self, session: Session, text: str) -> None:
        # Someone typing that they are struggling is always answered.
        if not self._has_turns_left(session) and distress.screen(text) is Distress.NONE:
            raise TurnLimit()

    def _has_turns_left(self, session: Session) -> bool:
        return not self._turns_per_session or session.meter.turns < self._turns_per_session

    def can_retry(self, session: Session) -> bool:
        return session.key_moment is not None and self._has_turns_left(session)

    async def retry(self, session_id: str) -> Session:
        """Go back to just before the key moment. Safe to repeat: a retry that is
        still waiting for its turn is carried on, not started again."""
        stored = self._store.get(session_id)
        async with stored.lock:
            if stored.current.status is Status.PAUSED:
                raise SessionPaused()
            if stored.retry and stored.retry.status is Status.ACTIVE:
                return stored.retry
            if stored.status is not Status.ENDED or stored.key_moment is None:
                raise RetryUnavailable()
            if not self._has_turns_left(stored):
                raise TurnLimit()
            stored.begin_retry()
            log.info("retry session=%s", _tag(stored))
            return stored.retry

    def _finish_retry(self, stored: Session, session: Session, second: Attempt) -> Comparison:
        """A retry is one turn. Its result stays only so a lost reply can be resent."""
        session.status = Status.ENDED
        session.lines.clear()
        first = session.retry_of.attempt
        return Comparison(
            first=first,
            second=second,
            better=retry.is_better(first, second),
            note=retry.note(first, second),
            can_retry=self.can_retry(stored),
        )

    async def resume(self, session_id: str) -> Outcome:
        stored = self._store.get(session_id)
        async with stored.lock:
            session = stored.current
            session.require_not_ended()
            timings = Timings()
            line = margaret.welcome_back(session.state.mood)
            with _timed(timings, "total"):
                if session.status is Status.PAUSED:
                    session.status = Status.ACTIVE
                    session.lines.append(Line(line, by_student=False))
                speech = await self._speak(session, line, Speaker.MARGARET, timings, fixed=True)
            return self._finish(
                "resume",
                Outcome(session, line, Speaker.MARGARET, speech, timings),
            )

    async def end(self, session_id: str) -> tuple[Session, Feedback]:
        """End the session, or a retry of it. Safe to repeat: the same feedback is
        returned, and nothing done in a retry changes it."""
        session = self._store.get(session_id)
        async with session.lock:
            session.retry = None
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
                # From here on only the feedback is needed, and the key moment with the
                # lines before it, in case the student wants to try it again. The store
                # drops both when the ended session expires.
                if feedback.is_too_short(session.lines):
                    session.key_moment = None
                session.lines.clear()
                session.last_turn = None
            return session, session.feedback

    async def _assess(self, session: Session, text: str) -> Assessment:
        """Classify the turn, with the more worried distress check winning.

        If the classifier is down and the phrases raise no doubt, this raises, so
        Margaret never replies to something that was not checked.
        """
        phrases = distress.screen(text)
        if distress.is_certain(phrases):
            return Assessment(distress=phrases)
        try:
            result = await self._providers.llm.classify(text, session.lines, session.meter)
        except ContentBlocked:
            # Too sensitive for the model to read means unsure, so ask.
            return Assessment(distress=Distress.POSSIBLE)
        except ApiError:
            # No model to ask, so look harder. Any doubt at all means step out.
            phrases = distress.screen(text, alone=True)
            if phrases is Distress.NONE:
                raise
            return Assessment(distress=phrases)
        worst = distress.most_serious(phrases, result.distress)
        return replace(result, distress=worst)

    def _pause(self, session: Session, level: Distress) -> tuple[str, Speaker]:
        # The student's words are deliberately left out of the history: they are
        # not part of the role-play and must not be replayed or quoted.
        session.status = Status.PAUSED
        session.was_paused = True
        return distress.MESSAGES[level], Speaker.SYSTEM

    async def _reply(
        self, session: Session, text: str, assessment: Assessment, timings: Timings
    ) -> tuple[str, State]:
        state, direction = rules.advance(session.state, assessment)
        turn = len(session.lines)
        with _timed(timings, "reply"):
            try:
                draft = await self._providers.llm.reply(
                    text, session.lines, direction, session.meter
                )
            except ContentBlocked:
                draft = ReplyDraft("", Decision.REFUSES)
        said = [*session.lines, Line(text, by_student=True, assessment=assessment)]
        approved = margaret.approve(draft, direction, turn, said)
        return approved.text, rules.record_decision(state, approved.decision, direction)

    async def _feedback(self, session: Session) -> Feedback:
        if feedback.is_too_short(session.lines):
            return feedback.AFTER_DISTRESS if session.was_paused else feedback.TOO_SHORT
        try:
            draft = await self._providers.llm.feedback(session.lines, session.meter)
        except (ApiError, ContentBlocked) as error:
            log.warning(
                "feedback fallback session=%s reason=%s", _tag(session), type(error).__name__
            )
            return feedback.from_signals(session.lines)
        return feedback.validate(draft, session.lines, was_paused=session.was_paused)

    async def _speak(
        self, session: Session, text: str, speaker: Speaker, timings: Timings, *, fixed: bool
    ) -> Speech | None:
        """Speak the text, or return None so the reply still arrives as text."""
        with _timed(timings, "tts"):
            if not fixed:
                return await self._synthesise(text, speaker, session.meter)
            limit = SAFETY_WAIT_S if speaker is Speaker.SYSTEM else None
            # shield: if we stop waiting, the audio still finishes for next time.
            waiting = asyncio.shield(self._fixed_speech(text, speaker))
            try:
                return await asyncio.wait_for(waiting, limit)
            except TimeoutError:
                log.warning("safety message sent as text session=%s", _tag(session))
                return None

    def _fixed_speech(self, text: str, speaker: Speaker) -> asyncio.Task[Speech | None]:
        """The shared audio for one of our own lines, made on first use."""
        key = (text, speaker)
        task = self._fixed.get(key)
        # A failed attempt leaves None, so try again next time it is needed.
        if task is None or (task.done() and (task.cancelled() or task.result() is None)):
            task = asyncio.create_task(self._synthesise(text, speaker, self._shared_meter))
            self._fixed[key] = task
        return task

    async def _synthesise(self, text: str, speaker: Speaker, meter: CostMeter) -> Speech | None:
        try:
            return await self._providers.tts.speak(text, speaker, meter)
        except Exception as error:  # noqa: BLE001 - speech is optional, whatever failed
            log.warning("tts failed speaker=%s reason=%s", speaker, type(error).__name__)
            return None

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
