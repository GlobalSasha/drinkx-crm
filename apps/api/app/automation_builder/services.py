"""Automation Builder domain services — Sprint 2.5 G1, multi-step Sprint 2.7 G2.

Three concerns:
  1. CRUD on automations (validate trigger/action enums + steps, scope to workspace).
  2. `evaluate_trigger(trigger_type, ctx)` — fan-out from existing hot
     paths (stage_change post-action, form lead-factory after-create,
     inbox processor after-attach). Workspace-scoped, condition-aware,
     append-only run history. Multi-step automations fire step 0
     synchronously and queue steps 1+ as `automation_step_runs` rows
     for the beat scheduler.
  3. Action handlers — `send_template_action` / `create_task_action` /
     `move_stage_action`. v1 keeps the side-effects fail-soft so a
     misconfigured automation can't break the parent transaction.

Caller commits unless documented otherwise. The trigger-fan-out path
calls `safe_evaluate_trigger()` which swallows exceptions — the
parent stage_change / form-create / inbox-attach must never roll back
because of an automation problem.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import structlog
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import Activity
from app.automation_builder import repositories as repo
from app.automation_builder.condition import evaluate as evaluate_condition
from app.automation_builder.models import (
    VALID_ACTIONS,
    VALID_STEP_TYPES,
    VALID_TRIGGERS,
    Automation,
    AutomationRun,
    AutomationStepRun,
)
from app.automation_builder.render import render_template_text
from app.common.ssrf import is_safe_fetch_url
from app.config import get_settings
from app.email.sender import EmailSendError
from app.leads.models import Lead

log = structlog.get_logger()


# ---------------------------------------------------------------------------
# Cascade-cycle guard (audit B4)
#
# `evaluate_trigger` is the single chokepoint every automation fan-out
# passes through, including the re-entrant path:
#   stage_change.move_stage() -> fan_out_automation_builder
#     -> safe_evaluate_trigger -> evaluate_trigger
#       -> _move_stage_action -> stage_change.move_stage() (again)
# Two automations forming a cycle (A moves -> fires B, B moves -> fires A)
# would recurse unboundedly. We track the current cascade depth in a
# ContextVar (mirrors the contextvar pattern in dispatch.py) and refuse
# to fan out past `_MAX_CASCADE_DEPTH`. asyncio propagates the contextvar
# through the nested awaits, so the depth is per-logical-cascade.
# ---------------------------------------------------------------------------

_MAX_CASCADE_DEPTH = 5

_cascade_depth: ContextVar[int] = ContextVar(
    "_automation_cascade_depth", default=0
)


# ---------------------------------------------------------------------------
# Step retry — bounded backoff for transient failures (plan 015)
#
# `execute_due_step_runs` used to mark any exception `failed` with no
# re-attempt. That kills the whole chain on a one-off SMTP hiccup or DB
# deadlock. We now classify the exception: transient errors get
# re-queued (status stays `pending`, `attempt_count` bumps, `scheduled_at`
# pushed out by a fixed backoff) up to `_MAX_STEP_ATTEMPTS`; everything
# else — and anything past the cap — is terminal and marked `failed`
# exactly as before.
#
# Idempotency note (plan 015 STOP condition): a step is only ever
# retried when the SAVEPOINT wrapping `_dispatch_step` rolled back
# (the `except` branch below runs after the nested transaction failed
# and unwound). Nothing the handler staged — the Activity row, the
# queued `PendingDispatch` — survives that rollback, so re-running the
# same step from scratch cannot double-fire a side effect. The one
# handler with a non-transactional side effect, `_move_stage_action`,
# is additionally guarded by its own `lead.stage_id == target.id`
# early-return, so a retry that lands after a prior *successful*
# dispatch (this shouldn't happen — success does not retry — but kept
# as defense in depth) is still a no-op instead of a duplicate move.
# ---------------------------------------------------------------------------

_MAX_STEP_ATTEMPTS = 3

# Fixed backoff — the beat scheduler only ticks every 5 minutes anyway
# (see `docs/brain/00_CURRENT_STATE.md`), so a short bounded delay is
# enough to ride out a one-tick blip without adding a full exponential
# schedule for a v1 recovery mechanism.
_STEP_RETRY_BACKOFF_MINUTES = 5


def _is_transient_step_error(exc: Exception) -> bool:
    """True for errors worth a bounded retry: SMTP send failures and
    DB operational hiccups (deadlock, connection drop, statement
    timeout). Everything else — missing template, bad config, a hard
    stage-transition gate — is a configuration/data problem a retry
    can't fix, so it stays terminal."""
    return isinstance(exc, (EmailSendError, OperationalError))


# ---------------------------------------------------------------------------
# Custom exceptions — router maps to HTTP
# ---------------------------------------------------------------------------

class AutomationNotFound(Exception):
    """404 — wrong id, or cross-workspace lookup."""


class InvalidTrigger(Exception):
    """400 — `trigger` not in VALID_TRIGGERS."""


class InvalidAction(Exception):
    """400 — `action_type` not in VALID_ACTIONS."""


class InvalidActionConfig(Exception):
    """400 — action_config_json missing required keys for the chosen
    action_type. Each handler documents its required keys."""


class InvalidSteps(Exception):
    """400 — `steps_json` malformed (unknown type, bad config, or
    a delay outside the 0 < hours <= 720 window)."""


class UnsupportedTemplateChannel(Exception):
    """400 — a `send_template` action/step references a template whose
    channel (tg / sms) has no real dispatch path yet (plan 016). Raised
    at rule create/update time so the misconfiguration is caught at
    authoring, before it can silently no-op at fire time."""


class RunNotFound(Exception):
    """404 — wrong run id, or cross-workspace lookup (plan 015)."""


class LeadNotFound(Exception):
    """404 — `lead_id` doesn't exist in the workspace (plan 015 test_fire)."""


class TemplateChannelNotImplemented(Exception):
    """Not a failure — raised by `_send_template_action` when the
    resolved template's channel has no real dispatch path yet (tg /
    sms, plan 016). Callers catch this SEPARATELY from `Exception` and
    record the step/run as `skipped` (with `str(exc)` as the reason,
    e.g. `channel_not_implemented:tg`) instead of `failed`, and — unlike
    a real failure — do NOT halt the rest of the chain."""


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

def _validate_action_config(action_type: str, config: dict | None) -> None:
    """Hard-fail the create/update if action_config_json is incomplete
    for the chosen action_type. Surfaces as 400 instead of letting a
    half-configured row sit in the DB and silently fail every fire."""
    config = config or {}
    if action_type == "send_template":
        if not config.get("template_id"):
            raise InvalidActionConfig("send_template requires template_id")
    elif action_type == "create_task":
        if not config.get("title"):
            raise InvalidActionConfig("create_task requires title")
        # due_in_hours optional — defaults to 24 in the handler.
    elif action_type == "move_stage":
        if not config.get("target_stage_id"):
            raise InvalidActionConfig("move_stage requires target_stage_id")
    elif action_type == "http_request":
        if not config.get("url"):
            raise InvalidActionConfig("http_request requires url")
        method = str(config.get("method") or "POST").upper()
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            raise InvalidActionConfig(
                f"http_request method not supported: {method}"
            )


