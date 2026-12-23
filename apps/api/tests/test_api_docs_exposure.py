"""Описание API не должно быть доступно без входа на боевом сервере."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app

DOC_PATHS = ("/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect")


@pytest.mark.parametrize(("app_env", "expected"), [("production", 404), ("development", 200)])
def test_api_docs_only_outside_production(monkeypatch, app_env, expected):
    monkeypatch.setattr(get_settings(), "app_env", app_env)
    client = TestClient(create_app())
    assert {p: client.get(p).status_code for p in DOC_PATHS} == dict.fromkeys(DOC_PATHS, expected)
    assert client.get("/health").status_code == 200
