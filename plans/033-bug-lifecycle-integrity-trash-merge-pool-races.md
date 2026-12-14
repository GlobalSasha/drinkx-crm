# Plan 033: Enforce Trash/Merge lifecycle integrity across leads, tasks, pool, user deletion, and races

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/api/app/leads/access.py apps/api/app/leads/repositories.py apps/api/app/leads/selection.py apps/api/app/leads/rotting.py apps/api/app/leads/dedup.py apps/api/app/leads/services.py apps/api/app/leads/participants.py apps/api/app/activity/services.py apps/api/app/activity/routers.py apps/api/app/forms/inbox.py apps/api/app/forms/repositories.py apps/api/app/forms/services.py apps/api/app/users/repositories.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED
- **Depends on**: Plan 028 (coordinates on `apps/api/app/leads/dedup.py`)
- **Category**: bug
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-31`, `BUG-32`, `BUG-33`, `BUG-34`, `BUG-35`

## Why this matters

Five verified lifecycle-integrity bugs allow deleted, merged, or closed leads
to leak back into active work or lose data during merges and transfers:
1. (`BUG-31`) Trashed leads (`deleted_at IS NOT NULL`) remain mutable across
   `ensure_lead_access`, `claim_sprint`, `move_stage`, `transfer`, `deal`,
   `contacts`, `quote`, and `activity`; and `PATCH /tasks/{id}` / `/complete` /
   `/reopen` commit mutations on archived tasks before returning HTTP 404.
2. (`BUG-32`) Merged duplicates (`archived_at IS NOT NULL`, `merged_into_id` set)
   stay visible on Kanban (`/leads`), in `/leads-pool`, `/leads/pool/facets`,
   exports, rotting, forms inbox, and form stats, and can still be claimed or
   batch-assigned — causing duplicate outreach and inflated KPIs.
3. (`BUG-33`) `merge_leads` only re-points `(Activity, Contact, Followup)`,
   silently orphaning `Quote`, `Note`, `LeadCustomValue`, `InboxMessage`,
   `FormSubmission`, `LeadParticipant`, `EnrichmentRun`, and insights on the
   archived duplicate; it copies `deal_amount` without `commercial_model`
   (turning monthly rental into one-off sale!); and lacks `FOR UPDATE` locking
   and `master.archived_at is None` checks.
4. (`BUG-34`) Deleting a user (`users/repositories.py:return_leads_to_pool`)
   returns **closed** (`won_at`/`lost_at`), **trashed** (`deleted_at`), and
   **rejected** (`assignment_status='deleted'`) leads back into `/leads-pool`.
5. (`BUG-35`) `transfer_lead` reads `old_assigned_to` before `FOR UPDATE` and
   leaves stale `LeadParticipant` rows when `keep_as_participant=False`;
   `ensure_participant` does check-then-insert without `ON CONFLICT DO NOTHING`
   (500 on concurrent adds); racing `can_access_lead_pool` claims return 404
   from `lead_access_guard` instead of 409 Conflict.

## Current state

- `apps/api/app/leads/access.py:94-164` — `ensure_lead_access` fetches
  `lead = await get_by_id(db, lead_id, user.workspace_id)` without checking
  `lead.deleted_at is None`. `lead_access_guard` lines 149–159 fall through to
  404 when a second pool manager races on `POST /leads/{id}/claim`.
- `apps/api/app/leads/repositories.py:351-355, 686-692, 745-785, 819-823` —
  `list_leads`, `claim_lead`, `claim_sprint`, `assign_leads_by_ids` miss
  `archived_at IS NULL` (`claim_sprint` also misses `deleted_at IS NULL` and
  `assigned_to IS NULL`).
- `apps/api/app/leads/selection.py:412-415`:
  ```python
  conds = [
      Lead.workspace_id == workspace_id,
      Lead.deleted_at.is_(None),
  ]
  ```
  (Missing `Lead.archived_at.is_(None)`.)
- `apps/api/app/leads/dedup.py:65-69, 99-164` — `_MERGE_FILL_FIELDS` omits
  `commercial_model`, `country`, `address`, `expected_close_month`; lines
  153–157 only update `(Activity, Contact, Followup)`; no `FOR UPDATE`.
- `apps/api/app/users/repositories.py:78-88` — `return_leads_to_pool` filters
  only `workspace_id`, `assigned_to`, and `archived_at.is_(None)`.
- `apps/api/app/leads/participants.py:60-75` — `ensure_participant` does
  `SELECT` then `INSERT` without `pg_insert(...).on_conflict_do_nothing(...)`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/leads/access.py app/leads/repositories.py app/leads/selection.py app/leads/rotting.py app/leads/dedup.py app/leads/services.py app/leads/participants.py app/activity/services.py app/activity/routers.py app/forms/inbox.py app/forms/repositories.py app/forms/services.py app/users/repositories.py` | exit 0 |
