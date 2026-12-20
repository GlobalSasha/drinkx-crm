"""Gmail client: a lost connection is retried, and reported as a failure.

The production server loses about one connection in ten to Google. Without a
retry every such loss cost a 60-second wait and a skipped 5-minute tick.
"""
from __future__ import annotations

import pytest

from app.inbox.gmail_client import GmailClient


class _Call:
    def __init__(self, seen: list[dict]):
        self._seen = seen

    def execute(self, **kwargs):
        self._seen.append(kwargs)
        raise TimeoutError("timed out")


class _Service:
    """Every Gmail call ends in `.execute()`, whatever the chain before it."""

    def __init__(self, seen: list[dict]):
        self._seen = seen

    def __getattr__(self, name):
        return lambda **kwargs: _Call(self._seen) if name in {"list", "get", "getProfile"} else self


@pytest.fixture
def client(monkeypatch):
    seen: list[dict] = []
    c = GmailClient.__new__(GmailClient)
    monkeypatch.setattr(c, "_client", lambda: _Service(seen), raising=False)
    return c, seen


@pytest.mark.asyncio
async def test_history_failure_is_not_an_empty_mailbox(client):
    c, seen = client
    assert await c.get_history(start_history_id="100") is None
    assert seen == [{"num_retries": 2}]


@pytest.mark.asyncio
async def test_every_call_retries(client):
    c, seen = client
    assert await c.list_messages() == []
    assert await c.get_message("m1") is None
    assert await c.get_profile() is None
    assert seen == [{"num_retries": 2}] * 3


def test_connection_timeout_is_short(monkeypatch):
    built: dict = {}
    monkeypatch.setattr(
        "app.inbox.gmail_client.build", lambda *a, **kw: built.update(kw) or object()
    )
    c = GmailClient.__new__(GmailClient)
    c._service = None
    c._creds = type("Creds", (), {"expired": False, "refresh_token": None})()
    c._client()
    assert built["http"].http.timeout == 15
    assert "credentials" not in built
