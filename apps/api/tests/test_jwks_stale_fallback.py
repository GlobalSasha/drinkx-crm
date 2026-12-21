"""Сбой связи с Supabase не должен ронять проверку входа.

Ключи JWKS кэшируются на 10 минут. Если при обновлении Supabase на миг
недоступен, а прежние ключи есть, продолжаем проверять токены по ним,
а не отвечаем 503 на любой запрос.
"""
from __future__ import annotations

import time

import httpx
import pytest
from fastapi import HTTPException

from app.auth import jwt as jwt_mod

KEYS = {"keys": [{"kid": "k1", "kty": "EC"}]}


@pytest.fixture(autouse=True)
def _clean_cache(monkeypatch):
    monkeypatch.setattr(jwt_mod, "_JWKS_CACHE", {"data": None, "fetched_at": 0.0})
    monkeypatch.setattr(
        jwt_mod, "get_settings", lambda: type("S", (), {"supabase_url": "https://sb.test"})()
    )


def _client(monkeypatch, handler):
    calls = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        return handler(request)

    real = httpx.AsyncClient
    monkeypatch.setattr(
        jwt_mod.httpx, "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(_handler), **kw),
    )
    return calls


def _unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("timed out", request=request)


async def test_expired_cache_survives_supabase_blip(monkeypatch):
    jwt_mod._JWKS_CACHE.update(data=KEYS, fetched_at=time.time() - 3600)
    calls = _client(monkeypatch, _unreachable)

    assert await jwt_mod._fetch_jwks() == KEYS
    assert len(calls) == 1


async def test_after_blip_retries_soon_not_every_request(monkeypatch):
    jwt_mod._JWKS_CACHE.update(data=KEYS, fetched_at=time.time() - 3600)
    calls = _client(monkeypatch, _unreachable)

    await jwt_mod._fetch_jwks()
    await jwt_mod._fetch_jwks()
    assert len(calls) == 1  # второй запрос не стучится в Supabase сразу же


async def test_without_cached_keys_still_503(monkeypatch):
    _client(monkeypatch, _unreachable)

    with pytest.raises(HTTPException) as exc:
        await jwt_mod._fetch_jwks()
    assert exc.value.status_code == 503


async def test_fresh_keys_replace_old_when_supabase_answers(monkeypatch):
    jwt_mod._JWKS_CACHE.update(data=KEYS, fetched_at=time.time() - 3600)
    new = {"keys": [{"kid": "k2", "kty": "EC"}]}
    _client(monkeypatch, lambda req: httpx.Response(200, json=new))

    assert await jwt_mod._fetch_jwks() == new
