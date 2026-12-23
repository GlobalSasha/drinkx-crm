"""Проекты по HTTP: создание из лида, чтение, правка и доступ.

Доступ — правило лида: чужой проект отвечает 404, участник читает, но не
меняет (403), руководитель видит всё. Needs PostgreSQL.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from app.activity.models import Activity
from app.auth.models import User, Workspace
from app.contacts.models import Contact
from app.leads.models import Lead, LeadParticipant
from app.pipelines.models import Stage
from app.projects import services
from app.projects.models import Project, ProjectStep
from app.projects.routers import http_errors
from app.projects.rules import msk_today
from tests.conftest import POSTGRES_AVAILABLE

pytestmark = [
    pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL"),
    pytest.mark.asyncio,
]


async def call(db, actor, method: str, path: str, json=None):
    from app.auth.dependencies import current_user
    from app.db import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: actor
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            res = await c.request(method, path, json=json)
            return res.status_code, res.json() if res.content else None
    finally:
        app.dependency_overrides.clear()


async def _user(db, workspace, role="manager", name="Антон"):
    u = User(workspace_id=workspace.id, email=f"{uuid.uuid4().hex}@example.com",
             name=name, role=role)
    db.add(u)
    await db.flush()
    return u


async def _lead(db, workspace, owner=None, name="Ромашка", **kw):
    lead = Lead(
        workspace_id=workspace.id, company_name=name,
        assignment_status="assigned" if owner else "pool",
        assigned_to=owner.id if owner else None, **kw,
    )
    db.add(lead)
    await db.flush()
    return lead


async def _join(db, lead, user):
    db.add(LeadParticipant(lead_id=lead.id, user_id=user.id))
    await db.flush()


async def _stage(db, pipe, name, position, **kw):
    s = Stage(pipeline_id=pipe.id, name=name, position=position, **kw)
    db.add(s)
    await db.flush()
    return s


async def _create(db, actor, lead, **body):
    status, out = await call(db, actor, "POST", f"/leads/{lead.id}/projects",
                             {"name": "Пилот · Ромашка", "move_to_pilot": False, **body})
    assert status == 201, out
    return out


async def _set(db, project_id, **values):
    """Состояния, маршруты к которым появятся позже: запуск и завершение."""
    p = await db.get(Project, uuid.UUID(project_id))
    for key, value in values.items():
        setattr(p, key, value)
    await db.flush()


async def _count(db, lead):
    return await db.scalar(select(func.count()).where(Project.lead_id == lead.id))


# --- создание ---------------------------------------------------------------


async def test_create_has_two_default_steps(db, workspace, user):
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead, name="  Пилот · Ромашка ", planned_start="2027-04-01")

    assert [(s["name"], s["starts_on"], s["ends_on"], s["done"]) for s in out["steps"]] == [
        ("Документы", None, None, False), ("Локации", None, None, False)]
    assert out["name"] == "Пилот · Ромашка"
    assert out["equipment"] == [] and out["points"] == []
    assert (out["status"], out["day"], out["planned_start"]) == ("preparation", None, "2027-04-01")
    assert (out["company_name"], out["manager_name"]) == ("Ромашка", "Manager")
    assert out["missing"] == ["documents", "locations", "equipment"]
    assert out["can_edit"] is out["can_manage"] is True
    assert out["lead_closed"] is False
    assert await call(db, user, "GET", f"/projects/{out['id']}") == (200, out)

    feed = (await db.execute(select(Activity).where(Activity.lead_id == lead.id))).scalar_one()
    assert (feed.type, feed.user_id) == ("system", user.id)
    assert feed.payload_json == {"source": "project", "event": "created", "project_id": out["id"]}


async def test_second_open_project_conflicts(db, workspace, user):
    lead = await _lead(db, workspace, user)
    first = await _create(db, user, lead)
    body = {"name": "Второй", "move_to_pilot": False}
    status, out = await call(db, user, "POST", f"/leads/{lead.id}/projects", body)
    assert (status, out["detail"]) == (409, "У лида уже есть незавершённый проект")
    assert await _count(db, lead) == 1

    # завершённый не мешает; в списке лида новые сверху
    await _set(db, first["id"], status="lost", finished_at=datetime.now(timezone.utc),
               created_at=datetime.now(timezone.utc) - timedelta(days=5))
    second = await _create(db, user, lead)
    status, listed = await call(db, user, "GET", f"/leads/{lead.id}/projects")
    assert [p["id"] for p in listed] == [second["id"], first["id"]]


async def test_unique_index_catches_race(db, workspace, user, monkeypatch):
    lead = await _lead(db, workspace, user)
    await _create(db, user, lead)

    async def not_seen_yet(*_args):
        return False

    # соседний запрос вставил проект между проверкой и вставкой
    monkeypatch.setattr(services, "has_open_project", not_seen_yet)
    status, out = await call(db, user, "POST", f"/leads/{lead.id}/projects",
                             {"name": "Второй", "move_to_pilot": False})
    assert (status, out["detail"]) == (409, "У лида уже есть незавершённый проект")
    assert await _count(db, lead) == 1

    with pytest.raises(IntegrityError, match="uq_projects_open_lead"):
        async with db.begin_nested():
            db.add(Project(workspace_id=workspace.id, lead_id=lead.id, name="Второй"))
            await db.flush()


async def test_other_integrity_errors_are_not_masked(db, workspace, user):
    lead = await _lead(db, workspace, user)
    ghost = User(id=uuid.uuid4(), workspace_id=workspace.id, email="x@example.com",
                 name="Нет в базе", role="admin")
    with pytest.raises(IntegrityError, match="created_by"):
        await services.create_project(db, lead, actor=ghost, name="Пилот",
                                      planned_start=None, move_to_pilot=False)


@pytest.mark.parametrize("closed", ["is_won", "is_lost"])
async def test_create_on_closed_lead_refused(db, workspace, user, pipeline, closed):
    pipe, _ = pipeline
    end = await _stage(db, pipe, "Закрыто", 9, **{closed: True})
    lead = await _lead(db, workspace, user, pipeline_id=pipe.id, stage_id=end.id)
    status, out = await call(db, user, "POST", f"/leads/{lead.id}/projects",
                             {"name": "Пилот", "move_to_pilot": False})
    assert (status, out["detail"]) == (409, "Лид закрыт. Сначала верните его в работу")
    assert await _count(db, lead) == 0


async def test_lead_closed_by_parallel_request_gets_no_project(db, workspace, user, pipeline):
    from tests.conftest import _test_session_factory

    pipe, first = pipeline
    won = await _stage(db, pipe, "Закрыто", 9, is_won=True)
    lead = await _lead(db, workspace, user, pipeline_id=pipe.id, stage_id=first.id)
    await db.commit()

    async with _test_session_factory() as closing:
        (await closing.get(Lead, lead.id)).stage_id = won.id
        await closing.flush()
        creating = asyncio.create_task(services.create_project(
            db, lead, actor=user, name="Пилот", planned_start=None, move_to_pilot=False))
        done, _ = await asyncio.wait({creating}, timeout=0.3)
        assert not done  # ждёт, пока закрытие лида закончится
        await closing.commit()
    with pytest.raises(services.ProjectConflict, match="Лид закрыт"):
        await creating


async def test_merged_lead_gets_no_project(db, workspace, user):
    lead = await _lead(db, workspace, user, archived_at=datetime.now(timezone.utc))
    status, _ = await call(db, user, "POST", f"/leads/{lead.id}/projects",
                           {"name": "Пилот", "move_to_pilot": False})
    assert status == 409
    assert await _count(db, lead) == 0


async def test_pool_lead_is_for_heads_only(db, workspace, user, admin_user):
    user.can_access_lead_pool = True
    lead = await _lead(db, workspace)
    path, body = f"/leads/{lead.id}/projects", {"name": "Пилот", "move_to_pilot": False}
    assert (await call(db, user, "POST", path, body))[0] == 404
    assert (await call(db, admin_user, "POST", path, body))[0] == 201


async def test_move_to_pilot(db, workspace, user, pipeline):
    pipe, first = pipeline
    await _stage(db, pipe, "Пилот не нужен (отказ)", 2, is_lost=True)
    pilot = await _stage(db, pipe, "Запуск ПИЛОТА", 3)
    after = await _stage(db, pipe, "Серия", 4)
    pilot_id, after_id = pilot.id, after.id

    async def stage_after(start_id, move):
        lead = await _lead(db, workspace, user, pipeline_id=pipe.id, stage_id=start_id)
        await _create(db, user, lead, move_to_pilot=move)
        return await db.scalar(select(Lead.stage_id).where(Lead.id == lead.id))

    assert await stage_after(first.id, True) == pilot_id
    assert await stage_after(first.id, False) == first.id
    assert await stage_after(after_id, True) == after_id  # назад не возвращаем


async def test_move_to_pilot_without_such_stage_is_skipped(db, workspace, user, pipeline):
    pipe, first = pipeline
    lead = await _lead(db, workspace, user, pipeline_id=pipe.id, stage_id=first.id)
    await _create(db, user, lead, move_to_pilot=True)
    assert await db.scalar(select(Lead.stage_id).where(Lead.id == lead.id)) == first.id


async def test_blocked_pilot_move_creates_nothing(db, workspace, user, pipeline):
    pipe, first = pipeline
    first_id = first.id
    await _stage(db, pipe, "Договор / пилот", 6)
    lead = await _lead(db, workspace, user, pipeline_id=pipe.id, stage_id=first.id)
    lead_id = lead.id
    path, body = f"/leads/{lead_id}/projects", {"name": "Пилот", "move_to_pilot": True}

    status, out = await call(db, user, "POST", path, body)
    assert status == 409
    assert [v["code"] for v in out["detail"]["violations"]] == ["economic_buyer_required"]
    assert await db.scalar(select(Lead.stage_id).where(Lead.id == lead_id)) == first_id
    assert await db.scalar(select(func.count()).where(Project.lead_id == lead_id)) == 0
    assert await db.scalar(select(func.count()).where(Activity.lead_id == lead_id)) == 0

    db.add(Contact(lead_id=lead_id, workspace_id=workspace.id, name="Иван",
                   role_type="economic_buyer"))
    await db.flush()
    assert (await call(db, user, "POST", path, body))[0] == 201


async def test_pilot_move_sends_automation_emails_after_commit(
    db, workspace, user, pipeline, monkeypatch
):
    from app.automation_builder import dispatch

    pipe, first = pipeline
    await _stage(db, pipe, "Пилот", 3)
    lead = await _lead(db, workspace, user, pipeline_id=pipe.id, stage_id=first.id)
    flushed = []

    async def flush(pending):
        flushed.append((pending, db.in_transaction()))

    monkeypatch.setattr(dispatch, "flush_pending_email_dispatches", flush)
    await _create(db, user, lead, move_to_pilot=True)
    assert flushed == [([], False)]


# --- доступ -----------------------------------------------------------------


async def test_foreign_manager_gets_404(db, workspace, user):
    stranger = await _user(db, workspace)
    out = await _create(db, user, await _lead(db, workspace, user))
    path = f"/projects/{out['id']}"
    missing = await call(db, stranger, "GET", f"/projects/{uuid.uuid4()}")
    assert missing == (404, {"detail": "Проект не найден"})
    assert await call(db, stranger, "GET", path) == missing
    assert await call(db, stranger, "PATCH", path, {"name": "Чужой"}) == missing
    assert await call(db, stranger, "DELETE", path) == missing
    assert await call(db, stranger, "POST", f"{path}/steps", {"name": "Меню"}) == missing
    assert (await call(db, stranger, "GET", f"/leads/{out['lead_id']}/projects"))[0] == 404


async def test_other_workspace_admin_gets_404(db, workspace, user):
    other = Workspace(name="Другое", plan="pro", sprint_capacity_per_week=20)
    db.add(other)
    await db.flush()
    admin = await _user(db, other, role="admin")
    out = await _create(db, user, await _lead(db, workspace, user))
    assert (await call(db, admin, "GET", f"/projects/{out['id']}"))[0] == 404
    assert await call(db, admin, "GET", "/projects") == (200, {"items": []})
    assert await call(db, admin, "GET", "/projects/marks") == (200, {})


async def test_participant_reads_but_cannot_write(db, workspace, user):
    helper = await _user(db, workspace)
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    await _join(db, lead, helper)
    path = f"/projects/{out['id']}"
    step = f"{path}/steps/{out['steps'][0]['id']}"

    status, seen = await call(db, helper, "GET", path)
    assert (status, seen["can_edit"], seen["can_manage"]) == (200, False, False)
    assert (await call(db, helper, "GET", f"/leads/{lead.id}/projects"))[0] == 200
    for method, url, body in [
        ("PATCH", path, {"name": "Другое"}),
        ("DELETE", path, None),
        ("POST", f"{path}/steps", {"name": "Меню"}),
        ("PATCH", step, {"done": True}),
        ("DELETE", step, None),
        ("POST", f"{path}/points", {"name": "ТЦ Север"}),
        ("POST", f"/leads/{lead.id}/projects", {"name": "Ещё", "move_to_pilot": False}),
    ]:
        assert (await call(db, helper, method, url, body))[0] == 403, (method, url)


async def test_manager_list_shows_own_and_participated_head_sees_all(db, workspace, user):
    other = await _user(db, workspace, name="Влада")
    head = await _user(db, workspace, role="head", name="Кирилл")
    own = await _create(db, user, await _lead(db, workspace, user, "Своя"))
    joined_lead = await _lead(db, workspace, other, "Общая")
    joined = await _create(db, other, joined_lead)
    await _join(db, joined_lead, user)
    foreign = await _create(db, other, await _lead(db, workspace, other, "Чужая"))
    pool = await _create(db, head, await _lead(db, workspace, None, "Из базы"))

    async def ids(actor, query=""):
        status, out = await call(db, actor, "GET", f"/projects{query}")
        assert status == 200, out
        return {p["id"] for p in out["items"]}

    mine = {own["id"], joined["id"]}
    everything = mine | {foreign["id"], pool["id"]}
    assert await ids(user) == mine
    assert await ids(user, f"?manager_id={other.id}") == mine  # фильтр — только руководству
    assert await ids(head) == everything
    assert await ids(head, f"?manager_id={other.id}") == {joined["id"], foreign["id"]}

    _, marks = await call(db, user, "GET", "/projects/marks")
    assert marks == {
        p["lead_id"]: {"project_id": p["id"], "status": "preparation", "day": None}
        for p in (own, joined)
    }
    assert len((await call(db, head, "GET", "/projects/marks"))[1]) == 4


async def test_trashed_lead_hides_project(db, workspace, user, admin_user):
    trashed = await _lead(db, workspace, user)
    archived = await _lead(db, workspace, user)
    out = await _create(db, user, trashed)
    await _create(db, user, archived)
    now = datetime.now(timezone.utc)
    trashed.deleted_at = now
    archived.archived_at = now
    await db.flush()

    for actor in (user, admin_user):
        assert (await call(db, actor, "GET", f"/projects/{out['id']}"))[0] == 404
        assert (await call(db, actor, "GET", "/projects"))[1] == {"items": []}
        assert (await call(db, actor, "GET", "/projects/marks"))[1] == {}

    trashed.deleted_at = None
    await db.flush()
    assert [p["id"] for p in (await call(db, user, "GET", "/projects"))[1]["items"]] == [out["id"]]


async def test_people_suggestions_only_from_visible_projects(db, workspace, user):
    other = await _user(db, workspace)
    olga = {"name": "Ольга", "role": "Инженер", "phone": "+7 900 000-00-01"}
    pavel = {"name": "Павел", "role": None, "phone": None}
    secret = {"name": "Скрытый", "role": None, "phone": None}
    for owner, people in [(user, [olga, pavel]), (user, [{**olga, "name": "ольга"}]),
                          (other, [secret])]:
        p = await _create(db, owner, await _lead(db, workspace, owner))
        assert (await call(db, owner, "PATCH", f"/projects/{p['id']}", {"people": people}))[0] == 200

    status, out = await call(db, user, "GET", "/projects/people")
    assert status == 200
    assert sorted(p["name"].casefold() for p in out) == ["ольга", "павел"]


# --- список -----------------------------------------------------------------


async def test_list_flags_order_and_finished_tab(db, workspace, user):
    today = msk_today()
    calm = await _create(db, user, await _lead(db, workspace, user), planned_start="2027-01-10")
    late = await _create(db, user, await _lead(db, workspace, user), planned_start="2027-02-10")
    bare = await _create(db, user, await _lead(db, workspace, user))
    for project, days in ((late, -1), (calm, 3), (calm, 5)):
        assert (await call(db, user, "POST", f"/projects/{project['id']}/steps", {
            "name": f"Меню {days}", "ends_on": str(today + timedelta(days=days))}))[0] == 201
    await call(db, user, "POST", f"/projects/{late['id']}/points",
               {"name": "ТЦ Север", "status": "problem", "problem": "Нет розетки"})

    _, out = await call(db, user, "GET", "/projects")
    assert [p["id"] for p in out["items"]] == [late["id"], calm["id"], bare["id"]]
    first, second, third = out["items"]
    assert (first["overdue_steps"], first["problems"], first["no_dates"]) == (
        1, [{"point": "ТЦ Север", "problem": "Нет розетки"}], False)
    assert second["next_step"] == {"name": "Меню 3", "ends_on": str(today + timedelta(days=3))}
    assert (second["overdue_steps"], second["problems"]) == (0, [])
    assert (third["no_dates"], third["next_step"]) == (True, None)

    # завершённые: последние сверху, прежние просрочки и проблемы не поднимают
    now = datetime.now(timezone.utc)
    await _set(db, late["id"], status="lost", finished_at=now - timedelta(days=2))
    await _set(db, bare["id"], status="won", finished_at=now - timedelta(days=1))
    _, out = await call(db, user, "GET", "/projects?tab=finished")
    assert [p["id"] for p in out["items"]] == [bare["id"], late["id"]]
    assert (out["items"][1]["overdue_steps"], out["items"][1]["problems"]) == (0, [])
    assert out["items"][1]["next_step"] is None
    assert [p["id"] for p in (await call(db, user, "GET", "/projects"))[1]["items"]] == [calm["id"]]
    assert list((await call(db, user, "GET", "/projects/marks"))[1]) == [calm["lead_id"]]


async def test_list_query_count_does_not_grow(db, workspace, user):
    from tests.conftest import _test_engine

    queries: list[str] = []

    def record(_conn, _cur, statement, *_):
        queries.append(statement)

    async def measure():
        queries.clear()
        event.listen(_test_engine.sync_engine, "before_cursor_execute", record)
        try:
            await call(db, user, "GET", "/projects")
        finally:
            event.remove(_test_engine.sync_engine, "before_cursor_execute", record)
        return len(queries)

    await _create(db, user, await _lead(db, workspace, user))
    one = await measure()
    for _ in range(3):
        await _create(db, user, await _lead(db, workspace, user))
    assert 0 < one == await measure()


# --- правка -----------------------------------------------------------------


async def test_patch_changes_only_given_fields(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user), planned_start="2027-04-01")
    path = f"/projects/{out['id']}"
    status, out = await call(db, user, "PATCH", path, {
        "equipment": [{"equipment": " S400 ", "quantity": 2}, {"equipment": "", "quantity": None}],
        "criteria": [{"name": "Чашек в день", "target": "80"}],
        "people": [{"name": "Ольга", "role": "Инженер"}],
        "documents": [{"title": "Договор", "url": "https://example.com/d"}],
    })
    assert status == 200, out
    assert out["planned_start"] == "2027-04-01"
    assert out["equipment"] == [{"equipment": "S400", "quantity": 2}]
    assert out["criteria"] == [
        {"name": "Чашек в день", "target": "80", "fact": None, "source": None}]
    assert out["people"] == [{"name": "Ольга", "role": "Инженер", "phone": None}]
    assert out["documents"] == [{"title": "Договор", "url": "https://example.com/d"}]
    assert out["missing"] == ["locations"]

    status, out = await call(db, user, "PATCH", path, {"planned_start": None, "name": "Новое"})
    assert (out["planned_start"], out["name"], len(out["equipment"])) == (None, "Новое", 1)


@pytest.mark.parametrize("body", [
    {"name": "  "},
    {"name": None},
    {"name": "я" * 201},
    {"equipment": [{"equipment": "S400", "quantity": 0}]},
    {"equipment": [{"equipment": "", "quantity": 2}]},
    {"equipment": [{"equipment": "S400", "quantity": 1}] * 21},
    {"criteria": [{"name": "Чашек"}] * 21},
    {"people": [{"name": " ", "role": "Инженер"}]},
    {"people": [{"name": "Ольга"}] * 21},
    {"documents": [{"title": "Д", "url": "https://example.com"}] * 21},
])
async def test_bad_values_are_refused_in_russian(db, workspace, user, body):
    out = await _create(db, user, await _lead(db, workspace, user))
    status, err = await call(db, user, "PATCH", f"/projects/{out['id']}", body)
    assert status == 422
    if body != {"name": None}:
        # строка, а не список pydantic: интерфейс показывает только строку
        assert isinstance(err["detail"], str)
        assert any("а" <= ch <= "я" for ch in err["detail"].lower())


@pytest.mark.parametrize("url", ["javascript:alert(1)", " JavaScript:alert(1)", "example.com",
                                 "ftp://example.com", "data:text/html,x", "https://", ""])
async def test_javascript_link_422(db, workspace, user, url):
    out = await _create(db, user, await _lead(db, workspace, user))
    status, err = await call(db, user, "PATCH", f"/projects/{out['id']}",
                             {"documents": [{"title": "Договор", "url": url}]})
    assert (status, err["detail"]) == (422, "Ссылка должна начинаться с http:// или https://")


async def test_started_on_in_future_422(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user))
    path, today = f"/projects/{out['id']}", msk_today()
    # запуск — отдельное действие, правкой даты его не заменить
    assert (await call(db, user, "PATCH", path, {"started_on": str(today)}))[0] == 409

    await _set(db, out["id"], status="running", started_on=today)
    tomorrow = str(today + timedelta(days=1))
    assert (await call(db, user, "PATCH", path, {"started_on": tomorrow}))[0] == 422
    assert (await call(db, user, "PATCH", path, {"started_on": None}))[0] == 422
    status, out = await call(db, user, "PATCH", path,
                             {"started_on": str(today - timedelta(days=46))})
    assert (status, out["day"]) == (200, 47)


@pytest.mark.parametrize("bad", ["0206-03-08", "2019-12-31", "2101-01-01"])
async def test_dates_outside_2020_2100_are_refused(db, workspace, user, bad):
    lead = await _lead(db, workspace, user)
    refused = [await call(db, user, "POST", f"/leads/{lead.id}/projects",
                          {"name": "Пилот", "planned_start": bad, "move_to_pilot": False})]
    assert await _count(db, lead) == 0

    out = await _create(db, user, lead)
    path, step = f"/projects/{out['id']}", out["steps"][0]["id"]
    _, out = await call(db, user, "POST", f"{path}/points", {"name": "Склад"})
    point = out["points"][0]["id"]
    refused += [
        await call(db, user, method, path + tail, body) for method, tail, body in (
            ("PATCH", "", {"planned_start": bad}),
            ("POST", "/steps", {"name": "Меню", "starts_on": bad}),
            ("PATCH", f"/steps/{step}", {"starts_on": bad}),
            ("PATCH", f"/steps/{step}", {"ends_on": bad}),
            ("POST", "/points", {"name": "Офис", "started_on": bad}),
            ("PATCH", f"/points/{point}", {"started_on": bad}),
            ("POST", "/launch", {"started_on": bad}),
        )
    ]
    await _set(db, out["id"], status="running", started_on=msk_today())
    refused.append(await call(db, user, "PATCH", path, {"started_on": bad}))
    for status, err in refused:
        assert status == 422 and isinstance(err["detail"], str)
    # 2101 год у фактического запуска отвечает «в будущем», поэтому текст — у плана
    assert refused[0][1]["detail"] == "Проверьте дату: год должен быть от 2020 до 2100"


async def test_edge_dates_are_accepted(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user), planned_start="2100-12-31")
    status, out = await call(db, user, "PATCH", f"/projects/{out['id']}/steps/{out['steps'][0]['id']}",
                             {"starts_on": "2020-01-01", "ends_on": "2100-12-31"})
    assert status == 200


async def test_equipment_patch_leaves_lead_deal_items(db, workspace, user):
    deal = [{"equipment": "S300", "quantity": 5, "amount": 100.0}]
    lead = await _lead(db, workspace, user, deal_items=deal, deal_quantity=5, deal_amount=100)
    lead_id = lead.id
    out = await _create(db, user, lead)
    assert out["equipment"] == []
    await call(db, user, "PATCH", f"/projects/{out['id']}",
               {"equipment": [{"equipment": "S400", "quantity": 1}]})
    db.expire_all()
    row = (await db.execute(
        select(Lead.deal_items, Lead.deal_quantity, Lead.deal_amount).where(Lead.id == lead_id)
    )).one()
    assert (row.deal_items, row.deal_quantity, float(row.deal_amount)) == (deal, 5, 100.0)


async def test_finished_project_is_read_only(db, workspace, user):
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    path = f"/projects/{out['id']}"
    _, out = await call(db, user, "POST", f"{path}/points", {"name": "ТЦ Север"})
    await _set(db, out["id"], status="won", finished_at=datetime.now(timezone.utc))
    step, point = f"{path}/steps/{out['steps'][0]['id']}", f"{path}/points/{out['points'][0]['id']}"
    _, seen = await call(db, user, "GET", path)
    assert (seen["can_edit"], seen["can_manage"]) == (False, True)
    for method, url, body in [
        ("PATCH", path, {"name": "Новое"}),
        ("POST", f"{path}/steps", {"name": "Меню"}),
        ("PATCH", step, {"done": True}),
        ("DELETE", step, None),
        ("POST", f"{path}/points", {"name": "ТЦ"}),
        ("PATCH", point, {"status": "ready"}),
        ("DELETE", point, None),
    ]:
        assert (await call(db, user, method, url, body))[0] == 409, (method, url)


# --- этапы и точки ----------------------------------------------------------


async def test_step_lifecycle(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user))
    path = f"/projects/{out['id']}/steps"
    status, out = await call(db, user, "POST", path, {
        "name": "Меню", "starts_on": "2027-01-05", "ends_on": "2027-01-05", "responsible": "Ольга"})
    assert status == 201, out
    assert [s["name"] for s in out["steps"]] == ["Документы", "Локации", "Меню"]
    step = f"{path}/{out['steps'][2]['id']}"
    step_id = uuid.UUID(out["steps"][2]["id"])

    async def done_at():
        return await db.scalar(select(ProjectStep.done_at).where(ProjectStep.id == step_id))

    _, out = await call(db, user, "PATCH", step, {"done": True})
    assert out["steps"][2] == {**out["steps"][2], "done": True, "responsible": "Ольга",
                               "ends_on": "2027-01-05"}
    stamped = await done_at()
    assert stamped is not None
    await call(db, user, "PATCH", step, {"done": True, "responsible": None})
    assert await done_at() == stamped  # повторная отметка не сдвигает время
    _, out = await call(db, user, "PATCH", step, {"done": False})
    assert (out["steps"][2]["done"], out["steps"][2]["responsible"]) == (False, None)
    assert await done_at() is None

    _, out = await call(db, user, "DELETE", step)
    assert [s["name"] for s in out["steps"]] == ["Документы", "Локации"]
    assert (await call(db, user, "PATCH", step, {"done": True}))[0] == 404


async def test_step_end_before_start_422(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user))
    path = f"/projects/{out['id']}/steps"
    bad = {"name": "Меню", "starts_on": "2027-01-05", "ends_on": "2027-01-04"}
    status, err = await call(db, user, "POST", path, bad)
    assert (status, err["detail"]) == (422, "Конец этапа раньше начала")

    _, out = await call(db, user, "POST", path, {**bad, "ends_on": "2027-01-06"})
    step = f"{path}/{out['steps'][2]['id']}"
    # правка одного конца сверяется с сохранённым началом
    assert (await call(db, user, "PATCH", step, {"ends_on": "2027-01-04"}))[0] == 422
    _, seen = await call(db, user, "GET", f"/projects/{out['id']}")
    assert seen["steps"][2]["ends_on"] == "2027-01-06"


async def test_step_or_point_of_another_project_404(db, workspace, user):
    mine = await _create(db, user, await _lead(db, workspace, user))
    other = await _create(db, user, await _lead(db, workspace, user))
    _, other = await call(db, user, "POST", f"/projects/{other['id']}/points", {"name": "ТЦ Север"})
    for path, body in [
        (f"/projects/{mine['id']}/steps/{other['steps'][0]['id']}", {"done": True}),
        (f"/projects/{mine['id']}/points/{other['points'][0]['id']}", {"status": "ready"}),
    ]:
        assert (await call(db, user, "PATCH", path, body))[0] == 404, path
        assert (await call(db, user, "DELETE", path))[0] == 404, path
    assert await call(db, user, "GET", f"/projects/{other['id']}") == (200, other)


async def test_refusal_subclass_keeps_its_status():
    class Narrower(services.ProjectConflict):
        pass

    with pytest.raises(HTTPException) as caught, http_errors():
        raise Narrower("Нельзя")
    assert (caught.value.status_code, caught.value.detail) == (409, "Нельзя")


async def test_step_limit(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user))
    db.add_all([ProjectStep(project_id=uuid.UUID(out["id"]), name=f"Дело {i}", position=i)
                for i in range(2, 100)])
    await db.flush()
    status, err = await call(db, user, "POST", f"/projects/{out['id']}/steps", {"name": "101-е"})
    assert (status, err["detail"]) == (422, "Не больше 100 этапов")


async def test_problem_status_requires_text_422(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user))
    path = f"/projects/{out['id']}/points"
    for problem in (None, "  "):
        status, err = await call(db, user, "POST", path,
                                 {"name": "ТЦ Север", "status": "problem", "problem": problem})
        assert (status, err["detail"]) == (422, "Напишите, что мешает")

    status, out = await call(db, user, "POST", path, {"name": "ТЦ Север"})
    assert (status, out["points"][0]["status"]) == (201, "preparing")
    point = f"{path}/{out['points'][0]['id']}"
    assert (await call(db, user, "PATCH", point, {"status": "problem"}))[0] == 422
    _, out = await call(db, user, "PATCH", point, {"status": "problem", "problem": "Нет воды"})
    assert out["points"][0]["problem"] == "Нет воды"
    # правка другого поля проблему не трогает, стереть её текст нельзя
    _, out = await call(db, user, "PATCH", point, {"note": "Звонить охране"})
    assert (out["points"][0]["problem"], out["points"][0]["note"]) == ("Нет воды", "Звонить охране")
    assert (await call(db, user, "PATCH", point, {"problem": None}))[0] == 422
    _, out = await call(db, user, "PATCH", point, {"status": "ready"})
    assert (out["points"][0]["status"], out["points"][0]["problem"]) == ("ready", None)
    _, out = await call(db, user, "DELETE", point)
    assert out["points"] == []


# --- удаление ---------------------------------------------------------------


async def test_delete_running_project_by_manager_403(db, workspace, user, admin_user):
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    path = f"/projects/{out['id']}"
    await _set(db, out["id"], status="running", started_on=date(2026, 12, 1))
    assert (await call(db, user, "DELETE", path))[0] == 403
    assert await _count(db, lead) == 1
    assert await call(db, admin_user, "DELETE", path) == (204, None)
    assert await _count(db, lead) == 0


async def test_owner_deletes_project_in_preparation(db, workspace, user):
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    assert await call(db, user, "DELETE", f"/projects/{out['id']}") == (204, None)
    assert await _count(db, lead) == 0
