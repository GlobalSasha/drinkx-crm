"""Activity REST endpoints — nested under /leads/{lead_id}/activities."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AfterValidator
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity import repositories, services
from app.activity.schemas import (
    ActivityCreate,
    ActivityListOut,
    ActivityOut,
    AskBlakeIn,
    AskBlakeOut,
    CommentUpdateIn,
    FeedItemOut,
    FeedListOut,
    MyTaskOut,
    TaskCountsOut,
    TaskCreateIn,
    TaskListOut,
    TaskPatchIn,
    TaskUpdateIn,
)
from app.auth.dependencies import current_user
from app.auth.models import User
from app.db import get_db
from app.leads.access import lead_access_guard
from app.leads.services import LeadNotFound

# Тот же страж, что на роутере `/leads` и на задачах лида. Лента и всё, что
# под ней — чтение, создание, правка, удаление, восстановление, — это работа
# по конкретному лиду, и право на неё ровно одно: руководитель и админ видят
# любой лид своего пространства, менеджер — только закреплённый за ним. Роутер
# подключается отдельно от `/leads`, поэтому страж надо назвать явно; иначе
# менеджер, знающий UUID, читает и правит ленту чужого лида.
router = APIRouter(
    prefix="/leads/{lead_id}/activities",
    tags=["activities"],
    dependencies=[Depends(lead_access_guard)],
)

# Cross-lead aggregate for the manager's own tasks (Today widget +
# /tasks page). Not lead-scoped, so it sits on its own router.
me_router = APIRouter(tags=["activities"])


def _task_page(result) -> TaskListOut:
    rows, next_cursor, counts = result
    return TaskListOut(
        items=[MyTaskOut.model_validate(r) for r in rows],
        next_cursor=next_cursor,
        counts=TaskCountsOut(**counts),
    )


def _bad_cursor() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Некорректный курсор постраничной выдачи",
    )


@me_router.get("/me/tasks", response_model=TaskListOut)
async def list_my_tasks(
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(current_user)],
    status_filter: str = Query("all", alias="status", pattern="^(all|open|done|overdue)$"),
    cursor: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
) -> TaskListOut:
    """Задачи, которые числятся за этим человеком. Без AI.

    Открытые идут первыми — до G5 сортировка начиналась со срока, и
    пятьсот закрытых задач с более ранними датами вытесняли из ответа
    единственную незакрытую (G5, дефект B). `counts` считаются по всей
    выборке, а не по странице.
    """
    try:
        result = await services.list_my_tasks(
            db,
            workspace_id=user.workspace_id,
            user_id=user.id,
            status=status_filter,
            cursor=cursor,
            limit=limit,
        )
    except services.TaskCursorInvalid:
        raise _bad_cursor()
    return _task_page(result)

# Задачи одного лида — вкладка «Задачи» в карточке. Отдельный роутер, а не
# `?type=task` у ленты: у списка задач своя сортировка (открытые первыми, потом
# по сроку) и свои счётчики, а лента упорядочена по времени события. До G5
# карточка брала задачи из ленты с `limit=200` и не читала курсор, поэтому
# открытая задача, заведённая раньше двухсот других записей, в интерфейс
# просто не попадала (G5, дефект A).
#
# Доступ к самому лиду — тем же стражем, что стоит на роутере `/leads`. Он
# подключён отдельно, поэтому страж на него не распространялся: менеджер мог
# прочитать задачи чужого лида, зная UUID. Правило не переписано здесь заново,
# а взято из `app/leads/access.py` — один источник для обоих роутеров.
lead_tasks_router = APIRouter(
    prefix="/leads/{lead_id}/tasks",
    tags=["tasks"],
    dependencies=[Depends(lead_access_guard)],
)


@lead_tasks_router.get("", response_model=TaskListOut)
async def list_lead_tasks(
    lead_id: UUID,
    status_filter: str = Query("all", alias="status", pattern="^(all|open|done|overdue)$"),
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> TaskListOut:
    """Все задачи лида, открытые первыми.

    Выборка не сужается до задач читателя: кто открыл карточку, тот видит всю
    работу по лиду — ровно как раньше во вкладке. Но саму карточку надо иметь
    право открыть: руководитель и админ — любую в своём пространстве, менеджер
    — только свою. Это проверяет `lead_access_guard` на роутере, и чужой лид
    неотличим от несуществующего (404, не 403), включая счётчики.
    """
    try:
        await services._get_lead_or_raise(db, lead_id, user.workspace_id)
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    try:
        result = await services.list_lead_tasks(
            db,
            workspace_id=user.workspace_id,
            lead_id=lead_id,
            status=status_filter,
            cursor=cursor,
            limit=limit,
        )
    except services.TaskCursorInvalid:
        raise _bad_cursor()
    return _task_page(result)


# Separate router mounted at /leads/{lead_id}/feed — the unified
# activity feed (Sprint «Unified Activity Feed»). Lives in the same
# module because it shares the same service/repository layer.
# Лента — та же работа по лиду, что и карточка, и закрыта тем же стражем.
# Роутер подключается отдельно от `/leads`, поэтому зависимость названа
# явно: без неё менеджер читал ленту чужого лида, зная UUID (SEC-01-D).
feed_router = APIRouter(
    prefix="/leads/{lead_id}/feed",
    tags=["feed"],
    dependencies=[Depends(lead_access_guard)],
)


def _to_feed_item(activity, author_name: str | None) -> FeedItemOut:
    # `from_attributes=True` on FeedItemOut pulls every column off the
    # Activity row; we attach author_name onto the instance so the same
    # pathway picks it up without a manual model_dump round-trip.
    activity.author_name = author_name  # type: ignore[attr-defined]
    return FeedItemOut.model_validate(activity, from_attributes=True)


@feed_router.get("", response_model=FeedListOut)
async def get_lead_feed(
    lead_id: UUID,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> FeedListOut:
    """Unified chronological feed for a lead — comments, tasks,
    calls, emails, AI suggestions, and system events in one stream.
    Cursor-paginated, newest-first."""
    try:
        rows, next_cursor = await services.list_feed(
            db, user.workspace_id, lead_id, cursor=cursor, limit=limit
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    except repositories.CursorInvalid:
        raise _bad_cursor()
    items = [_to_feed_item(act, name) for (act, name) in rows]
    return FeedListOut(
        items=items, next_cursor=next_cursor, has_more=next_cursor is not None
    )


@feed_router.post("/ask-blake", response_model=AskBlakeOut)
async def ask_blake(
    lead_id: UUID,
    payload: AskBlakeIn,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> AskBlakeOut:
    """Send a question to the lead-AI assistant (Блейк). The question
    is written into the feed as a `comment` from the asking manager;
    Блейк answer follows as an `ai_suggestion`. Both rows commit in
    one transaction so the feed never shows one without the other.

    Frontend appends the returned activities optimistically — no
    feed-wide refetch is needed for the round-trip."""
    from app.activity.models import Activity, ActivityType
    from app.lead_agent.runner import chat
    from app.lead_agent.tasks import _resolve_stage_name, select_lead_for_agent
    from sqlalchemy import select as sa_select

    # Verify the lead is in this workspace + load it for chat().
    try:
        await services._get_lead_or_raise(db, lead_id, user.workspace_id)
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")

    lead = (await db.execute(select_lead_for_agent(lead_id))).scalar_one_or_none()
    if lead is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")

    stage_name = await _resolve_stage_name(db, lead)

    try:
        response = await chat(
            lead,
            payload.question,
            stage_name=stage_name,
            db=db,
            workspace_id=lead.workspace_id,
        )
    except Exception:
        # `chat` itself swallows LLMError and returns a polite Russian
        # fallback, so any exception here is unexpected (programmer
        # bug, network on Postgres mid-call, etc). Bubble as 502 so
        # the operator notices.
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI assistant temporarily unavailable",
        )

    question_row = Activity(
        lead_id=lead_id,
        user_id=user.id,
        type=ActivityType.comment.value,
        body=payload.question,
        payload_json={"source": "ask_blake"},
    )
    answer_row = Activity(
        lead_id=lead_id,
        user_id=None,
        type=ActivityType.ai_suggestion.value,
        body=response.reply,
        payload_json={"source": "blake_chat"},
    )
    db.add(question_row)
    db.add(answer_row)
    await db.commit()
    await db.refresh(question_row)
    await db.refresh(answer_row)

    return AskBlakeOut(
        question_activity=_to_feed_item(question_row, user.name),
        answer_activity=_to_feed_item(answer_row, "Блейк"),
    )


@router.get("", response_model=ActivityListOut)
async def list_activities(
    lead_id: UUID,
    type: str | None = None,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityListOut:
    try:
        items, next_cursor = await services.list_activities(
            db, user.workspace_id, lead_id,
            type_filter=type,
            cursor=cursor,
            limit=limit,
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    except repositories.CursorInvalid:
        raise _bad_cursor()
    return ActivityListOut(items=items, next_cursor=next_cursor)  # type: ignore[arg-type]


@router.post("", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
async def create_activity(
    lead_id: UUID,
    payload: ActivityCreate,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityOut:
    try:
        activity = await services.create_activity(
            db, user.workspace_id, lead_id, user, payload.model_dump()
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ставить задачи другим может только руководитель или админ",
        )
    except services.TaskAssigneeInvalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Исполнитель не найден в этом рабочем пространстве",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return activity  # type: ignore[return-value]


@router.get("/archive", response_model=ActivityListOut)
async def list_archived(
    lead_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityListOut:
    """List archived (soft-deleted) activities for a lead. Ordered by archived_at desc."""
    try:
        await services._get_lead_or_raise(db, lead_id, user.workspace_id)
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lead not found")
    rows = await repositories.list_archived_for_lead(db, lead_id=lead_id)
    return ActivityListOut(items=rows, next_cursor=None)  # type: ignore[arg-type]


@router.post("/{activity_id}/complete-task", response_model=ActivityOut)
async def complete_task(
    lead_id: UUID,
    activity_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityOut:
    try:
        activity = await services.complete_task(
            db, user.workspace_id, lead_id, activity_id, user
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner or an admin/head can complete this task",
        )
    except services.ActivityWrongType as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return activity  # type: ignore[return-value]


@router.post("/{activity_id}/reopen-task", response_model=ActivityOut)
async def reopen_task(
    lead_id: UUID,
    activity_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityOut:
    try:
        activity = await services.reopen_task(
            db, user.workspace_id, lead_id, activity_id, actor=user
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner or an admin/head can reopen this task",
        )
    except services.ActivityWrongType as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return activity  # type: ignore[return-value]


@router.patch("/{activity_id}", response_model=ActivityOut)
async def update_activity(
    lead_id: UUID,
    activity_id: UUID,
    payload: TaskUpdateIn,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityOut:
    clear_due = (
        "task_due_at" in payload.model_fields_set
        and payload.task_due_at is None
    )
    try:
        activity = await services.update_task(
            db,
            workspace_id=user.workspace_id,
            lead_id=lead_id,
            activity_id=activity_id,
            actor=user,
            body=payload.body,
            task_due_at=payload.task_due_at,
            clear_due=clear_due,
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lead not found")
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="task not found")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner or an admin/head can edit this task",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return activity  # type: ignore[return-value]


@router.patch("/{activity_id}/comment", response_model=ActivityOut)
async def update_comment(
    lead_id: UUID,
    activity_id: UUID,
    payload: CommentUpdateIn,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityOut:
    """Edit the text of a manager comment in the activity feed. Only the
    comment's author or an admin may edit."""
    try:
        activity = await services.update_comment(
            db,
            workspace_id=user.workspace_id,
            lead_id=lead_id,
            activity_id=activity_id,
            actor=user,
            body=payload.body,
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lead not found")
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="comment not found")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the author or an admin can edit this comment",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return activity  # type: ignore[return-value]


