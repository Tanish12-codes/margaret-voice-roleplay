"""Application entry point: uvicorn server.main:app"""

import asyncio
import logging
import mimetypes
import traceback
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartParser
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from server.api import router
from server.config import Settings
from server.errors import ApiError, BadAudio, SessionNotFound
from server.limits import Gate
from server.providers import Providers, create_providers
from server.service import RolePlayService
from server.sessions import SWEEP_EVERY_S, SessionStore

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

log = logging.getLogger("margaret")


def create_app(
    settings: Settings | None = None,
    providers: Providers | None = None,
    web_dir: Path = WEB_DIR,
) -> FastAPI:
    settings = settings or Settings()
    _configure_logging(settings.log_level)
    providers = providers or create_providers(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        log.info("starting mock=%s %s", settings.mock, settings.summary())
        if missing := settings.missing_keys():
            log.warning("missing keys: %s (set MOCK=1 to run without)", ", ".join(missing))
        sweeping = asyncio.create_task(_sweep(store))
        yield
        sweeping.cancel()
        await app.state.service.close()

    app = FastAPI(title="Margaret voice role-play", lifespan=lifespan)
    app.state.settings = settings
    store = SessionStore(settings.session_ttl_minutes * 60, settings.max_sessions)
    app.state.service = RolePlayService(providers, store, settings.turns_per_session)
    app.state.gate = Gate(settings)
    _limit_uploads(app, int(settings.max_audio_mb * 1024 * 1024))
    _handle_errors(app)
    app.include_router(router)
    if web_dir.is_dir():
        # Windows can map .js to text/plain, which browsers refuse to run.
        mimetypes.add_type("text/javascript", ".js")
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    return app


async def _sweep(store: SessionStore) -> None:
    """Delete expired sessions on time, even when nobody is using the server."""
    while True:
        await asyncio.sleep(SWEEP_EVERY_S)
        store.drop_expired()


def _configure_logging(level: str) -> None:
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log.setLevel(level.upper())


class _TooLarge(Exception):
    """Raised while reading a body, to stop the app reading any more of it."""


class Guard:
    """The outer edge of the app: size limit, caching rule and last-resort errors.

    Plain ASGI, because the framework's own middleware helper hides from routes
    that the browser has disconnected, and /api/turn relies on knowing.
    """

    def __init__(self, app: ASGIApp, max_bytes: int):
        self._app, self._max_bytes = app, max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        too_long = _error(BadAudio("That recording is too long.", status=413))
        length = Headers(scope=scope).get("content-length", "")
        if length.isdigit() and int(length) > self._max_bytes:
            await too_long(scope, receive, send)
            return

        started, received = False, 0

        async def receive_counted() -> Message:
            # The length above is optional, so count what really arrives.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self._max_bytes:
                raise _TooLarge()
            return message

        async def send_marked(message: Message) -> None:
            nonlocal started
            if received > self._max_bytes:
                return  # The framework reports a body it could not read as a 400.
            if message["type"] == "http.response.start":
                started = True
                if scope["path"].startswith("/api"):
                    MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self._app(scope, receive_counted, send_marked)
        except _TooLarge:
            pass
        except Exception as error:  # noqa: BLE001 - last line of defence
            # Handled here rather than by the server, whose traceback would
            # include the message, and so possibly what a student said.
            frame = traceback.extract_tb(error.__traceback__)[-1]
            place = f"{Path(frame.filename).name}:{frame.lineno}"
            log.error("%s crashed type=%s at=%s", scope["path"], type(error).__name__, place)
            if not started:
                await _error(ApiError())(scope, receive, send)
            return
        if received > self._max_bytes and not started:
            await too_long(scope, receive, send)


def _limit_uploads(app: FastAPI, max_bytes: int) -> None:
    # Uploads normally spill to a temporary file above 1 MB. Recordings must
    # never be stored, so hold them in memory and cap their size instead.
    MultiPartParser.spool_max_size = max_bytes
    app.add_middleware(Guard, max_bytes=max_bytes)


def _error(error: ApiError) -> JSONResponse:
    body = {"error": {"code": error.code, "message": error.message}}
    return JSONResponse(body, status_code=error.status)


def _handle_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def known(request: Request, error: ApiError) -> JSONResponse:
        log.warning("%s failed code=%s status=%d", request.url.path, error.code, error.status)
        return _error(error)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # session_id is the only required field, so anything else is the upload.
        fields = {part for item in error.errors() for part in item["loc"]}
        return _error(BadAudio() if "audio" in fields else SessionNotFound())

    @app.exception_handler(HTTPException)
    async def http(request: Request, error: HTTPException) -> JSONResponse:
        body = {"error": {"code": "http_error", "message": str(error.detail)}}
        return JSONResponse(body, status_code=error.status_code, headers=error.headers)


app = create_app()