| API tests | `cd apps/api && TEST_DATABASE_URL=postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_test uv run pytest -q tests/test_lead_merge.py tests/test_lead_trash.py tests/test_lead_pool_access.py tests/test_lead_participants.py tests/test_users_service.py` | all pass (CI with PG) |

## Scope

**In scope**:
- `apps/api/app/leads/access.py`
- `apps/api/app/leads/repositories.py`
- `apps/api/app/leads/selection.py`
- `apps/api/app/leads/rotting.py`
- `apps/api/app/leads/dedup.py`
- `apps/api/app/leads/services.py`
- `apps/api/app/leads/participants.py`
- `apps/api/app/activity/services.py`
- `apps/api/app/activity/routers.py`
- `apps/api/app/forms/inbox.py`
- `apps/api/app/forms/repositories.py`
- `apps/api/app/forms/services.py`
- `apps/api/app/users/repositories.py`
- Tests under `apps/api/tests/`

**Out of scope**:
- `apps/api/app/company/` queries (Plan 034)
- `apps/api/app/leads/dedup.py` authorization check on `duplicate_ids` (Plan 028)

## Git workflow

- Branch: `fix/033-lifecycle-integrity-trash-merge-pool`
- Commit message: `G1: исключены удалённые и объединённые лиды, исправлено слияние и гонки передачи`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Reject trashed leads in `ensure_lead_access`, `claim_sprint`, and task mutations (`BUG-31`)

1. In `apps/api/app/leads/access.py`:
   - Add `allow_trashed: bool = False` to `ensure_lead_access`. When
     `not allow_trashed` and `lead is not None and lead.deleted_at is not None`,
     raise `_not_found()`.
   - In `lead_access_guard`, set `allow_trashed = route_path.endswith("/restore") or route_path.endswith("/permanent")`
     (check exact route paths in `leads/routers.py` for Trash restore and
     permanent destroy!).
2. In `apps/api/app/leads/repositories.py:745-785` (`claim_sprint`), add
   `AND deleted_at IS NULL AND archived_at IS NULL AND assigned_to IS NULL` to
   the `WHERE` clause.
3. In `apps/api/app/activity/services.py`:
   - In `_get_lead_or_raise`, reject `lead.deleted_at is not None` and
     `lead.archived_at is not None`.
   - In `load_task_for_actor` (`:606-631`), reject `activity.archived_at is not None`
     (unless `allow_archived=True` for restore) and reject tasks whose lead has
     `deleted_at is not None` or `archived_at is not None`, BEFORE mutating or
     committing in `activity/routers.py:663-700`.

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/access.py app/leads/repositories.py app/activity/services.py app/activity/routers.py` → exit 0.

### Step 2: Exclude merged/archived leads (`archived_at IS NOT NULL`) across active views & metrics (`BUG-32`)

1. Add `Lead.archived_at.is_(None)` to:
   - `apps/api/app/leads/selection.py:412-415` (`selection_conditions`)
   - `apps/api/app/leads/repositories.py`: `list_leads`, `claim_lead`,
     `claim_sprint`, `assign_leads_by_ids`
   - `apps/api/app/leads/rotting.py:46-51` (`_RECOMPUTE_SQL`: `AND l.archived_at IS NULL AND l.deleted_at IS NULL`)
   - `apps/api/app/forms/inbox.py:56-59` (`_pending`: `Lead.archived_at.is_(None)`)
   - `apps/api/app/forms/repositories.py:155-156` (`channel_analytics`)
   - `apps/api/app/forms/services.py:330-353` (`get_form_stats` — also add
     `Lead.deleted_at.is_(None)` and replace `func.count(Lead.id)` with
     `func.count(Lead.id.distinct())` in `by_stage` so repeat submissions don't
     double-count leads).

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/selection.py app/leads/repositories.py app/leads/rotting.py app/forms/inbox.py app/forms/repositories.py app/forms/services.py` → exit 0.

### Step 3: Complete `merge_leads` child re-pointing, locking, and `commercial_model` sync (`BUG-33`)