@router.delete("/{activity_id}", response_model=ActivityOut)
async def delete_activity(
    lead_id: UUID,
    activity_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityOut:
    """DELETE here means ARCHIVE — sets archived_at, preserves the row and
    its file attachments. Use POST /restore to undo."""
    try:
        activity = await services.archive_task(
            db,
            workspace_id=user.workspace_id,
            lead_id=lead_id,
            activity_id=activity_id,
            actor=user,
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lead not found")
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="task not found")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner or an admin/head can archive this task",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return activity  # type: ignore[return-value]


@router.post("/{activity_id}/restore", response_model=ActivityOut)
async def restore_activity(
    lead_id: UUID,
    activity_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> ActivityOut:
    try:
        activity = await services.restore_task(
            db,
            workspace_id=user.workspace_id,
            lead_id=lead_id,
            activity_id=activity_id,
            actor=user,
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="lead not found")
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="task not found")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner or an admin/head can restore this task",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return activity  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Задачи вне контекста лида — страница «Задачи» и постановка задач команде.
# Живут в этом же домене: задача — это строка activities(type=task).
# ---------------------------------------------------------------------------

tasks_router = APIRouter(prefix="/tasks", tags=["tasks"])


def _forbidden_assignee() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Ставить задачи другим может только руководитель или админ",
    )


