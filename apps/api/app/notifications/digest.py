"""Утреннее письмо менеджеру — его настоящие задачи.

Три раздела по сроку открытых задач, в поясе получателя:
  1. Просрочено — срок уже прошёл;
  2. Сегодня — срок до конца сегодняшнего дня;
  3. На неделе — следующие 7 дней.

Круг задач тот же, что в «Задачах» (`/me/tasks`): явный исполнитель, иначе
ответственный за лид, иначе автор. Нет ни одной задачи — письмо не уходит.

До 09.12.2026 здесь были ИИ-«план дня» (топ-5 лидов по почти неизменным
баллам — каждый день одни и те же), старые `followups` (всегда пусто) и
ИИ-сводки. Кирилл три недели получал одно и то же письмо — поэтому только
задачи, без ИИ.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone, tzinfo
from html import escape
from pathlib import Path
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.services import open_tasks_due_between
from app.notifications.email_sender import send_email

log = structlog.get_logger()

_TEMPLATE_PATH = Path(__file__).parent / "templates" / "daily_digest.html"

SECTION_LIMIT = 10
_FETCH_LIMIT = 50  # сколько считаем для «и ещё N»
_WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]


def _row_html(left: str, mid: str, right: str = "") -> str:
    right_html = (
        f'<td align="right" style="padding:8px 0;font-size:11px;color:#9b9994;'
        f'font-family:ui-monospace,SFMono-Regular,Menlo,monospace;white-space:nowrap;'
        f'vertical-align:top;">{escape(right)}</td>'
        if right else ""
    )
    return (
        f'<tr>'
        f'<td style="padding:8px 12px 8px 0;font-size:13px;color:#1a1a1a;'
        f'vertical-align:top;">{escape(left)}</td>'
        f'<td style="padding:8px 12px 8px 0;font-size:12px;color:#6b6862;'
        f'vertical-align:top;">{escape(mid)}</td>'
        f'{right_html}'
        f'</tr>'
    )


def _when(due: datetime, tz: tzinfo, kind: str) -> str:
    local = due.astimezone(tz)
    if kind == "today":
        return local.strftime("%H:%M")
    if kind == "week":
        return f"{_WEEKDAYS[local.weekday()]} {local.strftime('%d.%m')}"
    return local.strftime("%d.%m")


def _section_html(title: str, rows: list[dict], tz: tzinfo, kind: str) -> str:
    """Раздел целиком; пустой раздел не выводится вовсе."""
    if not rows:
        return ""
    lines = [
        '<tr><td style="padding:16px 28px 4px 28px;border-top:1px solid rgba(0,0,0,0.06);">'
        '<div style="font-size:11px;letter-spacing:0.2em;text-transform:uppercase;'
        'color:#6b6862;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;'
        f'font-weight:600;">{escape(title)} · {len(rows)}</div></td></tr>',
        '<tr><td style="padding:8px 28px 16px 28px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0">',
    ]
    for task in rows[:SECTION_LIMIT]:
        lines.append(
            _row_html(
                (task["text"] or "Задача")[:140],
                task["lead_company_name"] or "Без лида",
                _when(task["task_due_at"], tz, kind),
            )
        )
    lines.append("</table>")
    if len(rows) > SECTION_LIMIT:
        lines.append(
            f'<div style="font-size:12px;color:#9b9994;padding-top:6px;">'
            f"и ещё {len(rows) - SECTION_LIMIT} — в разделе «Задачи»</div>"
        )
    lines.append("</td></tr>")
    return "".join(lines)


async def build_digest_for_user(
    session: AsyncSession,
    *,
    user_id: UUID,
    workspace_id: UUID,
    user_name: str,
    user_email: str,
    today: date,
    tz: tzinfo = timezone.utc,
    now: datetime | None = None,
) -> bool:
    """Собрать и отправить письмо. True — отправлено (или залогировано в
    режиме без SMTP), False — задач нет или отправка не удалась."""
    bound_log = log.bind(user_id=str(user_id), today=str(today))
    now = now or datetime.now(timezone.utc)
    day_end = datetime.combine(today + timedelta(days=1), time.min, tzinfo=tz)
    week_end = day_end + timedelta(days=7)

    async def window(due_from: datetime | None, due_before: datetime) -> list[dict]:
        return await open_tasks_due_between(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
            due_from=due_from,
            due_before=due_before,
            limit=_FETCH_LIMIT,
        )

    overdue = await window(None, now)
    today_rows = await window(now, day_end)
    week_rows = await window(day_end, week_end)

    if not overdue and not today_rows and not week_rows:
        bound_log.info("digest.skip_empty")
        return False

    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    rendered = template.format(
        date=today.strftime("%d.%m.%Y"),
        user_name=escape(user_name or user_email or "коллега"),
        sections_html="".join(
            [
                _section_html("Просрочено", overdue, tz, "overdue"),
                _section_html("Сегодня", today_rows, tz, "today"),
                _section_html("На неделе", week_rows, tz, "week"),
            ]
        ),
    )

    sent = await send_email(
        to=user_email,
        subject=f"Задачи на {today.strftime('%d.%m.%Y')} — DrinkX CRM",
        html=rendered,
    )
    bound_log.info(
        "digest.dispatched",
        sent=sent,
        overdue=len(overdue),
        today=len(today_rows),
        week=len(week_rows),
    )
    return sent
