# Plan 031: Fix core backend 500 crashes, permanent КП/lead lockouts, webform lead loss, and stage bypasses

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/api/app/quote/services.py apps/api/app/quote/schemas.py apps/api/app/quote/repositories.py apps/api/app/automation/stage_change.py apps/api/app/leads/schemas.py apps/api/app/leads/services.py apps/api/app/leads/routers.py apps/api/app/leads/deal_items.py apps/api/app/forms/lead_factory.py apps/api/app/forms/slug.py apps/api/app/activity/repositories.py apps/api/app/activity/routers.py apps/api/app/activity/services.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED
- **Depends on**: coordinate with Plan 030 on `apps/api/app/leads/schemas.py`
- **Category**: bug
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-18`, `BUG-19`, `BUG-20`, `BUG-21`, `BUG-22`, `BUG-23`, `BUG-24`

## Why this matters

Seven verified backend bugs cause permanent 500 lockouts, lost customer website
leads, and complete bypasses of CRM business rules:
1. (`BUG-18`) Quote numbers use `COUNT(*) + 1` against `UNIQUE(workspace_id, number)`;
   deleting any non-latest draft quote **permanently breaks quote creation**
   for the entire workspace (`UniqueViolationError` 500 on every subsequent create).
2. (`BUG-19`) `check_economic_buyer_for_stage_6_plus` uses `scalar_one_or_none()`
   without `.limit(1)`, crashing with 500 `MultipleResultsFound` whenever a lead
   has two or more `economic_buyer` contacts.
3. (`BUG-20`) `DealPatchIn` lacks bounds on `deal_quantity`/`deal_amount`;
   posting `deal_quantity: -1` or `200000` commits before `LeadOut` validation
   fails and **permanently bricks `GET /leads/{id}`** with 500 `ResponseValidationError`.
4. (`BUG-21`) `forms/lead_factory.py` truncates `phone` (`String(30)`), `inn`
   (`String(20)`), `city` (`String(120)`), and `email` (`String(254)`) to
   `[:300]`, causing Postgres `StringDataRightTruncationError` 500 that
   **silently loses real customer website inquiries**; `form:<slug>` truncated
   at 60 chars breaks `form_id` filters when slug > 55 chars.
5. (`BUG-22`) `PATCH /leads/{id}` accepts raw `stage_id`, `pipeline_id`, and
   `assignment_status` (bypassing stage gates, `lost_reason`, `won_at`/`lost_at`,
   history, automations) and never checks FK workspace membership; `POST /leads/{id}/pipeline`
   bypasses gates/`lost_reason` on same-pipeline moves, hardcodes `position == 0`,
   and omits `collect_pending_email_dispatches()` (dropping automation emails).
6. (`BUG-23`) Quote schemas accept negative/NaN quantities, prices, and
   discounts, and `create_quote`/`update_quote` never verify `recipient_contact_id`
   belongs to `lead_id` or `product_id_ref` belongs to `workspace_id`.
7. (`BUG-24`) `activity/repositories.py` casts user-controlled
   `payload_json.received_at` to `timestamptz` (one bad string permanently 500s
   `/feed`), and `_decode_cursor` leaves `ValueError` uncaught (500 instead of 400).

## Current state

- `apps/api/app/quote/services.py:132-135`:
  ```python
  async def _generate_number(db: AsyncSession, workspace_id: uuid.UUID) -> str:
      n = await repo.count_quotes_for_workspace(db, workspace_id) + 1
      return f"КП-{n:04d}"
  ```
- `apps/api/app/automation/stage_change.py:86-92`:
  ```python
  result = await db.execute(
      select(Contact).where(
          Contact.lead_id == ctx.lead.id,
          Contact.role_type == "economic_buyer",
      )
  )
  if result.scalar_one_or_none() is None:
  ```
- `apps/api/app/leads/schemas.py:26,406,412`: `DealItem.quantity` has
  `ge=0, le=100_000`, while `DealPatchIn.deal_quantity` and `deal_amount` have
  no bounds. `LeadUpdate` (lines 65–93) includes `pipeline_id`, `stage_id`,
  `assignment_status`.
- `apps/api/app/forms/lead_factory.py:316-322`:
  ```python
  "source": f"form:{form.slug}"[:60],
  ...
  for col in ("email", "phone", "website", "city", "inn"):
      v = projected.get(col)
      if v:
          lead_kwargs[col] = v[:300]
  ```
- `apps/api/app/leads/services.py:1006-1038` & `apps/api/app/leads/routers.py:1016-1046`
  — `change_pipeline` allows `pipeline_id == lead.pipeline_id` when `stage_id`
  differs, passes `gate_skipped=True`, queries `Stage.position == 0`, and router
  never wraps in `collect_pending_email_dispatches()`.
- `apps/api/app/activity/repositories.py:23-29,52-54` — `_SORT_KEY` casts
  `json_extract_path_text(Activity.payload_json, "received_at")` directly to
  `DateTime(timezone=True)`; `_decode_cursor` raises uncaught `ValueError`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/quote/services.py app/quote/schemas.py app/quote/repositories.py app/automation/stage_change.py app/leads/schemas.py app/leads/services.py app/leads/routers.py app/leads/deal_items.py app/forms/lead_factory.py app/forms/slug.py app/activity/repositories.py app/activity/routers.py app/activity/services.py` | exit 0 |
