"""Import-export service layer — Sprint 2.1 G1 skeleton.

Group 2 fills in upload / mapping / preview / apply. Here we ship just
enough to manage ImportJob lifecycle: create, list, get, cancel.
Confirm/apply uses the same pattern as Sprint 1.4 daily-plan regenerate
— REST creates the job, Celery worker fills it.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.import_export.mapper import apply_mapping
from app.import_export.models import (
    ExportJob,
    ExportJobFormat,
    ExportJobStatus,
    ImportJob,
    ImportJobStatus,
)
from app.import_export.validators import validate_row

log = structlog.get_logger()


class ImportJobNotFound(Exception):
    pass


class ImportJobBadState(Exception):
    """Raised when a transition isn't legal from the current status."""


class ImportQueueUnavailable(Exception):
    """Задание не удалось поставить в очередь — импорт не начался."""


class ExportQueueUnavailable(Exception):
    """Задание не удалось поставить в очередь — выгрузка не началась."""


class ExportJobNotFound(Exception):
    pass


class ExportJobBadFormat(Exception):
    pass


class ExportJobNotReady(Exception):
    """Download requested before the worker finished."""


class ExportPayloadGone(Exception):
    """Job is `done` but Redis lost the payload (TTL expired)."""


PREVIEW_ROWS = 100  # how many rows we surface in the preview UI


async def _enqueue(task_name: str, job_id: UUID) -> None:
    """Поставить задание в очередь или упасть.

    `send_task` синхронный и при недоступном Redis повторяет подключение
    несколько секунд. Поэтому он уходит в отдельный поток: иначе на это
    время API перестаёт отвечать всем. `ignore_result` убирает ещё ~13
    секунд повторов к хранилищу результатов — состояние живёт в базе.
    """
    from app.scheduled.celery_app import celery_app

    await asyncio.to_thread(
        celery_app.send_task,
        task_name,
        args=[str(job_id)],
        retry=False,
        ignore_result=True,
    )


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------

async def list_jobs(
    session: AsyncSession,
    *,
    actor,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[ImportJob], int]:
    """Список задач импорта. Менеджеру — только свои.

    Раньше выборка сужалась одним рабочим пространством, и менеджер видел
    задачи коллег: имена файлов, счётчики, разбор (аудит SEC-02-B).
    `total` считается по той же выборке, иначе число выдавало бы чужие
    задачи, которых в списке нет.
    """
    from app.import_export.access import own_jobs_only

    page = max(page, 1)
    page_size = max(min(page_size, 100), 1)
    offset = (page - 1) * page_size

    base = select(ImportJob).where(ImportJob.workspace_id == actor.workspace_id)
    if own_jobs_only(actor):
        base = base.where(ImportJob.user_id == actor.id)
    if status:
        base = base.where(ImportJob.status == status)

    # `total` считается по той же выборке, что и страница: иначе число
    # выдавало бы существование чужих задач, которых в списке нет.
    total_q = (
        select(func.count())
        .select_from(ImportJob)
        .where(ImportJob.workspace_id == actor.workspace_id)
    )
    if own_jobs_only(actor):
        total_q = total_q.where(ImportJob.user_id == actor.id)
    if status:
        total_q = total_q.where(ImportJob.status == status)
    total = int((await session.execute(total_q)).scalar_one() or 0)

    res = await session.execute(
        base.order_by(ImportJob.created_at.desc()).offset(offset).limit(page_size)
    )
    return list(res.scalars()), total


async def get_job(session: AsyncSession, *, job_id: UUID, actor) -> ImportJob:
    """Своя задача — автору, любая в пространстве — руководителю и админу.

    Проверка идёт ДО того, как вызывающий что-либо сделает с задачей:
    прочитает разбор, сменит статус или поставит в очередь. Чужая задача и
    задача другого пространства отвечают одинаково — 404.
    """
    from app.import_export.access import may_read_job

    res = await session.execute(
        select(ImportJob)
        .where(ImportJob.id == job_id)
        .where(ImportJob.workspace_id == actor.workspace_id)
    )
    job = res.scalar_one_or_none()
    if job is None or not may_read_job(actor, job.user_id):
        raise ImportJobNotFound(str(job_id))
    return job