1. In `apps/api/app/leads/dedup.py`:
   - Collect all IDs `sorted({master_id, *wanted})` and lock rows in deterministic
     UUID order with `.with_for_update()` to prevent deadlocks and bidirectional
     merge cycles.
   - Reject if `master.archived_at is not None` or `master.merged_into_id is not None`.
   - Add `"country"`, `"address"`, `"expected_close_month"` to `_MERGE_FILL_FIELDS`.
   - Remove `"deal_amount"` from blind scalar copy and handle
     `(deal_amount, commercial_model)` as an atomic pair: if `master.deal_amount`
     is empty, copy BOTH `deal_amount` AND `commercial_model` together from the
     first duplicate with a non-empty `deal_amount` (never mixing one duplicate's
     amount with another's or null `commercial_model`).
   - Re-point ALL child tables referencing `leads.id`:
     - Simple `UPDATE ... SET lead_id = :master_id`: `Activity`, `Contact`,
       `Followup`, `Quote`, `Note`, `InboxMessage`, `FormSubmission`,
       `EnrichmentRun`, `CommentInsight`, `BudgetSuggestion` (inspect
       `app/insights/models.py` for exact class names — check `BudgetSuggestion`
       for duplicate pending rows!).
     - Conflict-safe re-pointing for unique-constrained tables:
       - `LeadParticipant`: insert missing `(master_id, user_id)` rows where
         `user_id != master.assigned_to` with `ON CONFLICT DO NOTHING`, then
         delete duplicate rows.
       - `LeadCustomValue`: re-point rows whose `definition_id` does not already
         exist on `master_id`, and delete conflicting duplicates.

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/dedup.py` → exit 0.

### Step 4: Fix `return_leads_to_pool` on user deletion (`BUG-34`)

1. In `apps/api/app/users/repositories.py:78-88`, update `return_leads_to_pool`
   so it ONLY returns open, live, actively assigned leads:
   - Add `Lead.deleted_at.is_(None)`, `Lead.assignment_status == "assigned"`,
     `Lead.won_at.is_(None)`, `Lead.lost_at.is_(None)`.
   - Also exclude leads whose current stage has `Stage.is_won.is_(True)` or
     `Stage.is_lost.is_(True)` (using `~exists(select(1).where(Stage.id == Lead.stage_id, or_(Stage.is_won.is_(True), Stage.is_lost.is_(True))))`).

**Verify**:
`cd apps/api && python3 -m py_compile app/users/repositories.py` → exit 0.

### Step 5: Fix `transfer_lead`, `ensure_participant`, and racing `claim_lead` (`BUG-35`)

1. In `apps/api/app/leads/participants.py:60-75`, rewrite `ensure_participant`
   using `pg_insert(LeadParticipant).values(...).on_conflict_do_nothing(index_elements=["lead_id", "user_id"]).returning(LeadParticipant.id)`
   so concurrent calls never raise `IntegrityError`.
2. In `apps/api/app/leads/services.py:433-441` (`transfer_lead`):
   - Use `old_owner = transferred.transferred_from` (read AFTER `FOR UPDATE` in
     `repo.transfer_lead`) instead of pre-lock `lead.assigned_to`.
   - When `not keep_as_participant` and `old_owner is not None`, execute
     `delete(LeadParticipant).where(LeadParticipant.lead_id == lead.id, LeadParticipant.user_id == old_owner)`
     so a former participant does not keep hidden access.
3. In `apps/api/app/leads/access.py:149-160` (`lead_access_guard`):
   - For `request.method == "POST" and route_path.endswith("/leads/{lead_id}/claim")`
     when `user.role == "manager" and user.can_access_lead_pool`: if the lead
     exists in `user.workspace_id`, is live (`deleted_at is None` and
     `archived_at is None`), and is already assigned to someone else, raise
     `HTTPException(status_code=409, detail="Эту карточку только что взял другой менеджер")`
     (matching `claim_lead`'s 409 contract instead of falling through to 404).

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/participants.py app/leads/services.py app/leads/access.py` → exit 0.

## Test plan

Create `apps/api/tests/test_bug_033_lifecycle_integrity.py`:
- Trashed lead returns 404 on `/move-stage`, `/deal`, `/transfer`, `/contacts`, `/quotes`, `/activities`, and is skipped by `claim_sprint`, while `/restore` and `/permanent` still work.
- Archived task returns 404 on `PATCH /tasks/{id}` without mutating DB.
- Merged duplicate (`archived_at` set) is absent from `/leads`, `/leads/pool`, `/leads/pool/facets`, and `claim_sprint`.
- `merge_leads` moves `Quote`, `Note`, `LeadCustomValue`, `LeadParticipant` to master and preserves `(deal_amount, commercial_model="rental")` together.
- `return_leads_to_pool` leaves won, lost, trashed, and `assignment_status='deleted'` leads untouched.
- `ensure_participant` called twice concurrently succeeds without `IntegrityError`; `transfer_lead(keep_as_participant=False)` removes pre-existing participant row; pool manager racing `POST /leads/{id}/claim` gets 409.

## Done criteria

- [ ] `cd apps/api && python3 -m py_compile` passes on all modified files
- [ ] `cd apps/api && uv run pytest -q tests/test_bug_033_lifecycle_integrity.py` passes (in CI with Postgres)
- [ ] Existing `test_lead_merge.py`, `test_lead_trash.py`, `test_lead_pool_access.py`, `test_lead_participants.py` pass
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `033` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- `tests/test_lead_trash.py` expects any route besides `/restore` and `/permanent` to access trashed leads (check before tightening `ensure_lead_access`).
- `LeadCustomValue` unique constraint column names differ from `(lead_id, definition_id)` (verify in `apps/api/app/custom_attributes/models.py` before writing the conflict-safe merge query).

## Maintenance notes

- Whenever a new table gets a FK to `leads.id`, add it to `merge_leads` in
  `apps/api/app/leads/dedup.py` (consider adding a schema-reflection test that
  lists all FKs to `leads.id` and asserts each is handled in `merge_leads`).