| API tests | `cd apps/api && TEST_DATABASE_URL=postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_test uv run pytest -q tests/test_quotes.py tests/test_public_submit.py tests/test_webforms.py tests/test_leads_deal_items.py` | all pass |

## Scope

**In scope**:
- `apps/api/app/quote/services.py`
- `apps/api/app/quote/schemas.py`
- `apps/api/app/quote/repositories.py`
- `apps/api/app/quote/routers.py`
- `apps/api/app/automation/stage_change.py`
- `apps/api/app/leads/schemas.py`
- `apps/api/app/leads/services.py`
- `apps/api/app/leads/routers.py`
- `apps/api/app/leads/deal_items.py`
- `apps/api/app/forms/lead_factory.py`
- `apps/api/app/forms/slug.py`
- `apps/api/app/activity/repositories.py`
- `apps/api/app/activity/routers.py`
- `apps/api/app/activity/services.py`
- Tests under `apps/api/tests/`

**Out of scope**:
- `NeedsReviewRow.tsx` (note: `NeedsReviewRow.tsx` sends `PATCH /leads/{id}`
  with `{ assignment_status: "deleted" }`! Do NOT break `"deleted"` dismissal
  until a dedicated endpoint or explicit allow-only `"deleted"` transition is in
  place — see Step 4 below!)
- DB migrations (none needed if quote numbering uses `pg_advisory_xact_lock` +
  `MAX(numeric suffix)` and `slug.py` caps generated slugs at 55 chars)

## Git workflow

- Branch: `fix/031-backend-crashes-quotes-deals-stages-forms`
- Commit message: `G1: починены нумерация КП, гейт ЛПР, валидация сделок, формы и лента`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Fix quote numbering lockout & validate quote numbers/FKs (`BUG-18`, `BUG-23`)

1. In `apps/api/app/quote/repositories.py`, add `next_quote_number(db, workspace_id)`:
   - Acquire a transaction-scoped advisory lock keyed by
     `("quote_seq", workspace_id)` via
     `SELECT pg_advisory_xact_lock(hashtext(:k))` (so concurrent creates serialize
     cleanly with no new migration needed).
   - Query the maximum existing numeric suffix:
     ```sql
     SELECT COALESCE(
       MAX((regexp_match(number, '(\d+)$'))[1]::int),
       0
     ) FROM quotes WHERE workspace_id = :wid
     ```
   - Return `f"КП-{max_n + 1:04d}"`. Update `_generate_number` in
     `quote/services.py:132-135` to call it.
2. In `apps/api/app/quote/schemas.py`:
   - Constrain `quantity: float = Field(default=1, ge=0, le=100_000, allow_inf_nan=False)`,
     `unit_price: float = Field(default=0, ge=0, le=1_000_000_000, allow_inf_nan=False)`,
     `line_discount_pct: float = Field(default=0, ge=0, le=100, allow_inf_nan=False)`,
     `vat_rate: float = Field(default=20, ge=0, le=100, allow_inf_nan=False)`,
     `discount: float = Field(default=0, ge=0, le=1_000_000_000, allow_inf_nan=False)`.
