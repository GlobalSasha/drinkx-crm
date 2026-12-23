"""Недоступная очередь: API отвечает быстро, задания не зависают «в работе».

БЫЛО: отправка задачи при недоступном Redis повторяла подключение ~19 секунд
в общем цикле, и всё это время API не отвечал никому.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

from tests.conftest import POSTGRES_AVAILABLE
from tests.test_arch02_job_lifecycle import _user, _workspace, call

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


def test_every_way_of_sending_fails_fast_in_the_api_process():
    """Настоящий celery_app в отдельном процессе, порт заведомо закрыт."""
    code = textwrap.dedent(
        """
        import time
        import app.main
        from app.scheduled.celery_app import celery_app
        from app.scheduled.jobs import send_push

        for name, send in {
            "send_task": lambda: celery_app.send_task("app.scheduled.jobs.run_export", args=["1"]),
            "delay": lambda: send_push.delay("1"),
            "countdown": lambda: send_push.apply_async(args=["1"], countdown=5),
        }.items():
            started = time.monotonic()
            try:
                send()
            except Exception:
                pass
            else:
                raise SystemExit(name + ": сбой не замечен")
            spent = time.monotonic() - started
            if spent > 2:
                raise SystemExit(f"{name}: {spent:.1f} с")
        """
    )
    import os

    env = {**os.environ, "REDIS_URL": "redis://127.0.0.1:1/0"}
    done = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=100
    )
    assert done.returncode == 0, done.stderr[-1500:]


def test_worker_keeps_its_own_settings():
    """Настройки отправки — только для API: worker'у нужны обычные повторы."""
    code = (
        "from app.scheduled.celery_app import celery_app as a;"
        "assert a.conf.result_backend.startswith('redis');"
        "assert not a.conf.broker_transport_options"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-1500:]


@pytest.fixture
def broken_queue(monkeypatch):
    from app.scheduled.celery_app import celery_app
    from app.scheduled.jobs import lead_agent_refresh_suggestion

    def broken(*a, **kw):
        raise ConnectionError("redis down")

    monkeypatch.setattr(celery_app, "send_task", broken)
    monkeypatch.setattr(lead_agent_refresh_suggestion, "delay", broken)


@skip_no_pg
@pytest.mark.asyncio
async def test_base_update_upload_is_closed_with_a_clear_error(db, broken_queue):
    from sqlalchemy import select

    from app.base_update.models import IngestJob

    ws = await _workspace(db, "Q-upload")
    head = await _user(db, ws.id, "Head", role="head")
    r = await call(
        db, head, "POST", "/api/base-update/jobs",
        files={"files": ("a.md", b"# Card", "text/markdown")},
    )
    assert r.status_code == 503 and "Не удалось запустить" in r.json()["detail"]
    job = (await db.execute(select(IngestJob).where(IngestJob.workspace_id == ws.id))).scalar_one()
    await db.refresh(job)
    assert job.status == "failed" and job.error


@skip_no_pg
@pytest.mark.asyncio
async def test_base_update_apply_can_be_pressed_again(db, broken_queue):
    from app.base_update.models import IngestJob

    ws = await _workspace(db, "Q-apply")
    head = await _user(db, ws.id, "Head", role="head")
    job = IngestJob(workspace_id=ws.id, user_id=head.id, status="ready")
    db.add(job)
    await db.commit()

    r = await call(db, head, "POST", f"/api/base-update/jobs/{job.id}/apply")
    assert r.status_code == 503
    await db.refresh(job)
    assert job.status == "ready"


@skip_no_pg
@pytest.mark.asyncio
async def test_daily_plan_is_not_left_generating(db, broken_queue):
    from datetime import date

    from sqlalchemy import select

    from app.daily_plan.models import DailyPlan

    ws = await _workspace(db, "Q-plan")
    user = await _user(db, ws.id, "Manager")
    r = await call(
        db, user, "POST", f"/daily-plans/{date.today()}/regenerate", raise_errors=False
    )
    assert r.status_code == 503, r.text
    plan = (await db.execute(select(DailyPlan).where(DailyPlan.user_id == user.id))).scalar_one()
    await db.refresh(plan)
    assert plan.status == "failed"


@skip_no_pg
@pytest.mark.asyncio
async def test_agent_refresh_answers_503(db, broken_queue):
    from tests.test_arch02_job_lifecycle import _lead

    ws = await _workspace(db, "Q-agent")
    user = await _user(db, ws.id, "Manager")
    lead = await _lead(db, ws.id, "Ромашка", user.id)
    await db.commit()
    r = await call(db, user, "POST", f"/leads/{lead.id}/agent/suggestion/refresh")
    assert r.status_code == 503
