"""Жизнь проекта по HTTP: запуск, перевод в сделку, отказ, возврат в работу.

Сделка — тот же лид: проект закрывается, только если лид перешёл на этап.
Needs PostgreSQL.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.activity.models import Activity
from app.auth.models import Workspace
from app.automation import stage_change
from app.automation_builder import dispatch
from app.automation_builder.models import Automation
from app.contacts.models import Contact
from app.leads.models import Lead
from app.pipelines.models import Pipeline
from app.projects import lifecycle, services
from app.projects.models import Project
from app.projects.rules import OPEN_STATUSES, msk_today
from app.template.models import MessageTemplate
from tests.conftest import POSTGRES_AVAILABLE, _test_session_factory
from tests.test_projects_api import _create, _join, _lead, _set, _stage, _user, call

pytestmark = [
    pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL"),
    pytest.mark.asyncio,
]

ITEMS = [{"equipment": "S400", "quantity": 2, "amount": 1500000},
         {"equipment": "S300", "quantity": 1, "amount": 500000.5}]
SALE = {"deal_items": ITEMS, "commercial_model": "sale"}
OLD_ITEMS = [{"equipment": "S100", "quantity": 1, "amount": 10.0}]


@pytest_asyncio.fixture
async def stages(db, pipeline):
    """Воронка как в проде: этап отказа стоит не последним."""
    pipe, first = pipeline
    return {
        "new": first.id,
        "lost": (await _stage(db, pipe, "Отказ от договора", 2, is_lost=True)).id,
        "pilot": (await _stage(db, pipe, "Пилот", 3)).id,
        "kp": (await _stage(db, pipe, "Коммерческое предложение", 4)).id,
        "contract": (await _stage(db, pipe, "Договор_счет_оплата", 5)).id,
        "supply": (await _stage(db, pipe, "Поставка", 6)).id,
        "won": (await _stage(db, pipe, "Выиграно", 7, is_won=True)).id,
    }


async def _in_pipe(db, workspace, owner, pipeline, stage_id, *, buyer=True, **kw):
    lead = await _lead(db, workspace, owner, pipeline_id=pipeline[0].id, stage_id=stage_id, **kw)
    if buyer:
        db.add(Contact(lead_id=lead.id, workspace_id=workspace.id, name="Иван",
                       role_type="economic_buyer"))
        await db.flush()
    return lead


async def _act(db, actor, project, action, body=None):
    return await call(db, actor, "POST", f"/projects/{project['id']}/{action}", body)


async def _row(db, lead_id):
    return (await db.execute(
        select(Lead.stage_id, Lead.deal_items, Lead.deal_amount, Lead.commercial_model,
               Lead.lost_reason).where(Lead.id == lead_id)
    )).one()


async def _status(db, project):
    return await db.scalar(select(Project.status).where(Project.id == uuid.UUID(project["id"])))


async def _events(db, lead_id):
    rows = await db.execute(
        select(Activity).where(Activity.lead_id == lead_id, Activity.type == "system")
        .order_by(Activity.created_at)
    )
    return [a.payload_json["event"] for a in rows.scalars()
            if (a.payload_json or {}).get("source") == "project"]


def _close_with_lead(monkeypatch):
    """Движок этапов, который сам закрывает проект закрытого лида."""
    async def hook(ctx, db):
        if not (ctx.to_stage.is_won or ctx.to_stage.is_lost):
            return
        project = await db.scalar(select(Project).where(
            Project.lead_id == ctx.lead.id, Project.status.in_(OPEN_STATUSES)))
        if project is not None:
            lifecycle.finish(db, project, status="won" if ctx.to_stage.is_won else "lost",
                             reason=ctx.lead.lost_reason, actor_id=ctx.user_id)

    monkeypatch.setattr(stage_change, "POST_ACTIONS", [*stage_change.POST_ACTIONS, hook])


# --- запуск -----------------------------------------------------------------


async def test_launch_past_date_and_marks_points(db, workspace, user):
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    for body in ({"name": "ТЦ Север", "status": "problem", "problem": "Нет воды"},
                 {"name": "ТЦ Юг"}):
        _, out = await call(db, user, "POST", f"/projects/{out['id']}/points", body)
    start = str(msk_today() - timedelta(days=46))
    status, out = await _act(db, user, out, "launch", {
        "started_on": start, "working_point_ids": [out["points"][0]["id"]]})

    assert status == 200, out
    assert (out["status"], out["day"], out["started_on"]) == ("running", 47, start)
    assert [(p["status"], p["started_on"], p["problem"]) for p in out["points"]] == [
        ("working", start, None), ("preparing", None, None)]
    assert await _events(db, lead.id) == ["created", "launched"]

    # запустить можно только из подготовки
    again = await _act(db, user, out, "launch",
                       {"started_on": str(msk_today()), "working_point_ids": []})
    assert again == (409, {"detail": "Пилот уже запущен или завершён"})


async def test_launch_refuses_future_date_and_foreign_point(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user))
    other = await _create(db, user, await _lead(db, workspace, user))
    _, out = await call(db, user, "POST", f"/projects/{out['id']}/points", {"name": "ТЦ Север"})
    _, other = await call(db, user, "POST", f"/projects/{other['id']}/points", {"name": "ТЦ Юг"})
    today = msk_today()
    for start, points in [
        (today + timedelta(days=1), []),
        (today, [out["points"][0]["id"], other["points"][0]["id"]]),
    ]:
        status, err = await _act(db, user, out, "launch", {
            "started_on": str(start), "working_point_ids": points})
        assert (status, type(err["detail"])) == (422, str), err
    assert await call(db, user, "GET", f"/projects/{out['id']}") == (200, out)


# --- сделка -----------------------------------------------------------------


async def test_convert_moves_same_lead_and_sets_sum(db, workspace, user, pipeline, stages):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"], deal_items=OLD_ITEMS)
    out = await _create(db, user, lead)
    status, out = await _act(db, user, out, "convert", SALE)
    assert status == 200, out
    assert (out["status"], out["can_edit"], out["lead_closed"]) == ("won", False, False)
    assert out["finished_at"] is not None
    assert out["equipment"] == []

    row = await _row(db, lead.id)
    assert (row.stage_id, float(row.deal_amount), row.commercial_model) == (
        stages["contract"], 2000000.5, "sale")
    assert [i["equipment"] for i in row.deal_items] == ["S400", "S300"]
    assert await _events(db, lead.id) == ["created", "won"]
    assert await _act(db, user, out, "convert", SALE) == (409, {"detail": "Проект уже завершён"})


@pytest.mark.parametrize("items", [[], [{"equipment": " ", "quantity": None}]])
async def test_convert_with_empty_items_keeps_leads_own(
    db, workspace, user, pipeline, stages, items
):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"],
                          deal_items=OLD_ITEMS, deal_amount=10)
    out = await _create(db, user, lead)
    status, _ = await _act(db, user, out, "convert", {**SALE, "deal_items": items})
    row = await _row(db, lead.id)
    assert (status, row.deal_items, float(row.deal_amount)) == (200, OLD_ITEMS, 10.0)


async def test_convert_blocked_by_gate_changes_nothing(db, workspace, user, pipeline, stages):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"], buyer=False,
                          deal_items=OLD_ITEMS, deal_amount=10)
    lead_id = lead.id
    out = await _create(db, user, lead)
    status, err = await _act(db, user, out, "convert", SALE)
    assert status == 409
    assert [(v["code"], v["hard"]) for v in err["detail"]["violations"]] == [
        ("economic_buyer_required", False)]

    await db.rollback()  # как закрытие сессии после ответа
    row = await _row(db, lead_id)
    assert (row.stage_id, row.deal_items, float(row.deal_amount), row.commercial_model) == (
        stages["pilot"], OLD_ITEMS, 10.0, None)
    assert await _status(db, out) == "preparation"
    assert await _events(db, lead_id) == ["created"]


async def test_convert_with_skip_reason_passes(db, workspace, user, pipeline, stages):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"], buyer=False)
    out = await _create(db, user, lead)
    status, err = await _act(db, user, out, "convert",
                             {**SALE, "gate_skipped": True, "skip_reason": " "})
    assert (status, err["detail"]) == (422, "Заполните поле «Причина пропуска проверки»")
    status, out = await _act(db, user, out, "convert",
                             {**SALE, "gate_skipped": True, "skip_reason": "Подпишет директор"})
    assert (status, out["status"]) == (200, "won")
    assert (await _row(db, lead.id)).stage_id == stages["contract"]


@pytest.mark.parametrize("asked", [None, "kp", "won"])
async def test_convert_when_lead_already_past_contract(
    db, workspace, user, pipeline, stages, asked
):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["supply"], buyer=False)
    out = await _create(db, user, lead)
    stage_id = str(stages[asked]) if asked else None
    status, out = await _act(db, user, out, "convert", {**SALE, "stage_id": stage_id})
    row = await _row(db, lead.id)
    assert (status, out["status"], row.stage_id) == (200, "won", stages["supply"])
    assert float(row.deal_amount) == 2000000.5


async def test_convert_without_contract_stage_needs_choice(db, workspace, user, pipeline):
    pipe, first = pipeline
    later = await _stage(db, pipe, "Поставка", 4)
    lead = await _in_pipe(db, workspace, user, pipeline, first.id)
    out = await _create(db, user, lead)
    assert await _act(db, user, out, "convert", SALE) == (422, {"detail": "Выберите этап"})
    status, _ = await _act(db, user, out, "convert", {**SALE, "stage_id": str(later.id)})
    assert (status, (await _row(db, lead.id)).stage_id) == (200, later.id)


async def test_convert_to_chosen_stage(db, workspace, user, pipeline, stages):
    """Раньше договора — можно, раньше нынешнего этапа — нет."""
    async def convert(asked):
        lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"])
        out = await _create(db, user, lead)
        status, _ = await _act(db, user, out, "convert",
                               {**SALE, "stage_id": str(stages[asked])})
        return status, (await _row(db, lead.id)).stage_id, await _status(db, out)

    assert await convert("kp") == (200, stages["kp"], "won")
    assert await convert("pilot") == (200, stages["pilot"], "won")
    assert await convert("supply") == (200, stages["supply"], "won")
    assert await convert("new") == (422, stages["pilot"], "preparation")
    assert await convert("lost") == (422, stages["pilot"], "preparation")


async def test_convert_to_foreign_stage_refused(db, workspace, user, pipeline, stages):
    async def foreign_stage(ws):
        pipe = Pipeline(workspace_id=ws.id, name="Другая", type="sales", position=1)
        db.add(pipe)
        await db.flush()
        return await _stage(db, pipe, "Договор", 9)

    other = Workspace(name="Другое", plan="pro", sprint_capacity_per_week=20)
    db.add(other)
    await db.flush()
    same_ws, other_ws = await foreign_stage(workspace), await foreign_stage(other)
    out = await _create(db, user, await _in_pipe(db, workspace, user, pipeline, stages["pilot"]))

    status, err = await _act(db, user, out, "convert", {**SALE, "stage_id": str(same_ws.id)})
    assert (status, err["detail"]["violations"][0]["code"]) == (409, "stage_wrong_pipeline")
    status, _ = await _act(db, user, out, "convert", {**SALE, "stage_id": str(other_ws.id)})
    assert status == 404
    assert await _status(db, out) == "preparation"


async def test_convert_from_preparation(db, workspace, user, pipeline, stages):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"])
    _, out = await _act(db, user, await _create(db, user, lead), "convert", SALE)
    assert (out["status"], out["day"], out["started_on"]) == ("won", None, None)


async def test_convert_rental_kept(db, workspace, user, pipeline, stages):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"], commercial_model="sale")
    out = await _create(db, user, lead)
    path = f"/projects/{out['id']}/convert"
    assert (await call(db, user, "POST", path, {**SALE, "commercial_model": "gift"}))[0] == 422
    assert (await call(db, user, "POST", path, {**SALE, "commercial_model": "rental"}))[0] == 200
    assert (await _row(db, lead.id)).commercial_model == "rental"


async def _convert_in(session, project_id, actor):
    """Сделка в соседней сессии, без commit: строка лида остаётся занятой."""
    project, lead = await services.ensure_project_access(
        session, project_id=uuid.UUID(project_id), user=actor, write=True)
    await lifecycle.convert(session, project, lead, deal_items=[], commercial_model="sale",
                            stage_id=None, gate_skipped=False, skip_reason=None, actor=actor)


@pytest.mark.parametrize("method, tail, body", [
    ("POST", "/convert", SALE),
    ("PATCH", "", {"name": "Другое"}),
    ("DELETE", "", None),
])
async def test_second_request_waits_and_sees_finished_project(
    db, workspace, user, pipeline, stages, method, tail, body
):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"])
    lead_id = lead.id
    out = await _create(db, user, lead)
    async with _test_session_factory() as rival:
        await _convert_in(rival, out["id"], user)
        second = asyncio.create_task(call(db, user, method, f"/projects/{out['id']}{tail}", body))
        done, _ = await asyncio.wait({second}, timeout=0.3)
        assert not done  # ждёт первого
        await rival.commit()
    # удалить завершённый проект менеджеру нельзя, изменить — никому
    assert (await second)[0] == (403 if method == "DELETE" else 409)
    await db.rollback()
    assert await _status(db, out) == "won"
    assert await _events(db, lead_id) == ["created", "won"]


async def _meanwhile(lead_id, **values):
    """Соседний запрос меняет лид, который сессия `db` уже прочитала."""
    async with _test_session_factory() as rival:
        await rival.execute(update(Lead).where(Lead.id == lead_id).values(**values))
        await rival.commit()


@pytest.mark.parametrize("start", ["pilot", "supply"])
async def test_convert_overwrites_parallel_deal_edit(
    db, workspace, user, pipeline, stages, start
):
    item = {"equipment": "S400", "quantity": 1, "amount": 100.0}
    lead = await _in_pipe(db, workspace, user, pipeline, stages[start],
                          deal_items=[item], deal_amount=100, commercial_model="sale")
    out = await _create(db, user, lead)
    await _meanwhile(lead.id, deal_amount=900, commercial_model="rental",
                     deal_items=[{**item, "amount": 900.0}])

    status, _ = await _act(db, user, out, "convert",
                           {"deal_items": [item], "commercial_model": "sale"})
    row = await _row(db, lead.id)
    assert (status, row.deal_items, float(row.deal_amount), row.commercial_model) == (
        200, [item], 100.0, "sale")


@pytest.mark.parametrize("change", ["trashed", "reassigned"])
async def test_lead_lost_before_the_lock_is_refused(
    db, workspace, user, pipeline, stages, change
):
    other = await _user(db, workspace)
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"])
    lead_id = lead.id
    out = await _create(db, user, lead)
    await _meanwhile(lead_id, **(
        {"deleted_at": datetime.now(timezone.utc)} if change == "trashed"
        else {"assigned_to": other.id}))

    assert await _act(db, user, out, "convert", SALE) == (404, {"detail": "Проект не найден"})
    await db.rollback()
    row = await _row(db, lead_id)
    assert (row.stage_id, row.deal_items, row.commercial_model) == (stages["pilot"], [], None)
    assert await _status(db, out) == "preparation"


async def test_create_on_lead_lost_before_the_lock_is_refused(db, workspace, user):
    lead = await _lead(db, workspace, user)
    await db.refresh(lead)
    await db.commit()
    await _meanwhile(lead.id, deleted_at=datetime.now(timezone.utc))
    assert await call(db, user, "POST", f"/leads/{lead.id}/projects",
                      {"name": "Пилот", "move_to_pilot": False}) == (
        404, {"detail": "Lead not found"})


@pytest.mark.parametrize("end", ["won", "lost"])
async def test_closed_lead_refuses_every_action(db, workspace, user, pipeline, stages, end):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"])
    out = await _create(db, user, lead)
    lead.stage_id = stages[end]
    await db.flush()
    for action, body in [
        ("launch", {"started_on": str(msk_today()), "working_point_ids": []}),
        ("convert", SALE),
        ("decline", {"reason": "Нет бюджета", "close_lead": True}),
        ("decline", {"reason": "Нет бюджета", "close_lead": False}),
    ]:
        assert await _act(db, user, out, action, body) == (
            409, {"detail": "Лид закрыт. Сначала верните его в работу"}), action
    assert await _status(db, out) == "preparation"
    assert (await _row(db, lead.id)).stage_id == stages[end]


@pytest.mark.parametrize("action, body, event", [
    ("convert", {**SALE, "stage_id": "won"}, "won"),
    ("decline", {"reason": "Нет бюджета", "close_lead": True}, "lost"),
])
async def test_project_closed_by_stage_engine_is_logged_once(
    db, workspace, user, pipeline, stages, monkeypatch, action, body, event
):
    _close_with_lead(monkeypatch)
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"])
    out = await _create(db, user, lead)
    if "stage_id" in body:
        body = {**body, "stage_id": str(stages[body["stage_id"]])}
    status, out = await _act(db, user, out, action, body)
    assert (status, out["status"], out["lead_closed"]) == (200, event, True)
    assert out["lost_reason"] == body.get("reason")
    assert await _events(db, lead.id) == ["created", event]


async def test_automation_email_goes_after_commit(
    db, workspace, user, pipeline, stages, monkeypatch
):
    template = MessageTemplate(workspace_id=workspace.id, name="Договор", channel="email",
                               text="Готовим договор")
    db.add(template)
    await db.flush()
    db.add(Automation(workspace_id=workspace.id, name="Письмо о договоре",
                      trigger="stage_change", action_type="send_template",
                      action_config_json={"template_id": str(template.id)}))
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"], buyer=False,
                          email="client@example.com")
    out = await _create(db, user, lead)
    sent = []

    async def send(*, to, **_kw):
        async with _test_session_factory() as outside:  # видит только закоммиченное
            sent.append((to, await _status(outside, out)))
        return True

    monkeypatch.setattr(dispatch, "send_email", send)
    monkeypatch.setattr(dispatch, "get_session_factory", lambda: _test_session_factory)

    assert (await _act(db, user, out, "convert", SALE))[0] == 409  # проверка этапа
    assert sent == []
    status, _ = await _act(db, user, out, "convert",
                           {**SALE, "gate_skipped": True, "skip_reason": "Подпишет директор"})
    assert (status, sent) == (200, [("client@example.com", "won")])


# --- отказ ------------------------------------------------------------------


async def test_decline_keeps_or_closes_lead(db, workspace, user, pipeline, stages):
    async def decline(close_lead):
        lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"], buyer=False)
        out = await _create(db, user, lead)
        status, out = await _act(db, user, out, "decline",
                                 {"reason": " Нет бюджета ", "close_lead": close_lead})
        assert (status, out["status"], out["lost_reason"]) == (200, "lost", "Нет бюджета")
        assert (out["lead_closed"], out["finished_at"] is not None) == (close_lead, True)
        assert await _events(db, lead.id) == ["created", "lost"]
        repeat = await _act(db, user, out, "decline", {"reason": "Ещё", "close_lead": False})
        assert repeat == (409, {"detail": "Проект уже завершён"})
        row = await _row(db, lead.id)
        return row.stage_id, row.lost_reason

    assert await decline(False) == (stages["pilot"], None)
    assert await decline(True) == (stages["lost"], "Нет бюджета")


async def test_decline_empty_reason_422(db, workspace, user):
    out = await _create(db, user, await _lead(db, workspace, user))
    for reason in ("  ", "я" * 501):
        status, err = await _act(db, user, out, "decline", {"reason": reason, "close_lead": False})
        assert (status, type(err["detail"])) == (422, str)
    assert await _status(db, out) == "preparation"


async def test_decline_without_lost_stage_422(db, workspace, user, pipeline):
    lead = await _in_pipe(db, workspace, user, pipeline, pipeline[1].id)
    out = await _create(db, user, lead)
    status, err = await _act(db, user, out, "decline",
                             {"reason": "Нет бюджета", "close_lead": True})
    assert (status, err["detail"]) == (422, "В воронке нет этапа отказа, закрыть лид нельзя")
    await db.rollback()
    assert await _status(db, out) == "preparation"


# --- возврат ----------------------------------------------------------------


async def test_resume_continues_day_count(db, workspace, user):
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    today = msk_today()
    assert (await _act(db, user, out, "resume")) == (409, {"detail": "Проект уже в работе"})
    await _act(db, user, out, "launch",
               {"started_on": str(today - timedelta(days=29)), "working_point_ids": []})
    await _act(db, user, out, "decline", {"reason": "Пауза", "close_lead": False})
    await _set(db, out["id"], finished_at=datetime.now(timezone.utc) - timedelta(days=10))
    assert (await call(db, user, "GET", f"/projects/{out['id']}"))[1]["day"] == 20

    status, out = await _act(db, user, out, "resume")
    assert (status, out["status"], out["day"]) == (200, "running", 30)
    assert (out["finished_at"], out["lost_reason"], out["can_edit"]) == (None, None, True)
    assert await _events(db, lead.id) == ["created", "launched", "lost", "resumed"]


async def test_resume_of_never_launched_returns_to_preparation(
    db, workspace, user, pipeline, stages
):
    lead = await _in_pipe(db, workspace, user, pipeline, stages["pilot"])
    _, out = await _act(db, user, await _create(db, user, lead), "convert", SALE)
    status, out = await _act(db, user, out, "resume")
    assert (status, out["status"], out["day"]) == (200, "preparation", None)
    assert (await _row(db, lead.id)).stage_id == stages["contract"]  # этап лида не трогаем


async def test_resume_refused_when_other_open_or_lead_closed(
    db, workspace, user, pipeline, stages, monkeypatch
):
    closed = await _create(
        db, user, await _in_pipe(db, workspace, user, pipeline, stages["pilot"]))
    await _act(db, user, closed, "decline", {"reason": "Нет бюджета", "close_lead": True})
    assert await _act(db, user, closed, "resume") == (
        409, {"detail": "Лид закрыт. Сначала верните его в работу"})

    lead = await _lead(db, workspace, user)
    first = await _create(db, user, lead)
    await _act(db, user, first, "decline", {"reason": "Нет бюджета", "close_lead": False})
    await _create(db, user, lead)
    refused = (409, {"detail": "У лида уже есть незавершённый проект"})
    assert await _act(db, user, first, "resume") == refused

    async def not_seen_yet(*_args):
        return False

    # соседний запрос успел между проверкой и записью — отвечает индекс
    monkeypatch.setattr(services, "has_open_project", not_seen_yet)
    assert await _act(db, user, first, "resume") == refused
    assert await _status(db, first) == "lost"


# --- доступ -----------------------------------------------------------------


async def test_participant_403_stranger_404(db, workspace, user):
    helper, stranger = await _user(db, workspace), await _user(db, workspace)
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    await _join(db, lead, helper)
    for action, body in [
        ("launch", {"started_on": str(msk_today()), "working_point_ids": []}),
        ("convert", SALE),
        ("decline", {"reason": "Нет бюджета", "close_lead": False}),
        ("resume", None),
    ]:
        assert (await _act(db, helper, out, action, body))[0] == 403, action
        assert await _act(db, stranger, out, action, body) == (
            404, {"detail": "Проект не найден"}), action


async def test_project_of_archived_lead_is_frozen(db, workspace, user):
    lead = await _lead(db, workspace, user)
    out = await _create(db, user, lead)
    lead.archived_at = datetime.now(timezone.utc)
    await db.flush()
    status, err = await _act(db, user, out, "decline", {"reason": "Нет", "close_lead": False})
    assert (status, err["detail"]) == (409, "Лид в архиве")
