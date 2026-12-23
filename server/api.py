"""HTTP routes. Translation only: the behaviour lives in the service."""

import asyncio
from collections.abc import Coroutine
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from server.errors import ApiError, BadAudio, NoSpeech
from server.schemas import Ended, FeedbackOut, Health, Reply, SessionRequest
from server.service import Outcome, RolePlayService

MAX_TEXT_CHARS = 4000
DISCONNECT_CHECK_S = 0.25

router = APIRouter(prefix="/api")


def get_service(request: Request) -> RolePlayService:
    return request.app.state.service


Service = Annotated[RolePlayService, Depends(get_service)]


@router.get("/health")
async def health(request: Request) -> Health:
    return Health(ok=True, mock=request.app.state.settings.mock)


@router.post("/session")
async def start(service: Service) -> Reply:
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
    session_id: Annotated[str, Form()],
    audio: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str, Form()] = "",
) -> Reply:
    if len(text) > MAX_TEXT_CHARS:
        raise BadAudio("That turn is too long. Please say a little less.", status=413)
    if audio is None:
        if not text.strip():
            raise NoSpeech()
        return Reply.of(await _while_connected(request, service.turn(session_id, text=text)))
    recording = await audio.read()
    mime = audio.content_type or "application/octet-stream"
    work = service.turn(session_id, audio=recording, mime=mime)
    return Reply.of(await _while_connected(request, work))


@router.post("/resume")
async def resume(service: Service, body: SessionRequest) -> Reply:
    return Reply.of(await service.resume(body.session_id))


@router.post("/end")
async def end(service: Service, body: SessionRequest) -> Ended:
    session, feedback = await service.end(body.session_id)
    return Ended(
        session_id=session.id,
        status=session.status,
        feedback=FeedbackOut.model_validate(feedback),
        cost_usd=round(session.meter.usd, 6),
    )
