import os

# server.main builds an app on import. Tests must never use real keys.
os.environ["MOCK"] = "1"

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from server.config import Settings
from server.main import create_app
from server.providers import create_providers


class Api:
    """The API as the web page uses it."""

    def __init__(self, client: TestClient):
        self.http = client

    def start(self) -> str:
        return self.http.post("/api/session").json()["session_id"]

    def turn(self, session_id, text=None, audio=None, mime="audio/webm", turn_id=None):
        files = {"audio": ("turn.webm", audio, mime)} if audio is not None else None
        data = {"session_id": session_id} | ({"text": text} if text is not None else {})
        data |= {"turn_id": turn_id} if turn_id else {}
        return self.http.post("/api/turn", data=data, files=files)

    def say(self, session_id, *texts) -> list[dict]:
        replies = [self.turn(session_id, text) for text in texts]
        assert all(reply.status_code == 200 for reply in replies)
        return [reply.json() for reply in replies]

    def resume(self, session_id):
        return self.http.post("/api/resume", json={"session_id": session_id})

    def retry(self, session_id):
        return self.http.post("/api/retry", json={"session_id": session_id})

    def end(self, session_id):
        return self.http.post("/api/end", json={"session_id": session_id})


@pytest.fixture
def make_api():
    """Build an API, optionally swapping providers: make_api(tts=Broken())."""
    clients = []

    def make(settings=None, **swaps) -> Api:
        settings = settings or Settings(_env_file=None, mock=True)
        providers = replace(create_providers(settings), **swaps)
        client = TestClient(create_app(settings, providers))
        clients.append(client.__enter__())
        return Api(client)

    yield make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def api(make_api) -> Api:
    return make_api()