# ---------------------------------------------------------------------------
# Mutations (Group 2 fills in the actual upload/parse/apply logic)
# ---------------------------------------------------------------------------

async def create_job(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    format: str,
    source_filename: str,
    upload_size_bytes: int,
    diff: dict[str, Any] | None = None,
) -> ImportJob:
    """Stage a new ImportJob with status='uploaded'. Group 2 calls this
    from the upload endpoint after parsing the file into the diff payload."""
    job = ImportJob(
        workspace_id=workspace_id,
        user_id=user_id,
        status=ImportJobStatus.uploaded.value,
        format=format,
        source_filename=source_filename[:300],
        upload_size_bytes=upload_size_bytes,
        diff_json=diff,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job


async def confirm_mapping(
    session: AsyncSession,
    *,
    job_id: UUID,
    actor,
    mapping: dict[str, str | None],
) -> ImportJob:
    """Persist the manager-confirmed column mapping, re-validate every row
    against the mapped shape, and roll the job to status='previewed'."""
    job = await get_job(session, job_id=job_id, actor=actor)
    if job.status != ImportJobStatus.uploaded.value:
        raise ImportJobBadState(
            f"confirm-mapping illegal in status={job.status}"
        )

    diff = dict(job.diff_json or {})
    all_rows = list(diff.get("all_rows") or [])

    mapped_rows = apply_mapping(all_rows, mapping)
    will_create = 0
    will_skip = 0
    errors_by_row: dict[str, list[str]] = {}
    for i, mr in enumerate(mapped_rows):
        errs = validate_row(mr)
        if errs:
            will_skip += 1
            errors_by_row[str(i)] = errs
        elif (mr.get("company_name") or "").strip():
            will_create += 1
        else:
            will_skip += 1

    diff["confirmed_mapping"] = mapping
    diff["mapped_rows"] = mapped_rows
    diff["dry_run_stats"] = {
        "will_create": will_create,
        "will_skip": will_skip,
        "errors": errors_by_row,
    }
    job.diff_json = diff
    job.status = ImportJobStatus.previewed.value
    await session.commit()
    await session.refresh(job)
    return job


async def request_apply(
    session: AsyncSession,
    *,
    job_id: UUID,
    actor,
) -> ImportJob:
    """Flip the job into status='running' and dispatch the Celery task.
    The task itself owns the per-row create/error accounting.

    Прерванное задание запускается этим же вызовом: worker продолжит с
    `processed`, уже обработанные строки не повторятся."""
    await get_job(session, job_id=job_id, actor=actor)
    # Под блокировкой: два нажатия подряд не должны запустить импорт дважды.
    job = (
        await session.execute(
            select(ImportJob)
            .where(ImportJob.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if job is None:
        raise ImportJobNotFound(str(job_id))
    if job.status != ImportJobStatus.previewed.value and not job.resumable:
        raise ImportJobBadState(
            f"apply illegal in status={job.status}"
        )
    previous = {
        "status": job.status,
        "error_summary": job.error_summary,
        "finished_at": job.finished_at,
    }
    job.status = ImportJobStatus.running.value
    job.error_summary = None
    job.finished_at = None
    job.progress_at = datetime.now(tz=timezone.utc)
    await session.commit()
    await session.refresh(job)

    diff = job.diff_json or {}
    is_bulk_update = (
        isinstance(diff, dict) and diff.get("type") == "bulk_update"
    )
    task_name = (
        "app.scheduled.jobs.run_bulk_update"
        if is_bulk_update
        else "app.scheduled.jobs.bulk_import_run"
    )
    try:
        await _enqueue(task_name, job.id)
    except Exception as exc:
        log.warning(
            "import.apply_dispatch_failed",
            job_id=str(job.id),
            error=str(exc)[:200],
        )
        # Возвращаем прежнее состояние и говорим об этом: раньше ошибка
        # глоталась, и окно импорта вечно показывало «выполняется».
        await session.execute(
            update(ImportJob)
            .where(
                ImportJob.id == job.id,
                ImportJob.status == ImportJobStatus.running.value,
                ImportJob.processed == job.processed,
            )
            .values(**previous)
        )
        await session.commit()
        raise ImportQueueUnavailable(str(job_id)) from exc
    return job


# Строка импорта обрабатывается за доли секунды, поэтому пять минут без
# движения означают, что worker умер или до задания не дошла очередь.
STUCK_IMPORT_TIMEOUT = timedelta(minutes=5)


async def expire_stuck_imports(session: AsyncSession) -> int:
    """Закрыть задания, которые числятся `running`, но не двигаются.

    Задание становится `failed`, и человек видит кнопку «Продолжить».
    Если worker на самом деле жив, он заметит смену статуса перед
    следующей строкой и остановится (`jobs._claim_import_row`). Строку,
    которую worker обрабатывает прямо сейчас, пропускаем: она под замком.
    """
    now = datetime.now(tz=timezone.utc)
    jobs = (
        await session.execute(
            select(ImportJob)
            .where(
                ImportJob.status == ImportJobStatus.running.value,
                func.coalesce(ImportJob.progress_at, ImportJob.created_at)
                < now - STUCK_IMPORT_TIMEOUT,
            )
            .with_for_update(skip_locked=True)
        )
    ).scalars().all()
    for job in jobs:
        # Все строки обработаны, worker не успел только поставить итог.
        done = job.processed >= job.total_rows and job.failed == 0
        job.status = (
            ImportJobStatus.succeeded.value if done else ImportJobStatus.failed.value
        )
        if job.processed < job.total_rows:
            job.error_summary = (
                f"Импорт прервался: обработано {job.processed} из {job.total_rows} строк"
            )
        job.finished_at = now
        log.warning("import.stuck_expired", job_id=str(job.id), processed=job.processed)
    return len(jobs)


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

VALID_EXPORT_FORMATS = {fmt.value for fmt in ExportJobFormat}


async def create_export_job(
    session: AsyncSession,
    *,
    actor,
    format_value: str,
    filters: dict[str, Any] | None,
    include_ai_brief: bool,
) -> ExportJob:
    """Stage a fresh ExportJob with status='pending'. The Celery task
    `run_export_task` is dispatched separately by the router so the
    DB write commits before the worker can race the row read.

    В `filters_json` уходит выборка, приведённая к правам вызывающего
    (`app/import_export/access.py`), а не то, что прислал клиент. До этого
    сюда попадал сырой словарь, и менеджер мог выгрузить базу лидов или
    карточки коллеги: worker сверял только рабочее пространство.
    """
    from app.import_export.access import effective_export_selection

    if format_value not in VALID_EXPORT_FORMATS:
        raise ExportJobBadFormat(f"unknown export format: {format_value}")

    selection = await effective_export_selection(session, filters, actor=actor)
    payload_filters = selection.to_json()
    # Carry include_ai_brief inside filters_json — keeps the schema
    # narrower; the worker pulls it back out at run time.
    payload_filters["include_ai_brief"] = bool(include_ai_brief)

    job = ExportJob(
        workspace_id=actor.workspace_id,
        user_id=actor.id,
        status=ExportJobStatus.pending.value,
        format=format_value,
        filters_json=payload_filters,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job


EXPORT_FAILED_TEXT = "Не удалось подготовить файл. Попробуйте ещё раз через минуту."


async def dispatch_export(session: AsyncSession, job: ExportJob) -> None:
    """Отправить выгрузку в очередь. Не вышло — задание `failed`: раньше
    ошибка глоталась, и окно вечно показывало «Готовим файл…»."""
    try:
        await _enqueue("app.scheduled.jobs.run_export", job.id)
    except Exception as exc:
        log.warning(
            "export.dispatch_failed", job_id=str(job.id), error=str(exc)[:200]
        )
        job.status = ExportJobStatus.failed.value
        job.error = EXPORT_FAILED_TEXT
        job.finished_at = datetime.now(tz=timezone.utc)
        await session.commit()
        raise ExportQueueUnavailable(str(job.id)) from exc


# Задача Celery живёт не дольше 10 минут (`task_time_limit`), остальное —
# запас на ожидание в очереди.
STUCK_EXPORT_TIMEOUT = timedelta(minutes=15)


async def expire_stuck_exports(session: AsyncSession) -> int:
    """Закрыть выгрузки, чей worker умер или до которых не дошла очередь."""
    now = datetime.now(tz=timezone.utc)
    result = await session.execute(
        update(ExportJob)
        .where(
            ExportJob.status.in_(
                [ExportJobStatus.pending.value, ExportJobStatus.running.value]
            ),
            ExportJob.created_at < now - STUCK_EXPORT_TIMEOUT,
        )
        .values(
            status=ExportJobStatus.failed.value,
            error=EXPORT_FAILED_TEXT,
            finished_at=now,
        )
    )
    if result.rowcount:
        log.warning("export.stuck_expired", count=result.rowcount)
    return result.rowcount


async def get_export_job(
    session: AsyncSession, *, job_id: UUID, actor
) -> ExportJob:
    """Своя задача — автору, любая в пространстве — руководителю и админу.

    Чужая задача и задача другого пространства отвечают одинаково: 404.
    Отдельный код для «есть, но не ваша» подтверждал бы, что выгрузка
    существует.
    """
    from app.import_export.access import may_read_job

    res = await session.execute(
        select(ExportJob)
        .where(ExportJob.id == job_id)
        .where(ExportJob.workspace_id == actor.workspace_id)
    )
    job = res.scalar_one_or_none()
    if job is None or not may_read_job(actor, job.user_id):
        raise ExportJobNotFound(str(job_id))
    return job


async def fetch_export_payload(
    session: AsyncSession,
    *,
    job_id: UUID,
    actor,
) -> tuple[ExportJob, bytes]:
    """Resolve a download request. Raises:
      ExportJobNotFound — bad UUID or cross-workspace
      ExportJobNotReady — status != 'done'
      ExportPayloadGone — Redis miss (TTL expired)
    """
    from app.import_export.redis_bytes import fetch_export_bytes

    job = await get_export_job(session, job_id=job_id, actor=actor)
    if job.status != ExportJobStatus.done.value:
        raise ExportJobNotReady(job.status)
    if not job.redis_key:
        raise ExportPayloadGone("missing redis_key")
    data = await fetch_export_bytes(job.redis_key)
    if data is None:
        raise ExportPayloadGone("redis miss")
    return job, data


def export_job_out(job: ExportJob) -> dict[str, Any]:
    """ExportJobOut payload with the synthetic download_url."""
    return {
        "id": job.id,
        "workspace_id": job.workspace_id,
        "user_id": job.user_id,
        "status": job.status,
        "format": job.format,
        "row_count": job.row_count,
        "error": job.error,
        "created_at": job.created_at,
        "finished_at": job.finished_at,
        "download_url": (
            f"/api/export/{job.id}/download"
            if job.status == ExportJobStatus.done.value
            else None
        ),
    }


# ---------------------------------------------------------------------------
# Cancel (import-only — export tasks are short-running)
# ---------------------------------------------------------------------------

async def cancel_job(
    session: AsyncSession,
    *,
    job_id: UUID,
    actor,
) -> ImportJob:
    """Allowed only while the job hasn't started running."""
    job = await get_job(session, job_id=job_id, actor=actor)
    if job.status in (
        ImportJobStatus.running.value,
        ImportJobStatus.succeeded.value,
        ImportJobStatus.failed.value,
        ImportJobStatus.cancelled.value,
    ):
        raise ImportJobBadState(
            f"cannot cancel job in status={job.status}"
        )
    job.status = ImportJobStatus.cancelled.value
    await session.commit()
    await session.refresh(job)
    return job
