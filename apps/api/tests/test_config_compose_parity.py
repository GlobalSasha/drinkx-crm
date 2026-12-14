"""Every Settings field must reach the production containers (BUG-51).

The production compose file has no ``env_file:``: a container sees only the
keys listed under ``&api-env``. A Settings field missing there is silently
stuck on its default even when the server's .env sets it.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from app.config import Settings

COMPOSE = Path(__file__).resolve().parents[3] / "infra" / "production" / "docker-compose.yml"

# Fields that are deliberately NOT forwarded from .env (set per service or
# irrelevant in containers). Keep this list short and explained.
NOT_FORWARDED: set[str] = set()


def _services() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_every_settings_field_is_forwarded_to_api_worker_beat() -> None:
    expected = {name.upper() for name in Settings.model_fields} - NOT_FORWARDED
    services = _services()
    for svc in ("api", "worker", "beat"):
        env = set(services[svc]["environment"])
        missing = sorted(expected - env)
        assert not missing, f"{svc}: not forwarded from .env: {missing}"


def test_web_knows_internal_api_url() -> None:
    assert _services()["web"]["environment"]["INTERNAL_API_URL"] == "http://api:8000"


def test_worker_and_beat_wait_for_migrated_api() -> None:
    services = _services()
    for svc in ("worker", "beat"):
        dep = services[svc]["depends_on"]["api"]
        assert dep["condition"] == "service_healthy", svc
