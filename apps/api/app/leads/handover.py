"""Что происходит с лидом, когда он переходит к другому менеджеру.

Решения владельца 21.12.2026. Новый ответственный не должен получать
карточку «в никуда» — с чужими просроченными задачами и непонятным
следующим шагом. Поэтому при смене ответственного:

1. Этап: незакрытый лид возвращается на начало воронки («Первый
   контакт» — самый левый рабочий этап). Исключение — «Не отвечает»:
   там ждут необработанные заявки, уход с этого этапа убрал бы заявку из
   «Входящих». Выигранные и проигранные лиды не трогаем. Пока у лида есть
   незавершённый проект, этап тоже не меняем (решение 23.12.2026).
2. Задачи прежнего ответственного (и задачи без исполнителя — их и так
   делал владелец): просроченные уходят в архив карточки с пометкой
   «передано» — не засчитываются выполненными и восстанавливаются;
   остальные переходят новому ответственному. Задачи других участников
   остаются у них.
3. Новому ответственному — задача «Освежить контакт» на следующий
   рабочий день, 11:00 МСК (у закрытых сделок — нет). Автор — система.
   При повторной передаче открытая задача «Освежить» не дублируется,
   а переезжает.

Когда срабатывает:
- передача от человека человеку (`services.transfer_lead`, перехват
  занятой карточки руководителем);
- выдача из базы лида, по которому уже работали — так после увольнения
  лиды возвращаются в базу и потом выдаются заново. Чистые лиды из базы
  выдаются как раньше.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import Activity, ActivityType
from app.leads.models import Lead
from app.pipelines.entry import PARKING_MARK
from app.pipelines.models import Stage
from app.projects.rules import has_open_project

WORK_TZ = ZoneInfo("Europe/Moscow")
FRESH_TASK_HOUR = 11
FRESH_TASK_SOURCE = "lead_transfer"
FRESH_TASK_TEXT = (
    "Освежить контакт: лид передан вам — изучите историю, "
    "свяжитесь с клиентом и запланируйте следующий шаг"
)
ARCHIVE_REASON = "передано другому менеджеру"

# Нерабочие праздничные дни РФ (месяц, день). Переносы выходных по
# производственному календарю не учитываем — задача съедет максимум на день.
HOLIDAYS: frozenset[tuple[int, int]] = frozenset(
    {(1, d) for d in range(1, 9)}
    | {(2, 23), (3, 8), (5, 1), (5, 9), (6, 12), (11, 4), (12, 31)}
)

# Что считается «по лиду уже работали»: действия людей. Текст заявки с
# сайта и системные строки не в счёт. Автора не проверяем: у записей
# удалённых сотрудников он стёрт.
_WORK_TYPES = ("phone", "email", "tg", "file", "stage_change")


def _is_day_off(day: date) -> bool:
    return day.weekday() >= 5 or (day.month, day.day) in HOLIDAYS


def next_working_day_due(now: datetime) -> datetime:
    """11:00 МСК ближайшего рабочего дня после `now`."""
    day = now.astimezone(WORK_TZ).date() + timedelta(days=1)
    while _is_day_off(day):
        day += timedelta(days=1)
    return datetime.combine(day, time(FRESH_TASK_HOUR), WORK_TZ).astimezone(timezone.utc)


def _is_parking(stage: Stage) -> bool:
    return PARKING_MARK in stage.name.lower()


def reset_target(stages: list[Stage], current: Stage | None) -> Stage | None:
    """Куда вернуть лид, или None — этап не меняем.

    Начало воронки — самый левый незакрытый этап без «не отвеча» в
    названии (то же правило, что у NOT_A_DEAL_YET_SQL).
    """
    if current is None or current.is_won or current.is_lost or _is_parking(current):
        return None
    working = sorted(
        (s for s in stages if not s.is_won and not s.is_lost and not _is_parking(s)),
        key=lambda s: s.position,
    )
    if not working or working[0].id == current.id:
        return None
    return working[0]


async def was_worked(db: AsyncSession, lead_id: uuid.UUID) -> bool:
    """По лиду уже работали люди: звонки, письма, смены этапа, комментарии
    (кроме текста заявки с сайта)."""
    comment_by_people = (Activity.type == ActivityType.comment.value) & (
        Activity.payload_json["source"].as_string().is_distinct_from("webform")
    )
    stmt = select(
        exists().where(
            Activity.lead_id == lead_id,
            or_(Activity.type.in_(_WORK_TYPES), comment_by_people),
        )
    )
    return bool((await db.execute(stmt)).scalar())


async def fresh_start(
    db: AsyncSession,
    lead: Lead,
    *,
    old_owner_id: uuid.UUID | None,
    new_owner_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    now: datetime | None = None,
) -> None:
    """Применить правило к одному лиду. Вызывающий коммитит.

    `old_owner_id=None` — лид пришёл из базы; тогда «задачи прежнего
    владельца» — это задачи без исполнителя.
    """
    if old_owner_id == new_owner_id:
        return
    if lead.archived_at is not None or lead.deleted_at is not None:
        return
    now = now or datetime.now(timezone.utc)

    closed = False
    if lead.stage_id is not None and lead.pipeline_id is not None:
        stages = list(
            (await db.execute(select(Stage).where(Stage.pipeline_id == lead.pipeline_id)))
            .scalars()
            .all()
        )
        current = next((s for s in stages if s.id == lead.stage_id), None)
        closed = current is not None and (current.is_won or current.is_lost)
        target = reset_target(stages, current)
        if target is not None and not await has_open_project(db, lead.id):
            from app.automation.stage_change import move_stage

            await move_stage(db, lead, target, actor_id)

    owner_match = Activity.assignee_user_id.is_(None)
    if old_owner_id is not None:
        owner_match = owner_match | (Activity.assignee_user_id == old_owner_id)
    open_tasks = list(
        (
            await db.execute(
                select(Activity).where(
                    Activity.lead_id == lead.id,
                    Activity.type == ActivityType.task.value,
                    Activity.task_done.is_(False),
                    Activity.archived_at.is_(None),
                    owner_match,
                )
            )
        )
        .scalars()
        .all()
    )

    due = next_working_day_due(now)
    fresh_task: Activity | None = None
    for task in open_tasks:
        if (task.payload_json or {}).get("source") == FRESH_TASK_SOURCE and fresh_task is None:
            fresh_task = task
            continue
        if task.task_due_at is not None and task.task_due_at < now:
            task.archived_at = now
            task.payload_json = {**(task.payload_json or {}), "archived_reason": ARCHIVE_REASON}
        else:
            task.assignee_user_id = new_owner_id

    if fresh_task is not None:
        fresh_task.assignee_user_id = new_owner_id
        fresh_task.task_due_at = due
    elif not closed:
        # Закрытую сделку освежать незачем.
        db.add(
            Activity(
                lead_id=lead.id,
                user_id=None,
                assignee_user_id=new_owner_id,
                type=ActivityType.task.value,
                body=FRESH_TASK_TEXT,
                payload_json={"title": FRESH_TASK_TEXT, "source": FRESH_TASK_SOURCE},
                task_due_at=due,
            )
        )
    await db.flush()
