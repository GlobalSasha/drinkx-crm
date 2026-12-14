"""План 032 (трек T4): фоновые задачи, AI-обогащение, экспорт, base_update.

BUG-25 — сбой обогащения оставлял запуск в `running` (MissingGreenlet после rollback).
BUG-26 — клиент Redis, закэшированный на процесс, умирал на второй задаче Celery.
BUG-27 — импорт / экспорт / cron-задачи застревали в `running` после ошибки SQL.
BUG-28 — `apply_diff_item` лениво читал `lead.contacts` и видел удалённые карточки.
BUG-29 — выгрузка в JSON и YAML падала на `Decimal` в сумме сделки.
BUG-30 — base_update: контакт с неверными именами полей, `R_MANUAL` писал не в
          тот контакт, одна ошибка в базе ломала все следующие карточки.

Тесты с базой пропускаются без Postgres; чистые — выполняются всегда.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
import yaml

import app.main  # noqa: F401 — настраивает мапперы SQLAlchemy
import app.utm.models  # noqa: F401 — worker импорта пишет в справочники UTM
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


# ===========================================================================
# Обвязка
# ===========================================================================

async def _workspace(db, name: str):
    from app.auth.models import Workspace

    ws = Workspace(name=name, plan="pro", sprint_capacity_per_week=20)
    db.add(ws)
    await db.flush()
    return ws


async def _user(db, workspace_id, name: str, role: str = "manager"):
    from app.auth.models import User

    u = User(
        workspace_id=workspace_id,
        email=f"{name.lower()}-{uuid.uuid4().hex}@example.com",
        name=name,
        role=role,
    )
    db.add(u)
    await db.flush()
    return u


async def _default_pipeline(db, workspace):
    from app.pipelines.models import Pipeline, Stage

    p = Pipeline(workspace_id=workspace.id, name="Основная", type="sales", position=0)
    db.add(p)
    await db.flush()
    s = Stage(pipeline_id=p.id, name="Новые", position=0, color="#aabbcc", rot_days=14)
    db.add(s)
    await db.flush()
    workspace.default_pipeline_id = p.id
    await db.flush()
    return p, s


async def _lead(db, workspace_id, name, owner_id=None, **fields):
    from app.leads import repositories as repo

    return await repo.create_lead(
        db, workspace_id, dict(company_name=name, **fields),
        assigned_to=owner_id,
        assignment_status="assigned" if owner_id else "pool",
    )


async def _fresh_session():
    from tests.conftest import _test_session_factory

    return _test_session_factory()


@pytest.fixture(autouse=True)
def no_queue(monkeypatch):
    """Ни одного настоящего вызова Celery (push после уведомления и т.п.)."""
    from app.scheduled.celery_app import celery_app

    sent: list[tuple] = []
    monkeypatch.setattr(
        celery_app, "send_task", lambda name, *a, **kw: sent.append((name, a, kw))
    )
    return sent


def _worker_on(db, monkeypatch):
    """Worker из `scheduled/jobs.py` работает на тестовой сессии."""
    from app.scheduled import jobs as jobs_mod

    class _Holder:
        async def __aenter__(self):
            return db

        async def __aexit__(self, *exc):
            return False

    class _Engine:
        async def dispose(self):
            return None

    monkeypatch.setattr(
        jobs_mod, "_build_task_engine_and_factory", lambda: (_Engine(), lambda: _Holder())
    )
    return jobs_mod


# ===========================================================================
# BUG-26 — клиент Redis на каждый event loop свой
# ===========================================================================

@pytest.mark.parametrize(
    "getter_path",
    [
        "app.enrichment.sources.cache:get_redis",
        "app.import_export.redis_bytes:get_bytes_redis",
    ],
)
def test_get_redis_and_bytes_redis_survive_two_sequential_asyncio_run_loops(getter_path):
    """Каждая задача Celery — свой `asyncio.run`. Клиент, созданный в первом
    цикле, во втором уже привязан к закрытому циклу («Event loop is closed»)."""
    import importlib

    module_name, attr = getter_path.split(":")
    module = importlib.import_module(module_name)
    getter = getattr(module, attr)
    getter.cache_clear()

    async def _task():
        first = getter()
        # внутри одного цикла клиент переиспользуется
        assert getter() is first
        return first, asyncio.get_running_loop()

    client_a, loop_a = asyncio.run(_task())
    client_b, loop_b = asyncio.run(_task())

    assert loop_a.is_closed() and loop_a is not loop_b
    assert client_a is not client_b, "второй задаче достался клиент закрытого цикла"
    # клиент закрытого цикла не копится в кэше
    assert loop_a not in module._CLIENTS

    getter.cache_clear()
    assert len(module._CLIENTS) == 0


@pytest.mark.asyncio
async def test_flush_pending_email_dispatches_uses_the_given_session_factory(monkeypatch):
    """Задача Celery передаёт свою фабрику сессий; общая (с пулом, привязанным
    к чужому циклу) при этом не трогается."""
    from app.automation_builder import dispatch

    used: list[str] = []

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, *a, **kw):
            used.append("task-factory")
            return SimpleNamespace(scalar_one_or_none=lambda: None)

    def _global_factory():
        raise AssertionError("общая фабрика не должна использоваться из задачи")

    async def _send_email(**kw):
        return True

    monkeypatch.setattr(dispatch, "get_session_factory", _global_factory)
    monkeypatch.setattr(dispatch, "send_email", _send_email)

    pending = [
        dispatch.PendingDispatch(
            activity_id=uuid.uuid4(), to="a@example.com", subject="s", body="b",
            automation_id=uuid.uuid4(), template_id=uuid.uuid4(),
        )
    ]
    await dispatch.flush_pending_email_dispatches(
        pending, session_factory=lambda: _Session()
    )
    assert used == ["task-factory"]


# ===========================================================================
# BUG-29 — Decimal в JSON / YAML
# ===========================================================================

def test_export_json_and_yaml_with_decimal_deal_amount():
    from app.import_export.exporters import export_json, export_yaml, leads_to_rows

    lead = SimpleNamespace(
        company_name="ООО Кофе",
        deal_amount=Decimal("1629000.50"),
        fit_score=Decimal("8.50"),
        tags_json=["a"],
    )
    rows = leads_to_rows([lead, SimpleNamespace(company_name="Без суммы", deal_amount=None)])

    as_json = json.loads(export_json(rows).decode("utf-8"))
    assert as_json[0]["deal_amount"] == 1629000.5
    assert as_json[0]["fit_score"] == "8.50"
    assert as_json[1]["deal_amount"] == ""

    as_yaml = yaml.safe_load(export_yaml(rows).decode("utf-8"))
    assert as_yaml[0]["deal_amount"] == 1629000.5
    assert as_yaml[0]["company_name"] == "ООО Кофе"


# ===========================================================================
# BUG-25 — сбой обогащения доходит до status='failed'
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_enrichment_failure_commits_failed_status_after_rollback(db, monkeypatch):
    from sqlalchemy import select

    from app.enrichment import orchestrator as orch
    from app.enrichment.models import EnrichmentRun
    from app.notifications.models import Notification

    ws = await _workspace(db, "B25")
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner")
    lead = await _lead(db, ws.id, "Компания B25", owner_id=owner.id)
    run = EnrichmentRun(lead_id=lead.id, user_id=owner.id, status="running")
    db.add(run)
    await db.commit()
    run_id, lead_id, owner_id = run.id, lead.id, owner.id

    def _boom(_lead):
        raise RuntimeError("источники недоступны")

    monkeypatch.setattr(orch, "_build_queries", _boom)

    # Настоящая сессия: rollback в обработчике действительно «протухает»
    # объекты, и чтение `lead.assigned_to` после него падало MissingGreenlet.
    await orch.run_enrichment(db=db, run_id=run_id)

    other = await _fresh_session()
    try:
        stored = await other.get(EnrichmentRun, run_id)
        assert stored.status == "failed", "запуск завис в running"
        assert "RuntimeError" in (stored.error or "")
        assert stored.finished_at is not None

        notes = (
            await other.execute(
                select(Notification).where(
                    Notification.user_id == owner_id,
                    Notification.kind == "enrichment_failed",
                )
            )
        ).scalars().all()
        assert len(notes) == 1
        assert notes[0].lead_id == lead_id
        assert "Компания B25" in notes[0].title
    finally:
        await other.close()


# ===========================================================================
# BUG-27 — задачи не застревают в running после ошибки SQL
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_bulk_import_sql_error_mid_row_does_not_strand_job(db, monkeypatch):
    from sqlalchemy import select

    from app.import_export.models import ImportError, ImportJob
    from app.leads.models import Lead

    ws = await _workspace(db, "B27-import")
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner")
    job = ImportJob(
        workspace_id=ws.id, user_id=owner.id, status="running", format="csv",
        source_filename="b27.csv", total_rows=3, processed=0, succeeded=0, failed=0,
        diff_json={
            "mapped_rows": [
                {"company_name": "Первая"},
                # город длиннее колонки — база отвергает строку на flush
                {"company_name": "Вторая", "city": "Г" * 300},
                {"company_name": "Третья"},
            ]
        },
    )
    db.add(job)
    await db.commit()
    job_id, ws_id = job.id, ws.id

    jobs_mod = _worker_on(db, monkeypatch)
    result = await jobs_mod._run_bulk_import(job_id)
    assert "error" not in result, result

    other = await _fresh_session()
    try:
        stored = await other.get(ImportJob, job_id)
        assert stored.status == "failed", "есть упавшая строка — статус failed, а не running"
        assert (stored.processed, stored.succeeded, stored.failed) == (3, 2, 1)
        assert stored.finished_at is not None

        names = (
            await other.execute(
                select(Lead.company_name)
                .where(Lead.workspace_id == ws_id)
                .order_by(Lead.company_name)
            )
        ).scalars().all()
        assert names == ["Первая", "Третья"], "строки после упавшей применились"

        errors = (
            await other.execute(select(ImportError).where(ImportError.job_id == job_id))
        ).scalars().all()
        assert [e.row_number for e in errors] == [1]
    finally:
        await other.close()


@skip_no_pg
@pytest.mark.asyncio
async def test_bulk_update_sql_error_mid_row_does_not_strand_job(db, monkeypatch):
    from app.import_export import diff_engine
    from app.import_export.models import ImportJob

    ws = await _workspace(db, "B27-update")
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner", "admin")
    lead_a = await _lead(db, ws.id, "Лид А", owner_id=owner.id)
    lead_b = await _lead(db, ws.id, "Лид Б", owner_id=owner.id)
    items = [
        {
            "action": "update", "company_name": "Лид А", "lead_id": str(lead_a.id),
            "match_confidence": "exact_id", "error": None, "inn": None,
            # имя длиннее колонки контакта не пройдёт: обрезается до 120,
            # поэтому ломаем строку через роль — её база не примет
            "changes": [{
                "field": "contacts.add", "op": "add", "current_value": None,
                "value": [{"name": "Сломанный", "email": "x@example.com", "role_type": "р" * 300}],
            }],
        },
        {
            "action": "update", "company_name": "Лид Б", "lead_id": str(lead_b.id),
            "match_confidence": "exact_id", "error": None, "inn": None,
            "changes": [{
                "field": "contacts.add", "op": "add", "current_value": None,
                "value": [{"name": "Хороший", "email": "ok@example.com"}],
            }],
        },
    ]
    # форма хранения — та же, что пишет предпросмотр
    stored_items = diff_engine.diff_to_jsonable(diff_engine.diff_from_jsonable(items))
    job = ImportJob(
        workspace_id=ws.id, user_id=owner.id, status="running", format="bulk_update_yaml",
        source_filename="b27.yaml", total_rows=2, processed=0, succeeded=0, failed=0,
        diff_json={"items": stored_items},
    )
    db.add(job)
    await db.commit()
    job_id, lead_b_id = job.id, lead_b.id

    jobs_mod = _worker_on(db, monkeypatch)
    result = await jobs_mod._run_bulk_update(job_id)
    assert "error" not in result, result

    from sqlalchemy import select

    from app.contacts.models import Contact

    other = await _fresh_session()
    try:
        stored = await other.get(ImportJob, job_id)
        assert stored.status == "failed"
        assert (stored.processed, stored.succeeded, stored.failed) == (2, 1, 1)
        good = (
            await other.execute(select(Contact.name).where(Contact.lead_id == lead_b_id))
        ).scalars().all()
        assert good == ["Хороший"], "строка после упавшей применилась"
    finally:
        await other.close()


@skip_no_pg
@pytest.mark.asyncio
async def test_export_sql_error_marks_job_failed(db, monkeypatch):
    from sqlalchemy import text

    from app.import_export.models import ExportJob
    from app.leads import selection as selection_mod

    ws = await _workspace(db, "B27-export")
    owner = await _user(db, ws.id, "Owner", "admin")
    job = ExportJob(
        workspace_id=ws.id, user_id=owner.id, status="pending", format="json",
        filters_json={},
    )
    db.add(job)
    await db.commit()
    job_id = job.id

    async def _broken_conditions(session, selection, workspace_id):
        # Ошибка внутри транзакции: Postgres помечает её прерванной, и
        # дальнейший commit без rollback раньше падал.
        await session.execute(text("SELECT 1/0"))

    monkeypatch.setattr(selection_mod, "selection_conditions", _broken_conditions)

    jobs_mod = _worker_on(db, monkeypatch)
    result = await jobs_mod._run_export(job_id)
    assert "error" in result

    other = await _fresh_session()
    try:
        stored = await other.get(ExportJob, job_id)
        assert stored.status == "failed", "экспорт завис в running"
        assert stored.error
        assert stored.finished_at is not None
    finally:
        await other.close()


@skip_no_pg
@pytest.mark.asyncio
async def test_scheduled_job_sql_error_records_failed_audit_row(db, monkeypatch):
    from sqlalchemy import select, text

    from app.daily_plan.models import ScheduledJob

    job_name = f"b27_{uuid.uuid4().hex[:8]}"

    async def _core(session):
        await session.execute(text("SELECT 1/0"))
        return 0

    jobs_mod = _worker_on(db, monkeypatch)
    result = await jobs_mod._run(job_name, _core)
    assert result["error"]

    other = await _fresh_session()
    try:
        audit = (
            await other.execute(select(ScheduledJob).where(ScheduledJob.job_name == job_name))
        ).scalar_one()
        assert audit.status == "failed", "запись о запуске зависла в running"
        assert audit.error
        assert audit.finished_at is not None
    finally:
        await other.close()


# ===========================================================================
# BUG-28 — apply_diff_item: контакты грузятся явно, корзина пропускается
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_diff_engine_contacts_add_and_update_with_real_async_session(db):
    from datetime import datetime, timezone

    from sqlalchemy import select

    from app.contacts.models import Contact
    from app.import_export.diff_engine import Change, DiffItem, apply_diff_item
    from app.leads.models import Lead

    ws = await _workspace(db, "B28")
    await _default_pipeline(db, ws)
    lead = await _lead(db, ws.id, "Компания B28")
    db.add(Contact(
        lead_id=lead.id, workspace_id=ws.id, name="Иван", email="ivan@example.com",
        title="Менеджер",
    ))
    trashed = await _lead(db, ws.id, "В корзине")
    trashed.deleted_at = datetime.now(tz=timezone.utc)
    merged = await _lead(db, ws.id, "Поглощена слиянием")
    merged.archived_at = datetime.now(tz=timezone.utc)
    await db.commit()
    lead_id, ws_id = lead.id, ws.id
    trashed_id, merged_id = trashed.id, merged.id

    # Как в worker'е: карточка уже лежит в сессии, но без контактов.
    db.expunge_all()
    await db.execute(select(Lead).where(Lead.id == lead_id))

    changes = [
        Change(field="contacts.add", op="add", value=[
            {"name": "Иван (дубль)", "email": "IVAN@example.com"},  # уже есть
            {"name": "Мария", "email": "maria@example.com", "title": "CFO"},
        ]),
        Change(field="contacts.update_by_email", op="set", value={
            "ivan@example.com": {"title": "Директор"},
        }),
    ]
    ok = await apply_diff_item(
        db,
        item=DiffItem(action="update", company_name="Компания B28",
                      lead_id=str(lead_id), changes=changes),
        workspace_id=ws_id,
        user_id=None,
    )
    assert ok is True
    await db.commit()

    rows = (
        await db.execute(
            select(Contact.name, Contact.title)
            .where(Contact.lead_id == lead_id)
            .order_by(Contact.name)
        )
    ).all()
    assert [tuple(r) for r in rows] == [("Иван", "Директор"), ("Мария", "CFO")]

    for gone_id in (trashed_id, merged_id):
        skipped = await apply_diff_item(
            db,
            item=DiffItem(action="update", company_name="x", lead_id=str(gone_id),
                          changes=[Change(field="tags", op="add", value=["t"])]),
            workspace_id=ws_id,
            user_id=None,
        )
        assert skipped is False, "удалённую / поглощённую карточку обновлять нельзя"


@skip_no_pg
@pytest.mark.asyncio
async def test_diff_engine_matching_ignores_trashed_and_merged_leads(db):
    from datetime import datetime, timezone

    from app.import_export.diff_engine import _batch_load_candidates

    ws = await _workspace(db, "B28-match")
    await _default_pipeline(db, ws)
    live = await _lead(db, ws.id, "Живая", inn="7700000001")
    trashed = await _lead(db, ws.id, "Корзина", inn="7700000001")
    trashed.deleted_at = datetime.now(tz=timezone.utc)
    merged = await _lead(db, ws.id, "Слита", inn="7700000001")
    merged.archived_at = datetime.now(tz=timezone.utc)
    await db.flush()

    by_inn, _by_name, by_id = await _batch_load_candidates(
        db, workspace_id=ws.id, inns={"7700000001"}, names=set(),
        ids={live.id, trashed.id, merged.id},
    )
    assert [l.id for l in by_inn["7700000001"]] == [live.id]
    assert set(by_id) == {live.id}


# ===========================================================================
# BUG-30 — base_update
# ===========================================================================

def _card(name: str, contacts: list[dict]):
    from app.base_update.schemas import ExtractedCard

    return ExtractedCard.model_validate({
        "company": {"name": name, "city": "Москва"},
        "contacts": contacts,
        "ai_brief": "",
        "extraction_confidence": 0.95,
    })


async def _ingest_job(db, ws, user, status):
    from app.base_update.models import IngestJob

    job = IngestJob(
        workspace_id=ws.id, user_id=user.id, status=status,
        file_count=1, source_filenames=["карточка.md"], stats_json={},
    )
    db.add(job)
    await db.flush()
    return job


async def _ingest_record(db, job, name, **fields):
    from app.base_update.models import IngestRecord

    record = IngestRecord(
        ingest_job_id=job.id, company_name=name, normalized_name=name.lower(),
        extracted_json={"company": {"name": name}}, **fields,
    )
    db.add(record)
    await db.flush()
    return record


@skip_no_pg
@pytest.mark.asyncio
async def test_base_update_creates_contact_with_telegram_and_linkedin_urls(db):
    from sqlalchemy import select

    from app.base_update import constants as c
    from app.base_update import services as svc
    from app.contacts.models import Contact

    ws = await _workspace(db, "B30-create")
    await _default_pipeline(db, ws)
    admin = await _user(db, ws.id, "Admin", "admin")
    job = await _ingest_job(db, ws, admin, c.JOB_MATCHING)
    record = await _ingest_record(db, job, "Новая Компания B30")

    card = _card("Новая Компания B30", [{
        "name": "Пётр ЛПР", "telegram": "@petr", "linkedin": "https://linkedin.com/in/petr",
    }])
    # было: TypeError — у модели Contact нет полей `telegram` / `linkedin`
    action = await svc.apply_record(
        db, workspace_id=ws.id, record=record, card=card,
        source_files=["карточка.md"], dedup_conflict_field=None,
    )
    assert action == c.ACTION_CREATED

    contact = (
        await db.execute(select(Contact).where(Contact.lead_id == record.match_lead_id))
    ).scalars().one()
    assert contact.telegram_url == "@petr"
    assert contact.linkedin_url == "https://linkedin.com/in/petr"

    # Повторная карточка той же компании с новым контактом — ветка «обновить».
    record2 = await _ingest_record(db, job, "Новая Компания B30")
    card2 = _card("Новая Компания B30", [{"name": "Анна Новая", "telegram": "@anna"}])
    await svc.apply_record(
        db, workspace_id=ws.id, record=record2, card=card2,
        source_files=["карточка2.md"], dedup_conflict_field=None,
    )
    anna = (
        await db.execute(select(Contact).where(Contact.name == "Анна Новая"))
    ).scalars().one()
    assert anna.telegram_url == "@anna"


@skip_no_pg
@pytest.mark.asyncio
async def test_base_update_contact_mismatch_manual_updates_the_right_contact(db):
    from sqlalchemy import select

    from app.base_update import constants as c
    from app.base_update import services as svc
    from app.base_update.models import IngestConflict
    from app.base_update.orchestrator import run_apply_resolutions
    from app.contacts.models import Contact

    ws = await _workspace(db, "B30-manual")
    await _default_pipeline(db, ws)
    admin = await _user(db, ws.id, "Admin", "admin")
    job = await _ingest_job(db, ws, admin, c.JOB_MATCHING)

    # 1) карточка заводит компанию, лид и контакт
    first = await _ingest_record(db, job, "Компания B30m")
    await svc.apply_record(
        db, workspace_id=ws.id, record=first,
        card=_card("Компания B30m", [{"name": "Иван Петров", "phone": "+7 900 000-00-01"}]),
        source_files=["a.md"], dedup_conflict_field=None,
    )
    base_contact = (
        await db.execute(select(Contact).where(Contact.lead_id == first.match_lead_id))
    ).scalars().one()

    # 2) вторая карточка — тот же человек, другой телефон → конфликт
    second = await _ingest_record(db, job, "Компания B30m")
    await svc.apply_record(
        db, workspace_id=ws.id, record=second,
        card=_card("Компания B30m", [{"name": "Иван Петров", "phone": "+7 900 000-00-02"}]),
        source_files=["b.md"], dedup_conflict_field=None,
    )
    conflict = (
        await db.execute(
            select(IngestConflict).where(
                IngestConflict.ingest_record_id == second.id,
                IngestConflict.type == c.C_CONTACT_MISMATCH,
            )
        )
    ).scalars().one()
    # конфликт помнит, о каком контакте речь; имя по-прежнему первым ключом
    # читает карточка конфликта в интерфейсе
    assert conflict.candidates_json[0]["base_contact_id"] == str(base_contact.id)
    assert conflict.candidates_json[0]["name"] == "Иван Петров"

    # 3) админ вводит значение вручную
    conflict.status = c.CONFLICT_RESOLVED
    conflict.resolution = c.R_MANUAL
    conflict.resolved_value = "+7 900 000-00-03"
    job.status = c.JOB_READY
    await db.commit()
    contact_id, record_id = base_contact.id, second.id

    # было: введённый телефон подставлялся и как id контакта → «invalid UUID»
    await run_apply_resolutions(db=db, job_id=job.id)

    other = await _fresh_session()
    try:
        from app.base_update.models import IngestRecord

        stored = await other.get(Contact, contact_id)
        assert stored.phone == "+7 900 000-00-03"
        assert (await other.get(IngestRecord, record_id)).error is None
    finally:
        await other.close()


def test_decide_apply_contact_manual_without_target_is_deferred():
    """Старые конфликты без `base_contact_id` и пустой ввод — не применяем."""
    from app.base_update import constants as c
    from app.base_update import services as svc

    def _cf(candidates, resolved):
        return SimpleNamespace(
            type=c.C_CONTACT_MISMATCH, target_kind=c.TK_CONTACT, field_name="phone",
            incoming_value="+7 2", resolved_value=resolved, resolution=c.R_MANUAL,
            candidates_json=candidates,
        )

    assert svc._decide_apply(_cf([{"name": "Иван"}], "+7 3"))[0] == "deferred"
    assert svc._decide_apply(_cf([{"name": "Иван", "base_contact_id": "c-1"}], " "))[0] == "deferred"
    op, args = svc._decide_apply(_cf([{"name": "Иван", "base_contact_id": "c-1"}], "+7 3"))
    assert (op, args) == (
        "update_contact_field", {"contact_id": "c-1", "field": "phone", "value": "+7 3"}
    )


@skip_no_pg
@pytest.mark.asyncio
async def test_base_update_db_error_in_one_card_does_not_break_the_next(db, monkeypatch):
    from sqlalchemy import select, text

    from app.base_update import constants as c
    from app.base_update import extractor as extractor_module
    from app.base_update import orchestrator
    from app.base_update import services as svc
    from app.base_update.models import IngestJob, IngestRecord

    ws = await _workspace(db, "B30-savepoint")
    await _default_pipeline(db, ws)
    admin = await _user(db, ws.id, "Admin", "admin")

    payloads = {
        "Сломанная": {"company": {"name": "Сломанная Компания"}, "extraction_confidence": 0.9},
        "Хорошая": {"company": {"name": "Хорошая Компания"}, "extraction_confidence": 0.9},
    }

    async def _fake_complete(**kwargs):
        for marker, payload in payloads.items():
            if marker in kwargs.get("user", ""):
                return SimpleNamespace(text=json.dumps(payload), cost_usd=0.0)
        return SimpleNamespace(text="{}", cost_usd=0.0)

    async def _budget_ok(_workspace_id):
        return True

    real_apply_record = svc.apply_record

    async def _apply_record(db_, **kw):
        if kw["card"].company.name == "Сломанная Компания":
            # ошибка базы посреди карточки: без точки сохранения транзакция
            # остаётся прерванной и все следующие карточки падают
            await db_.execute(text("SELECT 1/0"))
        return await real_apply_record(db_, **kw)

    monkeypatch.setattr(extractor_module, "complete_with_fallback", _fake_complete)
    monkeypatch.setattr(orchestrator, "has_budget_remaining", _budget_ok)
    monkeypatch.setattr(svc, "apply_record", _apply_record)

    staged = [
        {"filename": "bad.md", "text": "# Сломанная\nкарточка"},
        {"filename": "good.md", "text": "# Хорошая\nкарточка"},
    ]
    job = IngestJob(
        workspace_id=ws.id, user_id=admin.id, status=c.JOB_PENDING,
        file_count=2, source_filenames=["bad.md", "good.md"],
        stats_json={"_staged_files": staged},
    )
    db.add(job)
    await db.commit()
    job_id = job.id

    await orchestrator.run_extract_and_match(db=db, job_id=job_id)

    other = await _fresh_session()
    try:
        stored = await other.get(IngestJob, job_id)
        assert stored.status == c.JOB_READY, f"задание упало целиком: {stored.error}"
        records = {
            r.company_name: r
            for r in (
                await other.execute(
                    select(IngestRecord).where(IngestRecord.ingest_job_id == job_id)
                )
            ).scalars()
        }
        assert records["Сломанная Компания"].error
        assert records["Сломанная Компания"].action == c.ACTION_CONFLICT
        assert records["Хорошая Компания"].error is None
        assert records["Хорошая Компания"].action == c.ACTION_CREATED
    finally:
        await other.close()