# ---------------------------------------------------------------------------
# Multi-step helpers — Sprint 2.7 G2
# ---------------------------------------------------------------------------

# A delay can be at most 30 days. Beyond that, schedule a calendar
# event manually — keeps the queue from growing unboundedly with
# typo'd 8760-hour delays.
_DELAY_HOURS_MAX = 720


def _validate_steps(steps: list[dict] | None) -> None:
    """Hard-fail if `steps_json` is malformed:
      - unknown `type` (must be in VALID_STEP_TYPES)
      - missing/invalid `config` for action steps
      - delay_hours outside (0, 720]
      - empty list / first step is delay_hours (a chain that opens
        with a wait has no anchor — the trigger event IS the anchor,
        and the user can always add a delay step before another
        action; we just disallow leading-delay-only chains).
    """
    if steps is None:
        return
    if not isinstance(steps, list):
        raise InvalidSteps("steps_json must be a list")
    if len(steps) == 0:
        # Treat empty list same as null — caller may rely on this.
        return
    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            raise InvalidSteps(f"step {idx}: must be an object")
        step_type = step.get("type")
        config = step.get("config") or {}
        if step_type not in VALID_STEP_TYPES:
            raise InvalidSteps(f"step {idx}: unknown type {step_type!r}")
        if step_type == "delay_hours":
            try:
                hours = int(config.get("hours") or 0)
            except (TypeError, ValueError):
                raise InvalidSteps(f"step {idx}: hours must be int") from None
            if hours <= 0 or hours > _DELAY_HOURS_MAX:
                raise InvalidSteps(
                    f"step {idx}: hours must be in (0, {_DELAY_HOURS_MAX}]"
                )
        else:
            # Action step — re-use the existing per-action-type guard.
            _validate_action_config(step_type, config)


async def _validate_send_template_channels(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    action_type: str | None,
    action_config_json: dict | None,
    steps: list[dict] | None,
) -> None:
    """Reject at create/update time (plan 016) if a `send_template`
    action/step references a template whose channel has no real
    dispatch path yet (tg / sms). Needs a DB fetch (channel lives on
    `MessageTemplate`, not in `action_config_json`), so this is async
    and separate from the pure-shape `_validate_*` checks above.

    Silently no-ops for a `template_id` that doesn't parse as a UUID
    or doesn't resolve — `_validate_action_config` (missing key) or the
    runtime dispatch path (not-found) already surfaces those problems;
    this check only adds the channel gate on top of an otherwise-valid
    reference.
    """
    from sqlalchemy import select

    from app.template.models import MessageTemplate

    template_ids: set[str] = set()
    if action_type == "send_template" and action_config_json:
        tid = action_config_json.get("template_id")
        if tid:
            template_ids.add(str(tid))
    for step in steps or []:
        if step.get("type") == "send_template":
            tid = (step.get("config") or {}).get("template_id")
            if tid:
                template_ids.add(str(tid))

    for tid in template_ids:
        try:
            template_uuid = uuid.UUID(tid)
        except (TypeError, ValueError):
            continue
        res = await db.execute(
            select(MessageTemplate).where(
                MessageTemplate.id == template_uuid,
                MessageTemplate.workspace_id == workspace_id,
            )
        )
        template = res.scalar_one_or_none()
        if template is not None and template.channel != "email":
            raise UnsupportedTemplateChannel(
                f"channel not yet supported for automations: {template.channel}"
            )


def _has_steps(automation: Automation) -> bool:
    """A multi-step automation is one with a non-empty steps_json."""
    steps = automation.steps_json
    return bool(steps) and isinstance(steps, list) and len(steps) > 0


def _legacy_step_from_action(automation: Automation) -> dict:
    """For old single-action rows, treat them as a 1-element chain."""
    return {
        "type": automation.action_type,
        "config": dict(automation.action_config_json or {}),
    }


def _resolved_chain(automation: Automation) -> list[dict]:
    """Return the chain to fire — `steps_json` if present, otherwise
    the legacy single-action wrapped as a 1-element list. Always
    returns a non-empty list."""
    if _has_steps(automation):
        return list(automation.steps_json or [])
    return [_legacy_step_from_action(automation)]


def _compute_schedule_offsets(steps: list[dict]) -> list[int]:
    """Map each step's index to a cumulative delay in hours from t=0.
    Step 0 is always 0; step N's offset = sum of `delay_hours` steps
    strictly before N in the chain. The delay step itself contributes
    its hours to subsequent steps but doesn't get a wall-clock slot
    of its own (it has no side-effect to fire — it's just a gate).

    Example: [send_template, delay 2h, create_task, delay 24h, send_template]
      → offsets = [0, 2, 2, 26, 26]
    """
    offsets: list[int] = []
    cumulative = 0
    for step in steps:
        offsets.append(cumulative)
        if step.get("type") == "delay_hours":
            try:
                cumulative += int(step.get("config", {}).get("hours") or 0)
            except (TypeError, ValueError):
                # Validation should catch this earlier; defensive.
                pass
    return offsets


async def list_automations(
    db: AsyncSession, *, workspace_id: uuid.UUID
) -> list[Automation]:
    return await repo.list_for_workspace(db, workspace_id=workspace_id)


async def create_automation(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    created_by: uuid.UUID | None,
    name: str,
    trigger: str,
    trigger_config_json: dict | None,
    condition_json: dict | None,
    action_type: str,
    action_config_json: dict,
    steps_json: list[dict] | None = None,
    is_active: bool = True,
) -> Automation:
    if trigger not in VALID_TRIGGERS:
        raise InvalidTrigger(trigger)
    if action_type not in VALID_ACTIONS:
        raise InvalidAction(action_type)
    _validate_action_config(action_type, action_config_json)
    _validate_steps(steps_json)
    await _validate_send_template_channels(
        db,
        workspace_id=workspace_id,
        action_type=action_type,
        action_config_json=action_config_json,
        steps=steps_json,
    )

    return await repo.create(
        db,
        workspace_id=workspace_id,
        created_by=created_by,
        name=name.strip(),
        trigger=trigger,
        trigger_config_json=trigger_config_json,
        condition_json=condition_json,
        action_type=action_type,
        action_config_json=action_config_json or {},
        steps_json=steps_json if steps_json else None,
        is_active=is_active,
    )