def _unknown_assignee() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Исполнитель не найден в этом рабочем пространстве",
    )


def _as_utc(value: datetime | None) -> datetime | None:
    """Срок без смещения считаем UTC.

    Границы интервала присылает клиент и обычно со смещением своего пояса
    (`docs/TASK_LISTS.md` §6). Но `2026-09-21T00:00:00` без хвоста — валидный
    ISO, и молча сравнивать его с `timestamptz` нельзя: смысл границы тогда
    зависит от пояса сессии в базе. Достраиваем UTC явно.
    """
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@tasks_router.get("", response_model=TaskListOut)
async def list_tasks(
    assignee_user_id: UUID | None = Query(None),
    author_user_id: UUID | None = Query(None),
    from_others: bool = Query(False),
    q: str | None = Query(None, max_length=200),
    due_from: Annotated[datetime | None, Query(), AfterValidator(_as_utc)] = None,
    due_to: Annotated[datetime | None, Query(), AfterValidator(_as_utc)] = None,
    status_filter: str = Query("all", alias="status", pattern="^(all|open|done|overdue)$"),
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> TaskListOut:
    """Список задач. Руководитель и админ видят всю команду и могут
    фильтровать по исполнителю; менеджер — только свои и поставленные им.

    `q` — подстрока в тексте задачи или названии компании лида (не длиннее
    200 символов), `due_from` / `due_to` — полуоткрытый интервал по сроку
    (ISO; календарные границы считает клиент в своём поясе, значение без
    смещения трактуется как UTC). Оба отбираются в базе до счётчиков и до
    среза страницы, поэтому дальнее совпадение находится с первой страницы.

    Постранично, курсором. Потолок страницы — 200: список длиннее читают
    страницами, а не одним ответом на тысячу строк.
    """
    try:
        result = await services.list_tasks(
            db,
            workspace_id=user.workspace_id,
            actor=user,
            assignee_user_id=assignee_user_id,
            author_user_id=author_user_id,
            from_others=from_others,
            q=q,
            due_from=due_from,
            due_to=due_to,
            status=status_filter,
            cursor=cursor,
            limit=limit,
        )
    except services.TaskCursorInvalid:
        raise _bad_cursor()
    return _task_page(result)


@tasks_router.post("", response_model=MyTaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreateIn,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> MyTaskOut:
    """Создать задачу — себе или (руководителю) менеджеру, с лидом или без."""
    try:
        activity = await services.create_task(
            db,
            user.workspace_id,
            user,
            text=payload.text,
            task_due_at=payload.task_due_at,
            assignee_user_id=payload.assignee_user_id,
            lead_id=payload.lead_id,
        )
    except LeadNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Лид не найден")
    except services.ActivityForbidden:
        raise _forbidden_assignee()
    except services.TaskAssigneeInvalid:
        raise _unknown_assignee()
    await db.commit()
    return await _task_out(db, user, activity.id)


@tasks_router.patch("/{task_id}", response_model=MyTaskOut)
async def update_task(
    task_id: UUID,
    payload: TaskPatchIn,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> MyTaskOut:
    clear_due = (
        "task_due_at" in payload.model_fields_set
        and payload.task_due_at is None
    )
    # Отсутствие поля и явный null — разные намерения, и по значению их не
    # различить. Передаём факт наличия отдельно (BUG-02).
    assignee_provided = "assignee_user_id" in payload.model_fields_set
    try:
        await services.update_task_by_id(
            db,
            user.workspace_id,
            task_id,
            user,
            text=payload.text,
            task_due_at=payload.task_due_at,
            assignee_user_id=payload.assignee_user_id,
            clear_due=clear_due,
            assignee_provided=assignee_provided,
        )
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Задача не найдена")
    except services.ActivityForbidden:
        raise _forbidden_assignee()
    except services.TaskAssigneeInvalid:
        raise _unknown_assignee()
    except services.ActivityWrongType:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Это не задача")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    await db.commit()
    return await _task_out(db, user, task_id)


@tasks_router.post("/{task_id}/complete", response_model=MyTaskOut)
async def complete_task_by_id(
    task_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> MyTaskOut:
    return await _set_done(db, user, task_id, done=True)


@tasks_router.post("/{task_id}/reopen", response_model=MyTaskOut)
async def reopen_task_by_id(
    task_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> MyTaskOut:
    return await _set_done(db, user, task_id, done=False)


async def _set_done(db, user: User, task_id: UUID, *, done: bool) -> MyTaskOut:
    try:
        await services.set_task_done_by_id(
            db, user.workspace_id, task_id, user, done=done
        )
    except services.ActivityNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Задача не найдена")
    except services.ActivityForbidden:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Закрыть задачу может её исполнитель, автор или руководитель",
        )
    except services.ActivityWrongType:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Это не задача")
    await db.commit()
    return await _task_out(db, user, task_id)


async def _task_out(db, user: User, task_id: UUID) -> MyTaskOut:
    """Перечитать задачу после записи и отдать в форме списка."""
    row = await services.get_task_out(
        db, workspace_id=user.workspace_id, task_id=task_id
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Задача не найдена")
    return MyTaskOut.model_validate(row)
