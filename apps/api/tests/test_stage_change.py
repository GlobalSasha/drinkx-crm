"""Tests for stage-transition rule engine (Sprint 1.2 Task 3, ADR-003/012)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from tests.conftest import POSTGRES_AVAILABLE


# --- Pure unit tests for set_won_lost_timestamps (no DB) — plan 006 ---
def test_reopen_clears_terminal_timestamps():
    import asyncio
    import types
    from app.automation.stage_change import set_won_lost_timestamps

    lead = types.SimpleNamespace(won_at="WAS", lost_at=None, lost_reason="x")
    ctx = types.SimpleNamespace(
        lead=lead, to_stage=types.SimpleNamespace(is_won=False, is_lost=False)
    )
    asyncio.run(set_won_lost_timestamps(ctx, None))
    assert lead.won_at is None and lead.lost_at is None and lead.lost_reason is None


def test_won_clears_lost():
    import asyncio
    import types
    from app.automation.stage_change import set_won_lost_timestamps

    lead = types.SimpleNamespace(won_at=None, lost_at="WAS", lost_reason="gone")
    ctx = types.SimpleNamespace(
        lead=lead, to_stage=types.SimpleNamespace(is_won=True, is_lost=False)
    )
    asyncio.run(set_won_lost_timestamps(ctx, None))
    assert lead.won_at is not None and lead.lost_at is None and lead.lost_reason is None


def test_lost_clears_won():
    import asyncio
    import types
    from app.automation.stage_change import set_won_lost_timestamps

    lead = types.SimpleNamespace(won_at="WAS", lost_at=None, lost_reason="x")
    ctx = types.SimpleNamespace(
        lead=lead, to_stage=types.SimpleNamespace(is_won=False, is_lost=True)
    )
    asyncio.run(set_won_lost_timestamps(ctx, None))
    assert lead.lost_at is not None and lead.won_at is None


skip_no_pg = pytest.mark.skipif(
    not POSTGRES_AVAILABLE,
    reason="Requires a running Postgres at postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_test",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _make_lead(db, workspace_id, **kwargs):
    """Create a Lead row directly via repo for test setup."""
    from app.leads import repositories as repo

    assignment_status = kwargs.pop("assignment_status", "assigned")
    assigned_to = kwargs.pop("assigned_to", None)

    payload = dict(company_name=f"Company {uuid.uuid4().hex[:6]}")
    payload.update(kwargs)
    return await repo.create_lead(
        db,
        workspace_id,
        payload,
        assigned_to=assigned_to,
        assignment_status=assignment_status,
    )


async def _make_stage(db, pipeline_id, *, position=0, name=None, is_won=False, is_lost=False):
    """Create a Stage row for test setup."""
    from app.pipelines.models import Stage

    s = Stage(
        pipeline_id=pipeline_id,
        name=name or f"Stage-pos{position}-{uuid.uuid4().hex[:4]}",
        position=position,
        color="#aabbcc",
        rot_days=7,
        is_won=is_won,
        is_lost=is_lost,
    )
    db.add(s)
    await db.flush()
    return s


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_move_to_first_stage(db, workspace, user, pipeline):
    """Lead with stage_id=NULL → moves to position-0 stage; stage_change activity logged."""
    from app.automation.stage_change import move_stage
    from app.activity.models import Activity
    from sqlalchemy import select

    p, _ = pipeline
    stage = await _make_stage(db, p.id, position=0, name="Первый этап")
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)
    assert lead.stage_id is None

    result = await move_stage(db, lead, stage, user.id)

    assert result.stage_id == stage.id

    activities = (await db.execute(
        select(Activity).where(Activity.lead_id == lead.id, Activity.type == "stage_change")
    )).scalars().all()
    assert len(activities) == 1


@skip_no_pg
async def test_move_creates_activity_with_payload(db, workspace, user, pipeline):
    """Activity payload contains from/to ids, names, position, gate_skipped."""
    from app.automation.stage_change import move_stage
    from app.activity.models import Activity
    from sqlalchemy import select

    p, from_s = pipeline
    to_s = await _make_stage(db, p.id, position=0, name="Target Stage")

    lead = await _make_lead(db, workspace.id, pipeline_id=p.id, stage_id=from_s.id)
    await move_stage(db, lead, to_s, user.id)

    activity = (await db.execute(
        select(Activity).where(Activity.lead_id == lead.id, Activity.type == "stage_change")
    )).scalar_one()

    payload = activity.payload_json
    assert payload["from_stage_id"] == str(from_s.id)
    assert payload["from_stage_name"] == from_s.name
    assert payload["to_stage_id"] == str(to_s.id)
    assert payload["to_stage_name"] == to_s.name
    assert payload["to_position"] == to_s.position
    assert payload["gate_skipped"] is False
    assert payload["skip_reason"] is None


@skip_no_pg
async def test_move_stage_wrong_pipeline_blocked(db, workspace, user, pipeline):
    """Target stage from different pipeline → StageTransitionBlocked with stage_wrong_pipeline (cannot skip)."""
    from app.automation.stage_change import move_stage, StageTransitionBlocked
    from app.pipelines.models import Pipeline

    p, _ = pipeline

    # Create a second pipeline
    p2 = Pipeline(workspace_id=workspace.id, name="Other Pipeline", type="sales", position=1)
    db.add(p2)
    await db.flush()
    other_stage = await _make_stage(db, p2.id, position=0, name="Other Stage")

    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    # Cannot skip pipeline mismatch
    with pytest.raises(StageTransitionBlocked) as exc_info:
        await move_stage(db, lead, other_stage, user.id, gate_skipped=True, skip_reason="force")

    violations = exc_info.value.violations
    assert len(violations) == 1
    assert violations[0].code == "stage_wrong_pipeline"


@pytest.mark.parametrize("flag", ["is_won", "is_lost"])
async def test_economic_buyer_gate_skips_terminal_stages(flag):
    """Terminal closes (Won / Lost) must never require an Economic Buyer,
    even though they sit at high positions (10 / 11). Pure unit test — the
    guard returns before touching the DB, so no Postgres needed. Regression
    for the prod 409 on «Закрыть как проигран» without a buyer contact."""
    from types import SimpleNamespace

    from app.automation.stage_change import check_economic_buyer_from_contract_stage

    to_stage = SimpleNamespace(position=11, is_won=False, is_lost=False)
    setattr(to_stage, flag, True)
    ctx = SimpleNamespace(to_stage=to_stage)

    violations = await check_economic_buyer_from_contract_stage(ctx, None)  # type: ignore[arg-type]
    assert violations == []


def _st(name, position, is_won=False, is_lost=False):
    from types import SimpleNamespace
    return SimpleNamespace(name=name, position=position, is_won=is_won, is_lost=is_lost)


def test_gate_starts_at_contract_stage_not_position_6():
    """Боевая воронка: на позиции 6 «Коммерческое предложение», договор — 8.
    Гейт обязан начинаться с договора, а не с шестой позиции."""
    from app.automation.stage_change import economic_buyer_gate_position

    stages = [
        _st("Не отвечает", 0), _st("Первый контакт", 1), _st("Квалификация", 2),
        _st("Встреча_презентация", 3),
        _st("Согласование условий сотрудничества", 4), _st("Пилотный проект", 5),
        _st("Коммерческое предложение", 6), _st("Думают", 7),
        _st("Договор_счет_оплата", 8), _st("Масштабирование_Тендер", 9),
        _st("Развитие аккаунта", 10),
        _st("Выиграно", 11, is_won=True), _st("Отказ", 12, is_lost=True),
    ]
    assert economic_buyer_gate_position(stages) == 8


def test_gate_falls_back_to_position_6_without_contract_stage():
    from app.automation.stage_change import economic_buyer_gate_position

    stages = [_st("Новые", 0), _st("В работе", 1), _st("Выиграно", 2, is_won=True)]
    assert economic_buyer_gate_position(stages) == 6


def test_gate_ignores_terminal_stage_named_dogovor():
    """«Договор подписан» как закрывающий этап — не начало гейта."""
    from app.automation.stage_change import economic_buyer_gate_position

    stages = [_st("Новые", 0), _st("Договор подписан", 3, is_won=True)]
    assert economic_buyer_gate_position(stages) == 6


@skip_no_pg
async def test_move_before_contract_stage_needs_no_economic_buyer(db, workspace, user, pipeline):
    """Позиция 6, но договор дальше — гейт не срабатывает."""
    from app.automation.stage_change import move_stage

    p, _ = pipeline
    kp = await _make_stage(db, p.id, position=6, name="Коммерческое предложение")
    await _make_stage(db, p.id, position=8, name="Договор_счет_оплата")
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    result = await move_stage(db, lead, kp, user.id)
    assert result.stage_id == kp.id


@skip_no_pg
async def test_move_to_contract_stage_without_economic_buyer_blocked(db, workspace, user, pipeline):
    from app.automation.stage_change import move_stage, StageTransitionBlocked

    p, _ = pipeline
    await _make_stage(db, p.id, position=6, name="Коммерческое предложение")
    contract = await _make_stage(db, p.id, position=8, name="Договор_счет_оплата")
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    with pytest.raises(StageTransitionBlocked) as exc_info:
        await move_stage(db, lead, contract, user.id)
    assert [v.code for v in exc_info.value.violations] == ["economic_buyer_required"]


@skip_no_pg
async def test_move_to_stage_6_without_economic_buyer_blocked(db, workspace, user, pipeline):
    """No contact with role_type=economic_buyer → blocked when moving to stage position>=6."""
    from app.automation.stage_change import move_stage, StageTransitionBlocked

    p, _ = pipeline
    stage6 = await _make_stage(db, p.id, position=6, name="Договор / пилот")
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    with pytest.raises(StageTransitionBlocked) as exc_info:
        await move_stage(db, lead, stage6, user.id)

    codes = [v.code for v in exc_info.value.violations]
    assert "economic_buyer_required" in codes


@skip_no_pg
async def test_move_to_stage_6_with_economic_buyer_allowed(db, workspace, user, pipeline):
    """Contact with role_type=economic_buyer exists → allowed to move to stage position>=6."""
    from app.automation.stage_change import move_stage
    from app.contacts.models import Contact

    p, _ = pipeline
    stage6 = await _make_stage(db, p.id, position=6, name="Договор / пилот")
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    contact = Contact(
        lead_id=lead.id, workspace_id=workspace.id, name="Ivan EB", role_type="economic_buyer"
    )
    db.add(contact)
    await db.flush()

    result = await move_stage(db, lead, stage6, user.id)
    assert result.stage_id == stage6.id


@skip_no_pg
async def test_move_to_stage_6_blocked_can_skip_with_reason(db, workspace, user, pipeline):
    """gate_skipped=True + skip_reason → succeeds even without economic buyer."""
    from app.automation.stage_change import move_stage

    p, _ = pipeline
    stage6 = await _make_stage(db, p.id, position=6, name="Договор / пилот")
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    result = await move_stage(db, lead, stage6, user.id, gate_skipped=True, skip_reason="forcing for demo")
    assert result.stage_id == stage6.id


@skip_no_pg
async def test_move_skip_without_reason_raises_value_error(db, workspace, user, pipeline):
    """gate_skipped=True + skip_reason=None → ValueError before any DB access."""
    from app.automation.stage_change import move_stage

    p, _ = pipeline
    stage = await _make_stage(db, p.id, position=6, name="Договор / пилот")
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    with pytest.raises(ValueError, match="skip_reason"):
        await move_stage(db, lead, stage, user.id, gate_skipped=True, skip_reason=None)


@skip_no_pg
async def test_move_to_won_stage_sets_won_at(db, workspace, user, pipeline):
    """Entering is_won=True stage → lead.won_at populated."""
    from app.automation.stage_change import move_stage

    p, _ = pipeline
    won_stage = await _make_stage(db, p.id, position=10, name="Закрыто (won)", is_won=True)
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)
    assert lead.won_at is None

    before = datetime.now(timezone.utc)
    result = await move_stage(db, lead, won_stage, user.id)

    assert result.won_at is not None
    assert result.won_at >= before
    assert result.lost_at is None


@skip_no_pg
async def test_move_to_lost_stage_sets_lost_at_and_reason(db, workspace, user, pipeline):
    """Service param lost_reason is persisted; lead.lost_at set on lost stage."""
    from app.leads import services

    p, _ = pipeline
    lost_stage = await _make_stage(db, p.id, position=11, name="Закрыто (lost)", is_lost=True)
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)
    assert lead.lost_at is None

    before = datetime.now(timezone.utc)
    result = await services.move_lead_stage(
        db,
        workspace.id,
        user.id,
        lead.id,
        lost_stage.id,
        lost_reason="Ушли к конкурентам",
    )

    assert result.lost_at is not None
    assert result.lost_at >= before
    assert result.lost_reason == "Ушли к конкурентам"
    assert result.won_at is None


@skip_no_pg
async def test_move_to_lost_without_reason_is_rejected(db, workspace, user, pipeline):
    """Closing a deal as lost requires a non-empty reason (plan 007)."""
    from app.leads import services

    p, _ = pipeline
    lost_stage = await _make_stage(db, p.id, position=12, name="Закрыто (lost) 2", is_lost=True)
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id)

    with pytest.raises(ValueError, match="lost_reason"):
        await services.move_lead_stage(
            db, workspace.id, user.id, lead.id, lost_stage.id, lost_reason=None,
        )


@skip_no_pg
async def test_archived_lead_cannot_move(db, workspace, user, pipeline):
    """lead.archived_at set → StageTransitionInvalid raised."""
    from app.automation.stage_change import move_stage, StageTransitionInvalid

    p, stage = pipeline
    lead = await _make_lead(db, workspace.id, pipeline_id=p.id,
                             archived_at=datetime.now(timezone.utc))

    with pytest.raises(StageTransitionInvalid, match="archived"):
        await move_stage(db, lead, stage, user.id)