async def update_automation(
    db: AsyncSession,
    *,
    automation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    name: str | None = None,
    trigger: str | None = None,
    trigger_config_json: dict | None = None,
    trigger_config_set: bool = False,
    condition_json: dict | None = None,
    condition_set: bool = False,
    action_type: str | None = None,
    action_config_json: dict | None = None,
    steps_json: list[dict] | None = None,
    steps_set: bool = False,
    is_active: bool | None = None,
) -> Automation:
    if trigger is not None and trigger not in VALID_TRIGGERS:
        raise InvalidTrigger(trigger)
    if action_type is not None and action_type not in VALID_ACTIONS:
        raise InvalidAction(action_type)

    automation = await repo.get_by_id(
        db, automation_id=automation_id, workspace_id=workspace_id
    )
    if automation is None:
        raise AutomationNotFound(str(automation_id))

    # Resolve the post-update action_type + config to validate the
    # combination — accepting only one of them while leaving the other
    # at its old value would let an inconsistent pair slip through.
    target_action = action_type or automation.action_type
    target_config = (
        action_config_json
        if action_config_json is not None
        else automation.action_config_json
    )
    if action_type is not None or action_config_json is not None:
        _validate_action_config(target_action, target_config)

    if steps_set:
        # Empty list normalises to None — keeps the «is multi-step»
        # check (truthy on non-empty list) consistent in the runtime.
        normalised = steps_json if steps_json else None
        _validate_steps(normalised)
        steps_json = normalised

    target_steps = steps_json if steps_set else automation.steps_json
    if (
        action_type is not None
        or action_config_json is not None
        or steps_set
    ):
        await _validate_send_template_channels(
            db,
            workspace_id=workspace_id,
            action_type=target_action,
            action_config_json=target_config,
            steps=target_steps,
        )

    return await repo.update(
        db,
        automation=automation,
        name=name.strip() if name is not None else None,
        trigger=trigger,
        trigger_config_json=trigger_config_json,
        trigger_config_set=trigger_config_set,
        condition_json=condition_json,
        condition_set=condition_set,
        action_type=action_type,
        action_config_json=action_config_json,
        steps_json=steps_json,
        steps_set=steps_set,
        is_active=is_active,
    )


async def delete_automation(
    db: AsyncSession,
    *,
    automation_id: uuid.UUID,
    workspace_id: uuid.UUID,
) -> None:
    automation = await repo.get_by_id(
        db, automation_id=automation_id, workspace_id=workspace_id
    )
    if automation is None:
        raise AutomationNotFound(str(automation_id))
    await repo.delete(db, automation=automation)


async def list_runs(
    db: AsyncSession,
    *,
    automation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    limit: int = 50,
) -> list[AutomationRun]:
    # Defends against id-guessing — runs are joined to the automation
    # which IS workspace-scoped.
    return await repo.list_runs_for_automation(
        db,
        automation_id=automation_id,
        workspace_id=workspace_id,
        limit=limit,
    )


# ---------------------------------------------------------------------------
# Trigger fan-out
# ---------------------------------------------------------------------------

def _trigger_config_matches(
    automation: Automation, payload: dict[str, Any]
) -> bool:
    """Per-trigger filter check — narrows the candidate set before the
    `condition_json` evaluator runs against the lead. Empty
    trigger_config_json = «match all» for that trigger."""
    config = automation.trigger_config_json or {}

    if automation.trigger == "stage_change":
        # Filter: only fire when the lead moves INTO a specific stage.
        target = config.get("to_stage_id")
        if target is None:
            return True
        return str(payload.get("to_stage_id")) == str(target)

    if automation.trigger == "form_submission":
        target = config.get("form_id")
        if target is None:
            return True
        return str(payload.get("form_id")) == str(target)

    # inbox_match has no extra filter in v1.
    return True


async def evaluate_trigger(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    trigger: str,
    lead: Lead,
    payload: dict[str, Any] | None = None,
) -> list[AutomationRun]:
    """Top-level fan-out. For each active automation that matches the
    trigger + per-trigger filter + condition_json, dispatch step 0 and
    schedule steps 1+ (multi-step) or just dispatch the single action
    (legacy). Returns the parent run rows for ops/visibility.

    Caller is responsible for committing the parent transaction. This
    function only stages rows on the session — it never commits.

    Failure isolation: each automation runs in its own SAVEPOINT. A
    failure in step 0 does NOT abort the rest of the fan-out or the
    parent transaction; subsequent steps stay unscheduled. A failure
    in step N (N>0) is owned by the beat scheduler — it doesn't roll
    back step 0's effect.
    """
    # Imports kept lazy — `dispatch.py` imports back into this
    # module's neighbours (Activity, send_email), so dragging them at
    # module import time would create a circular hazard with
    # `_send_template_action`'s own lazy import.
    from app.automation_builder.dispatch import (
        current_pending_length,
        truncate_pending_to,
    )

    # Cascade-cycle guard (audit B4). evaluate_trigger re-enters itself
    # via _move_stage_action -> stage_change.move_stage() ->
    # fan_out_automation_builder. Refuse to recurse past the cap so two
    # automations forming a cycle can't loop forever. Degrade safely:
    # stop fanning out and return [] — never raise (the parent move must
    # survive; safe_evaluate_trigger swallows anyway, but returning []
    # keeps the run history clean).
    depth = _cascade_depth.get()
    if depth >= _MAX_CASCADE_DEPTH:
        log.warning(
            "automation.evaluate_trigger.cascade_depth_exceeded",
            trigger=trigger,
            depth=depth,
            max_depth=_MAX_CASCADE_DEPTH,
            workspace_id=str(workspace_id),
            lead_id=str(lead.id),
        )
        return []
    depth_token = _cascade_depth.set(depth + 1)
    try:
        return await _evaluate_trigger_inner(
            db,
            workspace_id=workspace_id,
            trigger=trigger,
            lead=lead,
            payload=payload,
        )
    finally:
        _cascade_depth.reset(depth_token)


