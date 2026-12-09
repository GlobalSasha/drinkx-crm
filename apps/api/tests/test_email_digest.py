"""Tests for the daily email digest: SMTP sender, the task-based letter
(09.12.2026) and the runner switch. No DB, no SMTP — the task windows are
faked here; the real query is covered in test_digest_tasks.py.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------

import app.notifications.digest as digest_mod  # noqa: E402
import app.notifications.email_sender as sender_mod  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _settings(smtp_host: str = ""):
    return SimpleNamespace(
        smtp_host=smtp_host,
        smtp_port=587,
        smtp_user="u",
        smtp_password="p",
        smtp_from="DrinkX CRM <noreply@crm.drinkx.tech>",
    )


def _task(text: str, due, company: str | None = "Acme") -> dict:
    return {"text": text, "task_due_at": due, "lead_company_name": company}


def _windows(overdue=(), today=(), week=()):
    """Fake `open_tasks_due_between`: the digest asks three windows in order
    overdue → today → week; record the bounds it asked for."""
    answers = [list(overdue), list(today), list(week)]
    calls: list[dict] = []

    async def fake(_session, **kw):
        calls.append(kw)
        return answers[len(calls) - 1]

    return fake, calls


async def _build(fake_windows, *, now, tz=None, today=None):
    from zoneinfo import ZoneInfo

    captured: dict = {}

    async def fake_send(*, to: str, subject: str, html: str) -> bool:
        captured.update(to=to, subject=subject, html=html)
        return True

    with (
        patch.object(digest_mod, "open_tasks_due_between", fake_windows),
        patch.object(digest_mod, "send_email", fake_send),
    ):
        sent = await digest_mod.build_digest_for_user(
            AsyncMock(),
            user_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
            user_name="Кирилл",
            user_email="kirill@example.com",
            today=today or date(2026, 12, 9),
            tz=tz or ZoneInfo("Europe/Moscow"),
            now=now,
        )
    return sent, captured


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_stub_mode_logs_instead_of_sending():
    """SMTP_HOST="" → no aiosmtplib call, return True."""
    with (
        patch.object(sender_mod, "get_settings", return_value=_settings(smtp_host="")),
        # Make sure aiosmtplib import-then-send WOULD blow up if reached.
        patch.dict("sys.modules", {"aiosmtplib": MagicMock(send=AsyncMock(side_effect=AssertionError("must not be called")))}),
    ):
        ok = await sender_mod.send_email(
            to="me@example.com",
            subject="hi",
            html="<p>hello world</p>",
        )
    assert ok is True


@pytest.mark.asyncio
async def test_send_returns_false_on_smtp_error():
    """Real SMTP host but aiosmtplib.send raises → False, no propagation."""
    fake_aiosmtplib = MagicMock()
    fake_aiosmtplib.send = AsyncMock(side_effect=ConnectionError("relay down"))

    with (
        patch.object(sender_mod, "get_settings", return_value=_settings(smtp_host="smtp.example.com")),
        patch.dict("sys.modules", {"aiosmtplib": fake_aiosmtplib}),
    ):
        ok = await sender_mod.send_email(
            to="me@example.com",
            subject="hi",
            html="<p>hi</p>",
        )
    assert ok is False
    fake_aiosmtplib.send.assert_awaited_once()


NOW = datetime(2026, 12, 9, 5, 30, tzinfo=timezone.utc)  # 08:30 МСК


@pytest.mark.asyncio
async def test_digest_skips_when_no_tasks():
    fake, _ = _windows()
    sent, captured = await _build(fake, now=NOW)
    assert sent is False
    assert captured == {}


@pytest.mark.asyncio
async def test_digest_windows_follow_the_local_day():
    """Today ends at Moscow midnight, the week covers the next 7 days."""
    fake, calls = _windows(today=[_task("Позвонить", NOW + timedelta(hours=6))])
    await _build(fake, now=NOW)
    moscow_midnight = datetime(2026, 12, 9, 21, 0, tzinfo=timezone.utc)
    assert calls[0]["due_from"] is None and calls[0]["due_before"] == NOW
    assert calls[1]["due_from"] == NOW and calls[1]["due_before"] == moscow_midnight
    assert calls[2]["due_from"] == moscow_midnight
    assert calls[2]["due_before"] == moscow_midnight + timedelta(days=7)


@pytest.mark.asyncio
async def test_digest_renders_real_tasks_and_hides_empty_sections():
    fake, _ = _windows(
        overdue=[_task("Отправить КП", datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc), "Пятёрочка")],
        today=[_task("Перезвонить <ЛПР>", datetime(2026, 12, 9, 11, 0, tzinfo=timezone.utc), None)],
    )
    sent, captured = await _build(fake, now=NOW)
    html = captured["html"]
    assert sent is True
    assert captured["subject"] == "Задачи на 09.12.2026 — DrinkX CRM"
    assert "Просрочено · 1" in html and "Отправить КП" in html and "Пятёрочка" in html
    assert "05.12" in html
    assert "Сегодня · 1" in html and "14:00" in html  # 11:00 UTC → 14:00 МСК
    assert "&lt;ЛПР&gt;" in html and "Без лида" in html
    assert "На неделе" not in html
    assert "План на" not in html and "AI Brief" not in html


@pytest.mark.asyncio
async def test_digest_caps_a_section_and_points_to_tasks():
    due = datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)
    week = [_task(f"Задача-{i:02d}", due) for i in range(13)]
    fake, _ = _windows(week=week)
    _, captured = await _build(fake, now=NOW)
    html = captured["html"]
    assert "На неделе · 13" in html and "пт 11.12" in html
    assert "Задача-09" in html and "Задача-10" not in html
    assert "и ещё 3" in html


def test_recipient_allowlist_parses_and_empty_means_everyone():
    from app.scheduled.digest_runner import _recipient_allowlist

    assert _recipient_allowlist("") is None
    assert _recipient_allowlist(" , ") is None
    assert _recipient_allowlist(" Kirill.V@drinkx.tech , a@b.c") == {
        "kirill.v@drinkx.tech",
        "a@b.c",
    }


@pytest.mark.asyncio
async def test_runner_sends_nothing_while_digest_disabled(monkeypatch):
    """DIGEST_ENABLED off (default) → no user is even loaded."""
    from types import SimpleNamespace

    from app.scheduled import digest_runner

    monkeypatch.setattr(
        digest_runner, "get_settings",
        lambda: SimpleNamespace(digest_enabled=False, digest_recipients=""),
    )

    class _NoDb:
        async def execute(self, *a, **k):  # pragma: no cover — must not run
            raise AssertionError("disabled digest must not query users")

    assert await digest_runner.run_daily_digest_for_all_users(_NoDb()) == 0
