"""Утреннее письмо читает настоящие задачи (09.12.2026).

`open_tasks_due_between` — окно по сроку открытых задач человека, по тому же
правилу исполнителя, что и `/me/tasks`. Письмо строит из него три раздела.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.conftest import POSTGRES_AVAILABLE
from tests.test_task_list_completeness import _lead, _task, _user

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")

NOW = datetime.now(timezone.utc)


@skip_no_pg
@pytest.mark.asyncio
async def test_window_keeps_only_open_tasks_of_this_person_in_range(db, workspace):
    from app.activity.services import open_tasks_due_between

    me = await _user(db, workspace.id, "manager", "Kirill")
    other = await _user(db, workspace.id, "manager", "Anton")
    mine = await _lead(db, workspace.id, me.id)
    theirs = await _lead(db, workspace.id, other.id)

    def add(**kw):
        db.add(_task(workspace_id=workspace.id, user_id=me.id, **kw))

    add(lead_id=mine.id, text="просрочена", due=NOW - timedelta(days=2), done=False)
    add(lead_id=mine.id, text="закрыта", due=NOW - timedelta(days=1), done=True)
    add(lead_id=mine.id, text="через месяц", due=NOW + timedelta(days=30), done=False)
    add(lead_id=mine.id, text="без срока", due=None, done=False)
    # Чужой лид, но поручено мне — моя; на моём лиде, но поручено Антону — не моя.
    add(lead_id=theirs.id, text="поручено мне", due=NOW - timedelta(hours=1),
        done=False, assignee_user_id=me.id)
    add(lead_id=mine.id, text="поручено Антону", due=NOW - timedelta(hours=1),
        done=False, assignee_user_id=other.id)
    await db.flush()

    overdue = await open_tasks_due_between(
        db, workspace_id=workspace.id, user_id=me.id, due_from=None, due_before=NOW,
    )
    assert [t["text"] for t in overdue] == ["просрочена", "поручено мне"]

    week = await open_tasks_due_between(
        db, workspace_id=workspace.id, user_id=me.id,
        due_from=NOW, due_before=NOW + timedelta(days=8),
    )
    assert week == []