async def _evaluate_trigger_inner(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    trigger: str,
    lead: Lead,
    payload: dict[str, Any] | None = None,
) -> list[AutomationRun]:
    """Body of evaluate_trigger, run inside the cascade-depth guard."""
    from app.automation_builder.dispatch import (
        current_pending_length,
        truncate_pending_to,
    )

    if trigger not in VALID_TRIGGERS:
        log.warning("automation.evaluate.unknown_trigger", trigger=trigger)
        return []

    automations = await repo.list_active_for_trigger(
        db, workspace_id=workspace_id, trigger=trigger
    )
    payload = payload or {}
    runs: list[AutomationRun] = []
    now = datetime.now(tz=timezone.utc)

    for automation in automations:
        if not _trigger_config_matches(automation, payload):
            continue

        try:
            condition_ok = evaluate_condition(
                automation.condition_json, lead
            )
        except Exception as exc:
            run = await repo.create_run(
                db,
                automation_id=automation.id,
                lead_id=lead.id,
                status="failed",
                error=f"condition_eval: {exc}"[:500],
            )
            runs.append(run)
            continue

        if not condition_ok:
            run = await repo.create_run(
                db,
                automation_id=automation.id,
                lead_id=lead.id,
                status="skipped",
                error="condition_not_met",
            )
            runs.append(run)
            continue

        chain = _resolved_chain(automation)
        offsets = _compute_schedule_offsets(chain)
        # Step 0 is the synchronous fire; if it's a delay the chain
        # opens with nothing to dispatch — `_validate_steps` should
        # have refused this, but guard defensively at the runtime
        # boundary too.
        step0 = chain[0]
        is_step0_delay = step0.get("type") == "delay_hours"
        # Plan 021: an `http_request` step makes a live outbound network call.
        # It must NOT run inside the trigger's transaction — it would fire the
        # webhook before the parent commits (delivering an event for a lead
        # state that may roll back) and block the user request for up to the
        # HTTP timeout. Defer it to the beat scheduler (like steps 1+), even
        # when authored as step 0, so the call happens post-commit.
        is_step0_http = step0.get("type") == "http_request"

        # Sprint 2.6 G1 stability fix #2 — wrap each per-automation
        # step 0 in a SAVEPOINT. A SQLAlchemy error inside one
        # handler used to poison the parent session, leaving the
        # caller's `session.commit()` to silently roll back. With
        # `begin_nested()`, the exception unwinds to the savepoint
        # and the parent session stays clean.
        #
        # The pending-dispatch queue is appended to inside the
        # action; if the savepoint rolls back, the Activity row is
        # gone but the queue entry would still be there → drainer
        # would update a missing row. We snapshot the queue length
        # before and truncate on rollback so the queue stays in
        # lockstep with the savepoint outcome.
        pre_pending_len = current_pending_length()
        step0_failed_error: str | None = None
        step0_skipped_reason: str | None = None
        try:
            async with db.begin_nested():
                if is_step0_delay or is_step0_http:
                    # delay_hours: leading delay is a no-op gate.
                    # http_request (plan 021): deferred to the scheduler
                    # below — never fire its network call in-transaction.
                    pass
                else:
                    await _dispatch_step(
                        db, automation=automation, lead=lead, step=step0
                    )
        except TemplateChannelNotImplemented as exc:
            # Not a failure (plan 016) — record the step as `skipped`
            # and let the rest of the chain proceed normally.
            truncate_pending_to(pre_pending_len)
            step0_skipped_reason = str(exc)[:500]
            log.info(
                "automation.action.skipped",
                automation_id=str(automation.id),
                reason=step0_skipped_reason,
            )
        except Exception as exc:
            truncate_pending_to(pre_pending_len)
            step0_failed_error = str(exc)[:500]
            log.warning(
                "automation.action.failed",
                automation_id=str(automation.id),
                error=str(exc)[:200],
            )

        # Parent run row — single source of truth for the fan-out
        # outcome. Multi-step rows that scheduled later steps still
        # land as `status='success'` here; per-step status lives on
        # AutomationStepRun. A skipped step 0 is not a failure — the
        # chain continues, so the run stays 'success'.
        run_status = "failed" if step0_failed_error else "success"
        run = await repo.create_run(
            db,
            automation_id=automation.id,
            lead_id=lead.id,
            status=run_status,
            error=step0_failed_error,
        )
        runs.append(run)

        # Per-step audit row for step 0 — always written so the
        # RunsDrawer per-step grid is populated even for legacy
        # single-action automations.
        if is_step0_http:
            # Plan 021: step 0 http_request was NOT dispatched inline. Record
            # it as a pending step row (executed_at=None) so the beat scheduler
            # fires it post-commit, outside the trigger transaction. It can't
            # have failed/skipped here since no dispatch ran.
            await repo.create_step_run(
                db,
                automation_run_id=run.id,
                lead_id=lead.id,
                step_index=0,
                step_json=step0,
                scheduled_at=now,
                executed_at=None,
                status="pending",
                error=None,
            )
        else:
            step0_status = (
                "failed" if step0_failed_error
                else "skipped" if step0_skipped_reason
                else "success"
            )
            await repo.create_step_run(
                db,
                automation_run_id=run.id,
                lead_id=lead.id,
                step_index=0,
                step_json=step0,
                scheduled_at=now,
                executed_at=now,
                status=step0_status,
                error=step0_failed_error or step0_skipped_reason,
            )

            if step0_failed_error:
                # Chain stops on step 0 failure. Steps 1+ stay
                # unscheduled — operator must rerun manually.
                continue

        # Schedule steps 1+ for the beat scheduler to pick up. Skip
        # delay_hours steps themselves — they have no side-effect to
        # fire; they're just gates that pushed subsequent steps'
        # offsets forward. Their effect is already baked into
        # `offsets[i]` for any non-delay step that comes after.
        for idx in range(1, len(chain)):
            step = chain[idx]
            if step.get("type") == "delay_hours":
                continue
            scheduled_at = now + timedelta(hours=offsets[idx])
            await repo.create_step_run(
                db,
                automation_run_id=run.id,
                lead_id=lead.id,
                step_index=idx,
                step_json=step,
                scheduled_at=scheduled_at,
                executed_at=None,
                status="pending",
                error=None,
            )

    return runs


async def safe_evaluate_trigger(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    trigger: str,
    lead: Lead,
    payload: dict[str, Any] | None = None,
) -> None:
    """Best-effort wrapper for the trigger hot paths
    (stage_change post-action / forms.create after-lead /
    inbox.processor after-attach). Swallows all exceptions — the
    parent transaction must never roll back because of an automation
    problem. Failures are logged via structlog only."""
    try:
        await evaluate_trigger(
            db,
            workspace_id=workspace_id,
            trigger=trigger,
            lead=lead,
            payload=payload,
        )
    except Exception as exc:
        log.warning(
            "automation.evaluate_trigger.swallowed",
            trigger=trigger,
            workspace_id=str(workspace_id),
            error=str(exc)[:200],
        )
        from app.common.sentry_capture import capture
        capture(
            exc,
            fingerprint=["automation-evaluate-trigger", trigger],
            tags={"site": "automation.evaluate_trigger", "trigger": trigger},
            extra={"workspace_id": str(workspace_id), "lead_id": str(lead.id)},
        )


# ---------------------------------------------------------------------------
# Action handlers
# ---------------------------------------------------------------------------

async def _dispatch_step(
    db: AsyncSession,
    *,
    automation: Automation | None,
    lead: Lead,
    step: dict,
) -> None:
    """Pick + run the step handler. Each handler stages rows on the
    session; caller commits.

    Sprint 2.7 G2: replaces the old `_dispatch_action(automation, lead)`
    shape. The new signature also accepts `automation=None` so the
    beat scheduler can fire step N>0 even after the parent automation
    was deleted — `step_json` is a frozen snapshot, that's enough.
    `automation_id` for audit comes from the AutomationRun row instead.

    `delay_hours` is a no-op at dispatch time — its hours have already
    been added to subsequent steps' `scheduled_at` in
    `_compute_schedule_offsets`. The scheduler shouldn't even queue
    a row for it (defensive guard here in case it somehow does).
    """
    step_type = step.get("type")
    config = step.get("config") or {}

    # automation_id is needed only for audit on the resulting
    # Activity row. Frozen-step dispatch from the scheduler reads it
    # from the parent run; sync step 0 reads it from `automation`.
    automation_id_str = (
        str(automation.id) if automation is not None else step.get("_automation_id", "")
    )

    if step_type == "send_template":
        await _send_template_action(
            db,
            lead=lead,
            config=config,
            automation_id_str=automation_id_str,
        )
    elif step_type == "create_task":
        await _create_task_action(
            db,
            lead=lead,
            config=config,
            automation_id_str=automation_id_str,
        )
    elif step_type == "move_stage":
        await _move_stage_action(
            db,
            lead=lead,
            config=config,
            automation_id_str=automation_id_str,
        )
    elif step_type == "http_request":
        await _http_request_action(
            db,
            lead=lead,
            config=config,
            automation_id_str=automation_id_str,
            idempotency_key=step.get("_idempotency_key", ""),
        )
    elif step_type == "delay_hours":
        # Pure gate — handled by `_compute_schedule_offsets`; no work here.
        return
    else:
        # Defensive — `_validate_steps` should prevent this.
        raise ValueError(f"unknown step type: {step_type!r}")


