"""Sessions, held in memory only. Run a single server process."""

import asyncio
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from server.errors import ProviderError, SessionEnded, SessionNotFound, SessionPaused
from server.models import CostMeter, Feedback, Line, State, Status


@dataclass
class Session:
    id: str
    state: State = field(default_factory=State)
    status: Status = Status.ACTIVE
    # Stays true after a resume: it changes how the feedback may be worded.
    was_paused: bool = False
    lines: list[Line] = field(default_factory=list)
    meter: CostMeter = field(default_factory=CostMeter)
    feedback: Feedback | None = None
    last_used: float = 0.0
    # Requests for one session run one at a time, so a double click cannot
    # interleave two turns or end a session halfway through one.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def require_active(self) -> None:
        if self.status is Status.PAUSED:
            raise SessionPaused()
        self.require_not_ended()

    def require_not_ended(self) -> None:
        if self.status is Status.ENDED:
            raise SessionEnded()


class SessionStore:
    def __init__(self, ttl_s: float, limit: int, clock: Callable[[], float] = time.monotonic):
        self._sessions: dict[str, Session] = {}
        self._ttl_s, self._limit, self._clock = ttl_s, limit, clock

    def create(self) -> Session:
        self._drop_expired()
        if len(self._sessions) >= self._limit:
            raise ProviderError("The service is busy. Please try again soon.", status=503)
        session = Session(id=secrets.token_urlsafe(16), last_used=self._clock())
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session:
        self._drop_expired()
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionNotFound()
        session.last_used = self._clock()
        return session

    def _drop_expired(self) -> None:
        oldest = self._clock() - self._ttl_s
        for key in [k for k, s in self._sessions.items() if s.last_used < oldest]:
            del self._sessions[key]
