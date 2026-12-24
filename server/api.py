"""HTTP routes. Translation only: the behaviour lives in the service."""

import asyncio
from collections.abc import Coroutine
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from server import distress
from server.errors import ApiError, BadAudio, NoSpeech
from server.limits import Gate
from server.models import Distress
from server.schemas import (
    Ended,
    FeedbackOut,
    Health,
    KeyMomentOut,
    Reply,
    RetryStarted,
    SessionRequest,
    StateOut,
)
from server.service import Outcome, RolePlayService

MAX_TEXT_CHARS = 4000
MAX_TURN_ID_CHARS = 64
DISCONNECT_CHECK_S = 0.25

router = APIRouter(prefix="/api")


def get_service(request: Request) -> RolePlayService:
    return request.app.state.service


def get_gate(request: Request) -> Gate:
    return request.app.state.gate


Service = Annotated[RolePlayService, Depends(get_service)]
Entry = Annotated[Gate, Depends(get_gate)]


@router.get("/health")
async def health(request: Request) -> Health:
    return Health(ok=True, mock=request.app.state.settings.mock)


@router.post("/session")
async def start(request: Request, service: Service, gate: Entry) -> Reply:
    gate.new_session(request)
    return Reply.of(await service.start())


async def _while_connected(request: Request, work: Coroutine[None, None, Outcome]) -> Outcome:
    """Stop work whose caller has gone. The page lets a student resend a slow turn,
    and the first copy must not carry on and be counted as well."""
    task = asyncio.create_task(work)
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=DISCONNECT_CHECK_S)
            if not task.done() and await request.is_disconnected():
                raise ApiError("The request was abandoned.", status=499)
        return task.result()
    finally:
        task.cancel()


@router.post("/turn")
async def turn(
    request: Request,
    service: Service,
    gate: Entry,
    session_id: Annotated[str, Form()],
    audio: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str, Form()] = "",
    turn_id: Annotated[str, Form()] = "",
) -> Reply:
    turn_id = turn_id[:MAX_TURN_ID_CHARS]
    if len(text) > MAX_TEXT_CHARS:
        raise BadAudio("That turn is too long. Please say a little less.", status=413)
    if audio is None:
        if not text.strip():
            raise NoSpeech()
        # Someone typing that they are struggling is always answered.
        if distress.screen(text) is Distress.NONE:
            gate.new_turn(request)
        work = service.turn(session_id, text=text, turn_id=turn_id)
        return Reply.of(await _while_connected(request, work))
    gate.new_turn(request)
    recording = await audio.read()
    mime = audio.content_type or "application/octet-stream"
    work = service.turn(session_id, audio=recording, mime=mime, turn_id=turn_id)
    return Reply.of(await _while_connected(request, work))


@router.post("/resume")
async def resume(service: Service, body: SessionRequest) -> Reply:
    return Reply.of(await service.resume(body.session_id))


@router.post("/end")
async def end(service: Service, body: SessionRequest) -> Ended:
    session, feedback = await service.end(body.session_id)
    moment = session.key_moment
    return Ended(
        session_id=session.id,
        status=session.status,
        feedback=FeedbackOut.model_validate(feedback),
        key_moment=KeyMomentOut.of(moment, service.can_retry(session)) if moment else None,
        cost_usd=round(session.meter.usd, 6),
    )


@router.post("/retry")
async def retry(service: Service, body: SessionRequest) -> RetryStarted:
    """Opens a retry. Its one turn then goes to /turn, like any other."""
    session = await service.retry(body.session_id)
    return RetryStarted(
        session_id=session.id,
        status=session.status,
        state=StateOut.model_validate(session.state),
        margaret_before=session.retry_of.margaret_before,
        cost_usd=round(session.meter.usd, 6),
    )