async def _send_template_action(
    db: AsyncSession,
    *,
    lead: Lead,
    config: dict,
    automation_id_str: str,
) -> None:
    """Render the configured template against the lead and stage the
    Activity row that records what happened.

    Sprint 2.6 G1 stability fix: this handler NEVER calls SMTP inside
    the parent transaction. For the `email` channel it stages the
    Activity with `delivery_status='pending'` and queues a
    `PendingDispatch` on the contextvar set up by the call site. The
    call site flushes the queue AFTER `session.commit()` via
    `app.automation_builder.dispatch.flush_pending_email_dispatches`.

    Resulting `payload_json.delivery_status` values (set on the
    Activity by either this handler or the post-commit drainer):
      - `pending`            → email queued, awaiting dispatch (set
                               here; flipped by the drainer)
      - `sent`               → drainer's send_email returned True
      - `stub`               → drainer's send_email returned False
                               (SMTP_HOST empty)
      - `failed`             → drainer caught EmailSendError; the
                               drainer never re-raises so the parent
                               commit was already final by then
      - `skipped_no_email`   → set here for empty/whitespace
                               `lead.email` — no dispatch queued

    tg / sms channels have no real dispatch path yet (plan 016): this
    raises `TemplateChannelNotImplemented` instead of writing a sticky
    `pending` Activity that would read as "sent" but never actually
    dispatch. No Activity is written for that branch — the step/run
    is recorded as `skipped` (see the three call sites) instead, which
    is the honest state until a provider is wired.

    Activity stays `type="comment"` across the email branches — no new
    ActivityType enum value. The frontend chip-renderer reads
    `payload_json.delivery_status`.
    """
    from sqlalchemy import select

    from app.automation_builder.dispatch import (
        PendingDispatch,
        append_pending_dispatch,
    )
    from app.template.models import MessageTemplate

    template_id = config.get("template_id")
    if not template_id:
        raise ValueError("send_template missing template_id")

    res = await db.execute(
        select(MessageTemplate).where(
            MessageTemplate.id == uuid.UUID(str(template_id)),
            MessageTemplate.workspace_id == lead.workspace_id,
        )
    )
    template = res.scalar_one_or_none()
    if template is None:
        raise ValueError(f"template {template_id} not found in workspace")

    rendered = render_template_text(template.text, lead)

    # Common payload — extended below per channel + dispatch outcome.
    payload: dict = {
        "text": rendered[:5000],
        "source": "automation",
        "automation_id": automation_id_str,
        "template_id": str(template.id),
        "template_name": template.name,
        "channel": template.channel,
    }

    if template.channel == "email":
        # Strip whitespace before checking truthiness — a trailing
        # space in the lead's email column would otherwise pass
        # `not lead.email` and bounce in aiosmtplib's header parser.
        # Sprint 2.6 G1 stability fix #3.
        recipient = (lead.email or "").strip() if lead.email else ""

        if not recipient:
            # No usable recipient — record the skip but don't treat
            # as failure (the parent run row stays 'success'). Admin
            # sees the row in the lead's feed and knows the
            # automation fired but bounced for lack of an address.
            payload["delivery_status"] = "skipped_no_email"
            payload["outbound_pending"] = False
            log.warning(
                "automation.send_template.skipped_no_email",
                automation_id=automation_id_str,
                lead_id=str(lead.id),
            )
            db.add(
                Activity(
                    lead_id=lead.id,
                    user_id=None,
                    type="comment",
                    payload_json=payload,
                )
            )
            return

        # Subject: MessageTemplate has no `subject` column in v1 —
        # admins type a single name. Use it as the email subject;
        # the template body is the rendered plain-text content.
        subject = template.name

        # Stage the Activity with a pending status FIRST. `await
        # db.flush()` claims an `id` we can hand to the post-commit
        # drainer. No SMTP call here — the drainer does that after
        # the parent transaction commits.
        payload["delivery_status"] = "pending"
        payload["outbound_pending"] = True
        activity = Activity(
            lead_id=lead.id,
            user_id=None,
            type="comment",
            payload_json=payload,
        )
        db.add(activity)
        await db.flush()

        # Queue post-commit dispatch. The contextvar list is owned by
        # the call site's `collect_pending_email_dispatches()` block.
        # If no collector is in scope (defensive — should not happen
        # with the 3 wired call sites in this sprint), the helper
        # logs a warning; the Activity stays pending and a future
        # cleanup job (Sprint 2.7+) can pick it up.
        append_pending_dispatch(
            PendingDispatch(
                activity_id=activity.id,
                to=recipient,
                subject=subject,
                body=rendered,
                automation_id=uuid.UUID(automation_id_str) if automation_id_str else uuid.uuid4(),
                template_id=template.id,
            )
        )
        return

    # Non-email channels (tg / sms) — no real dispatch path yet (plan
    # 016). Writing a sticky `pending` Activity here used to read as
    # "sent" while nothing was ever dispatched — a false positive worse
    # than a visible failure. Raise instead so the caller records the
    # step/run as `skipped` with this reason; no Activity is written.
    raise TemplateChannelNotImplemented(
        f"channel_not_implemented:{template.channel}"
    )


async def _create_task_action(
    db: AsyncSession,
    *,
    lead: Lead,
    config: dict,
    automation_id_str: str,
) -> None:
    """Stage a task-type Activity row on the lead. `due_in_hours`
    defaults to 24."""
    title = config.get("title")
    if not title:
        raise ValueError("create_task missing title")
    due_in_hours = int(config.get("due_in_hours") or 24)

    rendered_title = render_template_text(str(title), lead)
    db.add(
        Activity(
            lead_id=lead.id,
            user_id=None,
            type="task",
            task_due_at=datetime.now(tz=timezone.utc)
            + timedelta(hours=due_in_hours),
            task_done=False,
            payload_json={
                "title": rendered_title[:200],
                "source": "automation",
                "automation_id": automation_id_str,
            },
        )
    )


async def _move_stage_action(
    db: AsyncSession,
    *,
    lead: Lead,
    config: dict,
    automation_id_str: str,
) -> None:
    """Move a lead through the canonical `stage_change.move_stage()` so
    pre-checks (hard gates like cross-pipeline) still fire and post-actions
    (Activity log with `source=automation`, lead-agent refresh, downstream
    automation fan-out) run consistently. Soft gates are skipped — the
    automation itself is the audit trail."""
    from sqlalchemy import select

    from app.automation.stage_change import (
        StageTransitionBlocked,
        move_stage,
    )
    from app.pipelines.models import Stage

    target_stage_id = config.get("target_stage_id")
    if not target_stage_id:
        raise ValueError("move_stage missing target_stage_id")

    res = await db.execute(
        select(Stage).where(Stage.id == uuid.UUID(str(target_stage_id)))
    )
    target = res.scalar_one_or_none()
    if target is None:
        raise ValueError(f"stage {target_stage_id} not found")

    # Don't fire if the lead is already on the target stage — prevents
    # an infinite loop if a stage_change automation moves a lead to a
    # stage another automation also targets. Idempotent skip.
    if lead.stage_id == target.id:
        return

    try:
        await move_stage(
            db,
            lead,
            target,
            user_id=None,
            gate_skipped=True,
            skip_reason=f"automation:{automation_id_str}",
        )
    except StageTransitionBlocked as exc:
        # Hard gate (e.g., cross-pipeline) — automation config is broken;
        # surface the violation codes for the run log.
        codes = ",".join(v.code for v in exc.violations)
        raise ValueError(f"stage_change blocked by hard gate(s): {codes}")