3. In `apps/api/app/quote/services.py` (`create_quote`, `update_quote`):
   - If `recipient_contact_id` is not None, verify a `Contact` exists with
     `id == recipient_contact_id, lead_id == lead_id, workspace_id == workspace_id`;
     else raise `ValueError("recipient contact not found on this lead")` (400).
   - If any line has `product_id_ref`, verify all referenced IDs exist in
     `products` for `workspace_id`; else raise `ValueError` (400).

**Verify**:
`cd apps/api && python3 -m py_compile app/quote/services.py app/quote/schemas.py app/quote/repositories.py app/quote/routers.py` → exit 0.

### Step 2: Fix multi-economic-buyer 500 crash in `stage_change.py` (`BUG-19`)

> **Note**: Open PR [#257](https://github.com/GlobalSasha/drinkx-crm/pull/257) (`fix/economic-buyer-gate-contract-stage`) touches `stage_change.py` and already fixes this crash. If #257 is merged first, confirm it on `HEAD` and skip this step.

1. In `apps/api/app/automation/stage_change.py:86-92`, add `.limit(1)` to the
   `select(Contact.id)` query (or use `result.scalars().first() is None`).

**Verify**:
`cd apps/api && python3 -m py_compile app/automation/stage_change.py` → exit 0.

### Step 3: Validate `DealPatchIn` bounds and `deal_items.normalize_items` (`BUG-20`)

1. In `apps/api/app/leads/schemas.py:406-413`:
   - `deal_amount: Decimal | None = Field(default=None, ge=0, le=Decimal("9999999999.99"))`
     (with `allow_inf_nan=False`).
   - `deal_quantity: int | None = Field(default=None, ge=0, le=100_000)`.
2. In `apps/api/app/leads/deal_items.py:29`:
   - Guard negative/huge values defensively:
     `qty = int(quantity) if quantity is not None else None`
     and treat `qty <= 0` as `None` (or clamp/raise `ValueError` if `qty < 0` or `qty > 100_000`).

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/schemas.py app/leads/deal_items.py` → exit 0.

### Step 4: Remove `stage_id`/`pipeline_id` from `LeadUpdate`, validate FKs, and harden `change_pipeline` (`BUG-22`)

1. First check with `rg -n "stage_id|pipeline_id|assignment_status" apps/web/` to
   confirm no frontend caller sends `stage_id` or `pipeline_id` to
   `PATCH /leads/{id}`. (We know `NeedsReviewRow.tsx:39` sends
   `{ assignment_status: "deleted" }`.)
2. In `apps/api/app/leads/schemas.py`:
   - Remove `stage_id` and `pipeline_id` from `LeadUpdate`.
   - Restrict `LeadUpdate.assignment_status` validator so ONLY `"deleted"` is
     accepted via `PATCH /leads/{id}` (all `"pool"`/`"assigned"` changes must go
     through `/claim`, `/unclaim`, `/transfer`, `/assign`). In `leads/services.py:update_lead`,
     when setting `assignment_status = "deleted"`, also clear `assigned_to = None`
     and `needs_review = False` (or reject if lead is already owned by someone
     else and actor is not admin/head).
3. In `apps/api/app/leads/services.py`:
   - In `create_lead` and `update_lead`, validate that any provided `source_id`,
     `company_id`, `pipeline_id`, `stage_id` exist in `workspace_id` (and that
     `stage.pipeline_id == pipeline_id`), raising 400 (`ValueError` / domain error)
     instead of inserting foreign FKs.
   - In `change_pipeline` (`services.py:995-1038`):
     - Reject `pipeline_id == lead.pipeline_id` with `ValueError` (HTTP 400:
       "Для смены этапа в той же воронке используйте перенос по этапам").
     - When `stage_id is None`, pick the first non-terminal stage via
       `.order_by(Stage.position.asc()).limit(1)` instead of `Stage.position == 0`.
     - If `to_stage.is_lost`, reject (or require non-empty `lost_reason`).
4. In `apps/api/app/leads/routers.py:1016-1046` (`change_lead_pipeline`):
   - Wrap `services.change_pipeline(...)` in `with collect_pending_email_dispatches() as pending:`
     and call `await flush_pending_email_dispatches(pending)` after `await db.commit()`
     (matching `move_stage` at lines 716–755).

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/schemas.py app/leads/services.py app/leads/routers.py` → exit 0.

### Step 5: Match webform column truncation limits & slug cap (`BUG-21`)

1. In `apps/api/app/forms/lead_factory.py:319-322`:
   - Replace uniform `v[:300]` with exact column-matched limits:
     ```python
     _COL_MAX = {"email": 254, "phone": 30, "website": 512, "city": 120, "inn": 20}
     for col, max_len in _COL_MAX.items():
         v = projected.get(col)
         if v:
             lead_kwargs[col] = v[:max_len]
     ```
2. In `apps/api/app/forms/slug.py:71-72`, reduce the base slug cap from `80` to
   `48` so `f"{base[:48]}-{suffix6}"` is at most 55 chars and `f"form:{slug}"`
   always fits inside `leads.source` (`String(60)`) without silent truncation.

**Verify**:
`cd apps/api && python3 -m py_compile app/forms/lead_factory.py app/forms/slug.py` → exit 0.

### Step 6: Harden activity `_SORT_KEY` and cursor decoding (`BUG-24`)

1. In `apps/api/app/activity/services.py:create_activity`, strip `"received_at"`
   from user-supplied `payload_json` (only internal email/inbox ingestion sets it).
2. In `apps/api/app/activity/repositories.py:23-29`, guard the SQL cast with a
   Postgres regex `CASE` (`sa.case((raw_ts.op("~")(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}"), sa.cast(raw_ts, DateTime(timezone=True))), else_=None)`).
3. In `apps/api/app/activity/routers.py:170-190,268-286`, catch `ValueError` from
   cursor decoding and raise `HTTPException(status_code=400, detail="Invalid cursor")`.

**Verify**:
`cd apps/api && python3 -m py_compile app/activity/repositories.py app/activity/routers.py app/activity/services.py` → exit 0.

## Test plan

Create `apps/api/tests/test_bug_031_core_crashes.py`:
- Create `КП-0001` and `КП-0002`, delete `КП-0001`, create a 3rd quote → succeeds as `КП-0003`.
- Quote with negative `unit_price`, `line_discount_pct=150`, or foreign `recipient_contact_id` → 422 / 400.
- Lead with 2 `economic_buyer` contacts moved to stage `position >= 6` → succeeds (no `MultipleResultsFound`).
- `PATCH /leads/{id}/deal` with `deal_quantity=-1` or `200000` or `deal_amount=-5` → 422 (never commits).
- `PATCH /leads/{id}` ignores/rejects `stage_id` and `pipeline_id`; `POST /leads/{id}/pipeline` rejects same `pipeline_id`.
- Public webform submission with 60-char phone and 40-char INN succeeds (truncated safely, no 500); generated slug length `<= 55`.
- `GET /leads/{id}/feed?cursor=not-a-cursor` returns 400; activity with invalid `payload_json.received_at` does not 500 `/feed`.

## Done criteria

- [ ] `cd apps/api && python3 -m py_compile` passes on all modified files
- [ ] `cd apps/api && uv run pytest -q tests/test_bug_031_core_crashes.py` passes (in CI with Postgres)
- [ ] Existing test suite (`tests/test_quotes.py`, `tests/test_public_submit.py`, `tests/test_leads_deal_items.py`, `tests/test_lead_pipeline_change.py` if present) passes
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `031` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- `rg` finds a live frontend call sending `stage_id` or `pipeline_id` to `PATCH /leads/{id}` (report the exact caller before removing those fields from `LeadUpdate`).
- Any existing backend test fails because it relied on `PATCH /leads/{id}` setting `stage_id` directly — update only if clearly a test shortcut, otherwise stop and report.

## Maintenance notes

- If multi-tenant high-concurrency quoting is added later, migrate
  `next_quote_seq` to a dedicated column on `workspaces`; `pg_advisory_xact_lock`
  + `MAX` is safe and race-free for current scale.
- Coordinate `apps/api/app/leads/schemas.py` edits with Plan 030 (`needs_review`).