# ---------------------------------------------------------------------------
# http_request action — plan 017 / ADR-022 (generic outbound-webhook slice)
#
# Config shape: {"method": "POST", "url": str, "headers": dict | None,
#                "body_template": str | None}. `method` defaults to POST.
# `body_template` is rendered via `render_template_text` (same
# `{{lead.field}}` substitution `send_template` uses) and embedded as
# `data.body` in the signed envelope below.
#
# SECURITY (non-negotiable, see ADR-022 §2):
#   - Every URL — including every redirect hop — MUST pass
#     `is_safe_fetch_url` before any request is made. `httpx` redirects
#     are followed manually (never `follow_redirects=True`) so each hop
#     can be re-validated, exactly mirroring
#     `app/enrichment/sources/web_fetch.py`'s existing SSRF-safe pattern.
#   - The body is signed with HMAC-SHA256 over the exact bytes sent,
#     using the single deployment-wide `automation_http_signing_secret`
#     (per-endpoint secrets are phase 2 — see the ADR).
#   - A hard timeout; no retries are attempted here (an unreachable
#     third-party endpoint is terminal, not transient — `services.py`'s
#     `_is_transient_step_error` does NOT cover this handler's errors).
# ---------------------------------------------------------------------------

_HTTP_REQUEST_TIMEOUT_SECONDS = 10.0
_HTTP_REQUEST_MAX_REDIRECTS = 3


class HttpRequestBlocked(Exception):
    """Raised when the configured URL (or a redirect hop) fails the SSRF
    guard. Callers treat this exactly like any other action failure —
    the step/run is recorded `failed` — but the distinct type lets the
    reason surface cleanly (`blocked_ssrf:<url>`) instead of an opaque
    httpx error."""


def _sign_http_request_body(body: bytes) -> str:
    """HMAC-SHA256 over the exact raw body bytes, hex-encoded, prefixed
    the way most webhook providers format it so a receiver's verification
    code can split on `=`."""
    secret = get_settings().automation_http_signing_secret.encode("utf-8")
    digest = hmac.new(secret, body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def _http_request_action(
    db: AsyncSession,
    *,
    lead: Lead,
    config: dict,
    automation_id_str: str,
    idempotency_key: str = "",
) -> None:
    """Build the signed payload, validate the URL (and every redirect
    hop) against the SSRF guard, and POST (or the configured method)
    with a hard timeout. Raises on any failure — SSRF block, timeout,
    network error, or non-2xx response — so the caller's existing
    failed-step bookkeeping (identical to every other action handler)
    applies with no special-casing.

    No DB row is staged by this handler on success — unlike
    `create_task`/`send_template`, there is no natural Activity to log
    here in this thin slice (no lead-facing side effect to show in the
    feed). The step/run audit trail (`AutomationStepRun.status`) is the
    record of what happened, same as it is for every step today.
    """
    url = config.get("url")
    if not url:
        raise ValueError("http_request missing url")
    method = str(config.get("method") or "POST").upper()
    body_template = config.get("body_template")
    extra_headers = config.get("headers") or {}

    # NOTE (plan 021, Fix C — deferred): `is_safe_fetch_url` resolves + checks
    # the host here, but httpx re-resolves at connect time, leaving a narrow
    # DNS-rebinding TOCTOU window. True IP-pinning (connect to the validated IP
    # with Host/SNI preserved) needs live testing against CDN-fronted hosts to
    # avoid breaking legitimate webhooks, so it is tracked as a follow-up. The
    # redirect re-validation below still guards every subsequent hop.
    if not is_safe_fetch_url(url):
        log.warning(
            "automation.http_request.blocked_ssrf",
            automation_id=automation_id_str,
            url=url,
        )
        raise HttpRequestBlocked(f"blocked_ssrf:{url}")

    rendered_body = (
        render_template_text(str(body_template), lead) if body_template else ""
    )
    payload = {
        "event": "automation.http_request",
        "occurred_at": datetime.now(tz=timezone.utc).isoformat(),
        "workspace_id": str(lead.workspace_id),
        # Plan 021 (Fix B): stable per-fire id so a receiver can dedupe a
        # webhook that gets re-delivered after a commit-phase retry.
        "idempotency_key": idempotency_key,
        "data": {
            "lead_id": str(lead.id),
            "automation_id": automation_id_str,
            "body": rendered_body,
        },
    }
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    signature = _sign_http_request_body(body_bytes)

    headers = {
        "Content-Type": "application/json",
        "X-DrinkX-Signature": signature,
        "X-DrinkX-Idempotency-Key": idempotency_key,
        **{str(k): str(v) for k, v in extra_headers.items()},
    }

    async with httpx.AsyncClient(
        timeout=_HTTP_REQUEST_TIMEOUT_SECONDS, follow_redirects=False
    ) as client:
        current_url = url
        resp = await client.request(
            method, current_url, content=body_bytes, headers=headers
        )
        redirects = 0
        while resp.is_redirect and redirects < _HTTP_REQUEST_MAX_REDIRECTS:
            location = resp.headers.get("location")
            if not location:
                break
            next_url = (
                str(resp.next_request.url) if resp.next_request else location
            )
            # Re-validate every redirect target — defeats DNS/redirect
            # rebinding, mirrors `web_fetch.py`.
            if not is_safe_fetch_url(next_url):
                log.warning(
                    "automation.http_request.blocked_ssrf_redirect",
                    automation_id=automation_id_str,
                    url=next_url,
                )
                raise HttpRequestBlocked(f"blocked_ssrf_redirect:{next_url}")
            current_url = next_url
            resp = await client.request(
                method, current_url, content=body_bytes, headers=headers
            )
            redirects += 1

    if not resp.is_success:
        raise ValueError(f"http_request failed: status={resp.status_code}")

    log.info(
        "automation.http_request.ok",
        automation_id=automation_id_str,
        url=url,
        status=resp.status_code,
    )


# ---------------------------------------------------------------------------
# Step scheduler — Sprint 2.7 G2
#
# Called from the `automation_step_scheduler` Celery beat task in
# `app/scheduled/jobs.py`. Picks up due `AutomationStepRun` rows and
# fires their step. Per-step exception isolation: a failed step
# doesn't roll back step 0's effect (already committed) and doesn't
# block the rest of the queue.
# ---------------------------------------------------------------------------

async def execute_due_step_runs(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 200,
) -> dict:
    """Process all step rows whose `scheduled_at <= now` and which
    haven't fired yet. Returns a summary dict for the cron audit row.

    Per-row commit pattern (mirrors `bulk_import_run` in jobs.py) —
    the scheduler must not let one slow / failing step block the rest.
    """
    from sqlalchemy import select

    from app.automation_builder.dispatch import (
        collect_pending_email_dispatches,
        flush_pending_email_dispatches,
        session_factory_like,
    )
    from app.leads.models import Lead

    if now is None:
        now = datetime.now(tz=timezone.utc)

    rows = await repo.list_due_step_runs(db, now=now, limit=limit)
    # Только идентификаторы: ниже мы коммитим построчно, после первого же
    # commit объекты выборки протухают, и обращение к их полям сходило бы
    # в базу лишний раз.
    row_ids = [row.id for row in rows]

    fired = 0
    failed = 0
    retried = 0
    skipped = 0
    for step_run_id in row_ids:
        # ARCH-05b. `list_due_step_runs` заблокировала строки один раз на
        # весь тик, но цикл коммитит после каждой строки — первый commit
        # снимает `FOR UPDATE SKIP LOCKED` со всех остальных. Наложившийся
        # тик (тик живёт до 9 минут при расписании раз в 5) видел бы строки
        # 2..N свободными и слал письмо второй раз. Поэтому каждая строка
        # перезахватывается уже в своей транзакции; не получили — значит её
        # держит или уже исполнил другой тик, пропускаем.
        step_run = await repo.claim_step_run(db, step_run_id=step_run_id)
        if step_run is None:
            continue

        # Re-fetch the lead — it may have been deleted between the
        # parent run and now. SET NULL on `lead_id` would already
        # null it; we double-check here.
        lead: Lead | None = None
        if step_run.lead_id is not None:
            lead_res = await db.execute(
                select(Lead).where(Lead.id == step_run.lead_id)
            )
            lead = lead_res.scalar_one_or_none()

        if lead is None:
            step_run.status = "skipped"
            step_run.error = "lead deleted before scheduled fire"
            step_run.executed_at = datetime.now(tz=timezone.utc)
            await db.commit()
            continue

        # Pull `automation_id` from the parent run for audit.
        parent_res = await db.execute(
            select(AutomationRun).where(AutomationRun.id == step_run.automation_run_id)
        )
        parent = parent_res.scalar_one_or_none()
        automation_id_str = str(parent.automation_id) if parent else ""

        # Carry the audit id into the step dict so `_dispatch_step`
        # can read it without a separate repo call.
        step_payload = dict(step_run.step_json or {})
        step_payload["_automation_id"] = automation_id_str
        # Plan 021 (Fix B): a stable idempotency key derived from the step-run
        # id. It survives across retries of the SAME row, so if an http_request
        # was already delivered but the commit failed and the row is retried,
        # the receiver can dedupe the second delivery.
        step_payload["_idempotency_key"] = str(step_run.id)

        # Each step gets its own collector + savepoint so failures
        # don't poison the next iteration's session. The collector is
        # an async context manager — yields a list that
        # `_send_template_action` appends to. If the savepoint rolls
        # back, `flush_pending_email_dispatches` will skip rows whose
        # Activity is missing (post-rollback), so no manual cleanup
        # of the queue is needed here.
        try:
            async with collect_pending_email_dispatches() as queue:
                async with db.begin_nested():
                    await _dispatch_step(
                        db,
                        automation=None,
                        lead=lead,
                        step=step_payload,
                    )
            step_run.status = "success"
            step_run.error = None
            step_run.executed_at = datetime.now(tz=timezone.utc)
            await db.commit()
            await flush_pending_email_dispatches(
                queue, session_factory=session_factory_like(db)
            )
            fired += 1
        except TemplateChannelNotImplemented as exc:
            # Not a failure (plan 016) — terminal, no retry. The rest
            # of the chain (later steps already scheduled) proceeds
            # unaffected.
            step_run.status = "skipped"
            step_run.error = str(exc)[:500]
            step_run.executed_at = datetime.now(tz=timezone.utc)
            try:
                await db.commit()
            except Exception:  # pragma: no cover — defensive
                await db.rollback()
            skipped += 1
            log.info(
                "automation.step_run.skipped",
                step_run_id=str(step_run.id),
                step_index=step_run.step_index,
                reason=str(exc)[:200],
            )
        except Exception as exc:
            if (
                _is_transient_step_error(exc)
                and step_run.attempt_count < _MAX_STEP_ATTEMPTS
            ):
                # Transient + attempts remain — leave `pending`, bump
                # the counter, push `scheduled_at` out by the backoff
                # so the next beat tick doesn't immediately re-hit the
                # same failure. `executed_at` stays None — this row is
                # NOT done yet.
                step_run.attempt_count += 1
                step_run.status = "pending"
                step_run.error = str(exc)[:500]
                step_run.scheduled_at = datetime.now(
                    tz=timezone.utc
                ) + timedelta(minutes=_STEP_RETRY_BACKOFF_MINUTES)
                try:
                    await db.commit()
                except Exception:  # pragma: no cover — defensive
                    await db.rollback()
                retried += 1
                log.warning(
                    "automation.step_run.retry_scheduled",
                    step_run_id=str(step_run.id),
                    step_index=step_run.step_index,
                    attempt_count=step_run.attempt_count,
                    error=str(exc)[:200],
                )
                continue

            step_run.status = "failed"
            step_run.error = str(exc)[:500]
            step_run.executed_at = datetime.now(tz=timezone.utc)
            try:
                await db.commit()
            except Exception:  # pragma: no cover — defensive
                await db.rollback()
            failed += 1
            log.warning(
                "automation.step_run.failed",
                step_run_id=str(step_run.id),
                step_index=step_run.step_index,
                attempt_count=step_run.attempt_count,
                error=str(exc)[:200],
            )

    return {
        "scanned": len(rows),
        "fired": fired,
        "failed": failed,
        "retried": retried,
        "skipped": skipped,
    }


async def list_step_runs_for_run(
    db: AsyncSession,
    *,
    automation_run_id: uuid.UUID,
    workspace_id: uuid.UUID,
) -> list[AutomationStepRun]:
    """Per-step grid for the RunsDrawer. Workspace-scoped through
    a join to defend against id-guessing across workspaces."""
    from sqlalchemy import select

    res = await db.execute(
        select(AutomationStepRun)
        .join(
            AutomationRun, AutomationRun.id == AutomationStepRun.automation_run_id
        )
        .join(Automation, Automation.id == AutomationRun.automation_id)
        .where(
            AutomationStepRun.automation_run_id == automation_run_id,
            Automation.workspace_id == workspace_id,
        )
        .order_by(AutomationStepRun.step_index.asc())
    )
    return list(res.scalars().all())


# ---------------------------------------------------------------------------
# Rerun + test-fire — plan 015 (operator recovery / author debug loop)
#
# Both reuse the existing dispatch path (`_dispatch_step` / the beat
# scheduler's queue) rather than re-implementing chain execution, per
# the plan's "do not duplicate `_dispatch_step` logic" instruction.
# ---------------------------------------------------------------------------

async def rerun_run(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
) -> AutomationRun:
    """Re-schedule a stranded/failed run's steps for immediate pickup
    by `execute_due_step_runs`. Does not execute anything synchronously
    itself — it only resets rows so the normal scheduler path (the
    same one steps 1+ always go through) picks them up on its next
    tick, keeping this on the one dispatch chokepoint.

    Two cases:
      - Step 0 failed (chain never got past the synchronous fire):
        the step-0 row is reset to `pending` / `scheduled_at=now`, AND
        any steps after it that were never scheduled (because the
        chain stopped, per `services.py` line ~566) are (re)created
        from the automation's current chain definition, offset from
        "now" the same way the original fan-out would have.
      - Some step N>0 failed (or is stuck stranded): every `failed`
        step row for this run is reset to `pending` / `scheduled_at=now`
        so the scheduler re-attempts it. `attempt_count` is reset to 0
        — a manual rerun is a fresh attempt budget, not a continuation
        of the automatic retry count.

    Idempotent to call twice: rows already `pending` or `success` are
    left untouched; only `failed` rows (and the step0-stall gap) are
    touched.
    """
    run = await repo.get_run_by_id(db, run_id=run_id, workspace_id=workspace_id)
    if run is None:
        raise RunNotFound(str(run_id))

    automation = await repo.get_by_id(
        db, automation_id=run.automation_id, workspace_id=workspace_id
    )
    if automation is None:
        # FK is ON DELETE CASCADE from automations -> automation_runs,
        # so in practice the run row would be gone too. Defensive only.
        raise RunNotFound(str(run_id))

    now = datetime.now(tz=timezone.utc)
    existing_steps = await repo.list_step_runs_for_run(
        db, automation_run_id=run.id
    )
    existing_by_index = {s.step_index: s for s in existing_steps}

    reset_any = False
    for step in existing_steps:
        if step.status == "failed":
            step.status = "pending"
            step.error = None
            step.executed_at = None
            step.attempt_count = 0
            step.scheduled_at = now
            reset_any = True

    # Step-0-stall case: the chain never scheduled steps 1+ because
    # step 0 failed. Recreate any missing (never-scheduled) non-delay
    # step rows from the automation's current chain, offset from now
    # exactly like `_evaluate_trigger_inner` does for a fresh fire.
    step0 = existing_by_index.get(0)
    if step0 is not None and step0.status == "pending":
        chain = _resolved_chain(automation)
        offsets = _compute_schedule_offsets(chain)
        for idx in range(1, len(chain)):
            if idx in existing_by_index:
                continue
            step = chain[idx]
            if step.get("type") == "delay_hours":
                continue
            scheduled_at = now + timedelta(hours=offsets[idx])
            await repo.create_step_run(
                db,
                automation_run_id=run.id,
                lead_id=run.lead_id,
                step_index=idx,
                step_json=step,
                scheduled_at=scheduled_at,
                executed_at=None,
                status="pending",
                error=None,
            )
            reset_any = True

    if reset_any:
        run.status = "queued"
        run.error = None

    return run


async def test_fire(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    automation_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> AutomationRun:
    """Fire an automation's chain against a chosen lead through the
    same execution path as a real trigger (`_dispatch_step` for step 0,
    the beat scheduler for steps 1+) — so an admin can validate a rule
    without contriving real trigger data.

    Dry-run contract: side effects ARE real (the same handlers a live
    trigger would use — this is deliberate, per the plan: "reuse the
    existing per-automation SAVEPOINT ... so a test that would send
    email is subject to the same controls"). What makes this a *test*
    fire rather than a duplicate live fire:
      - `condition_json` is skipped — the whole point is validating a
        rule against a hand-picked lead regardless of whether that
        lead would naturally satisfy the condition.
      - It does NOT go through `evaluate_trigger`'s trigger-matching /
        fan-out-over-all-automations loop — only the one chosen
        automation fires, once, against the one chosen lead.
      - It still creates a normal `AutomationRun` / `AutomationStepRun`
        audit trail, so the run shows up in the automation's history
        exactly like a real fire (nothing is hidden or special-cased
        in the RunsDrawer) — the operator can tell it happened by the
        same trail a real fire would leave.
    """
    from sqlalchemy import select

    from app.automation_builder.dispatch import (
        current_pending_length,
        truncate_pending_to,
    )

    automation = await repo.get_by_id(
        db, automation_id=automation_id, workspace_id=workspace_id
    )
    if automation is None:
        raise AutomationNotFound(str(automation_id))

    lead_res = await db.execute(
        select(Lead).where(
            Lead.id == lead_id, Lead.workspace_id == workspace_id
        )
    )
    lead = lead_res.scalar_one_or_none()
    if lead is None:
        raise LeadNotFound(str(lead_id))

    now = datetime.now(tz=timezone.utc)
    chain = _resolved_chain(automation)
    offsets = _compute_schedule_offsets(chain)
    step0 = chain[0]
    is_step0_delay = step0.get("type") == "delay_hours"
    # Plan 021 / BUG-43: как и у живого запуска, http_request с шага 0 не
    # дёргаем внутри транзакции — веб-хук ушёл бы до commit и с пустым
    # ключом идемпотентности. Ставим шаг в очередь планировщику.
    is_step0_http = step0.get("type") == "http_request"

    # Same SAVEPOINT isolation as a real fire (Sprint 2.6 G1 stability
    # fix #2) — a broken step 0 config can't poison the caller's
    # session, and the pending-email queue stays in lockstep with the
    # savepoint outcome exactly as documented on `evaluate_trigger`.
    pre_pending_len = current_pending_length()
    step0_failed_error: str | None = None
    step0_skipped_reason: str | None = None
    try:
        async with db.begin_nested():
            if not (is_step0_delay or is_step0_http):
                await _dispatch_step(
                    db, automation=automation, lead=lead, step=step0
                )
    except TemplateChannelNotImplemented as exc:
        # Not a failure (plan 016) — record as `skipped`, chain proceeds.
        truncate_pending_to(pre_pending_len)
        step0_skipped_reason = str(exc)[:500]
        log.info(
            "automation.test_fire.step0_skipped",
            automation_id=str(automation.id),
            lead_id=str(lead.id),
            reason=step0_skipped_reason,
        )
    except Exception as exc:
        truncate_pending_to(pre_pending_len)
        step0_failed_error = str(exc)[:500]
        log.warning(
            "automation.test_fire.step0_failed",
            automation_id=str(automation.id),
            lead_id=str(lead.id),
            error=str(exc)[:200],
        )

    run_status = "failed" if step0_failed_error else "success"
    run = await repo.create_run(
        db,
        automation_id=automation.id,
        lead_id=lead.id,
        status=run_status,
        error=step0_failed_error,
    )

    if is_step0_http:
        # Шаг 0 не исполнялся — строка ждёт планировщика, который отправит
        # запрос после commit с ключом идемпотентности = id строки.
        await repo.create_step_run(
            db,
            automation_run_id=run.id,
            lead_id=lead.id,
            step_index=0,
            step_json=step0,
            scheduled_at=now,
            executed_at=None,
            status="pending",
            error=None,
        )
    else:
        step0_status = (
            "failed" if step0_failed_error
            else "skipped" if step0_skipped_reason
            else "success"
        )
        await repo.create_step_run(
            db,
            automation_run_id=run.id,
            lead_id=lead.id,
            step_index=0,
            step_json=step0,
            scheduled_at=now,
            executed_at=now,
            status=step0_status,
            error=step0_failed_error or step0_skipped_reason,
        )

        if step0_failed_error:
            return run

    for idx in range(1, len(chain)):
        step = chain[idx]
        if step.get("type") == "delay_hours":
            continue
        scheduled_at = now + timedelta(hours=offsets[idx])
        await repo.create_step_run(
            db,
            automation_run_id=run.id,
            lead_id=lead.id,
            step_index=idx,
            step_json=step,
            scheduled_at=scheduled_at,
            executed_at=None,
            status="pending",
            error=None,
        )

    return run
