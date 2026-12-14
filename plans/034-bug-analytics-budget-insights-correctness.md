# Plan 034: Fix CEO Potential Budget (sale vs rental), stage-dwell threshold, budget suggestions, and Voice/Digest reliability

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/api/app/company/budget.py apps/api/app/company/budget_suggestions.py apps/api/app/company/repositories.py apps/api/app/company/schemas.py apps/api/app/leads/analytics.py apps/api/app/insights/services.py apps/api/app/insights/digest.py apps/api/app/insights/schemas.py tools/voice-worker/voice_worker.py apps/web/components/today/BudgetCard.tsx apps/web/components/lead-card/LeadLeftColumn.tsx apps/web/lib/types.ts`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-36`, `BUG-37`, `BUG-38`, `BUG-39`, `BUG-40`

## Why this matters

Five verified analytics and AI-card bugs distort executive numbers on `/today`
or silently drop nightly AI insights:
1. (`BUG-36`) Regresses Plan 025's product decision («two separate figures:
   sale one-off vs rental MRR»): `company/budget.py` and `BudgetCard.tsx` sum
   one-off sale sums and monthly rental fees into a single `total_amount`,
   per-tier total, and monthly bar, and fail to exclude `assignment_status='deleted'`
   and `won_at`/`lost_at` leads (`company/repositories.py` also omits
   `assignment_status <> 'deleted'`). `LeadLeftColumn.tsx:46-49` unconditionally
   displays `"Сумма сделки"` without `"Аренда в месяц"` / `"/мес"`.
2. (`BUG-37`) `leads/analytics.py:104-105` uses `GREATEST(COALESCE(s.rot_days, 0), 14)`,
   silently flooring every stage's rot threshold at 14 days and hiding stuck
   deals on 8 of 10 default stages (`rot_days` = 3, 5, 7, 10).
3. (`BUG-38`) `budget_suggestions.decide()` writes expired past `close_month`
   values onto leads (even though `_pending_suggestions` hid them in the UI),
   does not exclude archived/`assignment_status='deleted'` leads, and marks
   quantity-only suggestions `accepted` while doing nothing when
   `len(lead.deal_items) > 1`.
4. (`BUG-39`) `insights/services.py:63-73` fetches `LIMIT 60` comments in SQL
   before discarding blank comments in Python; 60 blank comments within 30 days
   permanently starve the entire «Голос клиентов» queue, and `comments_pending`
   over-counts blank and exhausted-failed comments.
5. (`BUG-40`) `insights/digest.py:70-97` stores an empty `CommentDigest` row
   when `accepted == 0`, wiping the CEO's last valid 5-day digest; strict typing
   + `max_length=200` on `BudgetSuggestionIn` (`insights/schemas.py:202-211`)
   causes one malformed LLM field to HTTP 422 and drop the whole nightly batch.

## Current state

- `apps/api/app/company/budget.py:31-40, 112-160` — `_BASE` selects
  `l.deal_amount` without `l.commercial_model`, filters `deleted_at IS NULL AND archived_at IS NULL AND s.is_won = false AND s.is_lost = false`
  (no `assignment_status <> 'deleted'`, no `won_at IS NULL AND lost_at IS NULL`),
  and sums all `deal_amount` together.
- `apps/web/components/lead-card/LeadLeftColumn.tsx:46-49`:
  ```tsx
  <p className={`type-hint text-brand-muted ${lead.priority ? "mt-2.5" : ""}`}>
    Сумма сделки
  </p>
  <p className={`type-card-title ${C.color.text} tabular-nums`}>{formatRub(lead.deal_amount)}</p>
  ```
- `apps/api/app/leads/analytics.py:104-105`:
  `> GREATEST(COALESCE(s.rot_days, 0), 14) * 86400`
- `apps/api/app/company/budget_suggestions.py:242-267` — `decide()` checks only
  `Lead.deleted_at.is_(None)` and writes `sug.close_month` without checking
  `sug.close_month >= date.today().replace(day=1)`.
- `apps/api/app/insights/services.py:63-73, 203-210` — `_COMMENT_WHERE` omits
  `btrim({_COMMENT_TEXT}) <> ''`.
- `apps/api/app/insights/digest.py:70-97` — inserts `CommentDigest` even when
  `accepted == 0`.
- `apps/api/app/insights/schemas.py:202-211` — strict `BudgetSuggestionIn`
  types + `max_length=200`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/company/budget.py app/company/budget_suggestions.py app/company/repositories.py app/company/schemas.py app/leads/analytics.py app/insights/services.py app/insights/digest.py app/insights/schemas.py` | exit 0 |
| API tests | `cd apps/api && TEST_DATABASE_URL=postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_test uv run pytest -q tests/test_company_budget.py tests/test_insights.py tests/test_company.py` | all pass (CI with PG) |
| Web checks | `pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` | all exit 0 |

## Scope

**In scope**:
- `apps/api/app/company/budget.py`
- `apps/api/app/company/budget_suggestions.py`
- `apps/api/app/company/repositories.py`
- `apps/api/app/company/schemas.py`
- `apps/api/app/leads/analytics.py`
- `apps/api/app/insights/services.py`
- `apps/api/app/insights/digest.py`
- `apps/api/app/insights/schemas.py`
- `tools/voice-worker/voice_worker.py`
- `apps/web/components/today/BudgetCard.tsx`
- `apps/web/components/lead-card/LeadLeftColumn.tsx`
- `apps/web/lib/types.ts`
- `apps/web/lib/releases.ts` and `apps/web/app/(app)/guide/page.tsx` (if `BudgetCard` visibly adds a rental MRR line — update guide per `AGENTS.md`)
- Tests under `apps/api/tests/` and `apps/web/`

**Out of scope**:
- `apps/api/app/company/services.py` UTC day-buckets (already tracked in Round-4 backlog `CORRECT-07`)
- `LeadLeftColumn.tsx` `CustomFieldsPanel readOnly` prop (Plan 036)

## Git workflow

- Branch: `fix/034-analytics-budget-insights`
- Commit message: `G1: разделена продажа и аренда в бюджете, починены stage-dwell, подсказки и Голос клиентов`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Separate sale vs rental and exclude rejected/closed leads in `company/budget.py`, `company/repositories.py`, `BudgetCard.tsx`, and `LeadLeftColumn.tsx` (`BUG-36`)

1. In `apps/api/app/company/budget.py`:
   - Select `l.commercial_model` in `_BASE` and add
     `AND l.assignment_status <> 'deleted' AND l.won_at IS NULL AND l.lost_at IS NULL`.
   - Keep `total_amount`, `tiers[].amount`, and `months[]` strictly for
     **non-rental** deals (`COALESCE(commercial_model, 'sale') <> 'rental'`,
     matching `leads/analytics.py:29-41` and Plan 025!), and add
     `rental_mrr` (sum of `deal_amount` where `commercial_model = 'rental'`)
     on the top-level payload (`total_rental_mrr: float = 0.0`) and per tier
     (`rental_mrr: float = 0.0`).
   - Update `apps/api/app/company/schemas.py` and `apps/web/lib/types.ts` with
     `total_rental_mrr` and `rental_mrr` (with default `0`).
   - In `apps/api/app/company/repositories.py` (lines 74, 182, 210, 525, 559, 604),
     add `AND l.assignment_status <> 'deleted'` alongside `deleted_at IS NULL`.
2. In `apps/web/components/today/BudgetCard.tsx`:
   - Display `total_rental_mrr` as a separate secondary figure (e.g.
     `+ {formatRub(data.total_rental_mrr)}/мес аренда`) whenever
     `data.total_rental_mrr > 0` (matching Plan 025's `/forecast` display).
3. In `apps/web/components/lead-card/LeadLeftColumn.tsx:46-49`:
   - Match `LeadInfoBlock.tsx:216-231`: show `"Аренда в месяц"` and
     `${formatRub(lead.deal_amount)}/мес` when `lead.commercial_model === "rental"`.

**Verify**:
`cd apps/api && python3 -m py_compile app/company/budget.py app/company/repositories.py app/company/schemas.py && pnpm --filter web run typecheck` → exit 0.

### Step 2: Fix `stage-dwell` stuck threshold SQL (`BUG-37`)

1. In `apps/api/app/leads/analytics.py:104-105`, replace
   `GREATEST(COALESCE(s.rot_days, 0), 14) * 86400` with
   `COALESCE(NULLIF(s.rot_days, 0), 14) * 86400`.

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/analytics.py` → exit 0.

### Step 3: Guard expired `close_month`, archived leads, and multi-item quantity in `budget_suggestions.py` (`BUG-38`)

1. In `apps/api/app/company/budget_suggestions.py:241-267` (`decide`):
   - Add `Lead.archived_at.is_(None)` and `Lead.assignment_status != "deleted"`
     and `.with_for_update()` when loading `lead`.
   - Before writing `lead.expected_close_month = sug.close_month`, require
     `sug.close_month >= date.today().replace(day=1)`.
2. In `apps/api/app/company/budget.py:69` (`_pending_suggestions`), also mask
   `quantity` to `NULL` when `jsonb_array_length(l.deal_items) > 1` (so the UI
   never offers a quantity suggestion that `decide()` cannot safely apply).

**Verify**:
`cd apps/api && python3 -m py_compile app/company/budget.py app/company/budget_suggestions.py` → exit 0.

### Step 4: Fix blank-comment queue starvation in `insights/services.py` (`BUG-39`)

1. In `apps/api/app/insights/services.py`:
   - Add `AND btrim({_COMMENT_TEXT}) <> ''` to `_COMMENT_WHERE` (check whether
     `digest.py` imports `_COMMENT_WHERE` — yes, line 18, and blank comments
     are already skipped in Python in `digest.py:55,73,112`, so adding it to
     `_COMMENT_WHERE` cleans up both).
   - In `voice()` (`:205`), count `pending` as:
     `count(*) FILTER (WHERE s.activity_id IS NULL OR (s.status = 'failed' AND s.attempts < :max_attempts))`
     so exhausted failures don't stay "pending" forever.

**Verify**:
`cd apps/api && python3 -m py_compile app/insights/services.py` → exit 0.

### Step 5: Protect last good digest and make `BudgetSuggestionIn` lenient (`BUG-40`)

1. In `apps/api/app/insights/digest.py:70-97` (`store_digest`):
   - Validate `period_from < period_to` and `(period_to - period_from) <= timedelta(days=31)`
     (raise `ValueError` → 400 if violated).
   - If `accepted == 0` AND `len(allowed) > 0` (meaning comments existed in the
     period, yet the worker produced zero valid lines), do NOT insert an empty
     `CommentDigest` row — return `{"accepted": 0, "dropped": dropped}` so the
     previous valid digest remains visible and `stale` flags the outage.
2. In `apps/api/app/insights/schemas.py:202-211` and `budget_suggestions.py`:
   - Make `BudgetSuggestionIn` accept lenient types (`lead_id: str | UUID`,
     `amount: Any = None`, `quantity: Any = None`, `close_month: Any = None`,
     `quote: str | None = None`) and drop `max_length=200` (or raise to 1000)
     on `BudgetSuggestionsIn.items`, validating/coercing per item inside
     `store_suggestions()` (so 1 malformed LLM item increments `dropped` instead
     of 422-ing the whole batch).
   - In `tools/voice-worker/voice_worker.py:258`, chunk suggestion posts in
     batches of 100 items.

**Verify**:
`cd apps/api && python3 -m py_compile app/insights/digest.py app/insights/schemas.py app/company/budget_suggestions.py && python3 -m py_compile ../../tools/voice-worker/voice_worker.py && pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` → all exit 0.

## Test plan

- Backend (`apps/api/tests/test_bug_034_analytics_insights.py`):
  1. `company_budget`: 1 sale deal (`1_000_000`) + 1 rental deal (`30_000`) + 1 `assignment_status='deleted'` deal (`500_000`) → `total_amount == 1_000_000`, `total_rental_mrr == 30_000`, rejected deal excluded.
  2. `stage_dwell_summary`: lead stuck 6 days on stage with `rot_days=5` counts as `stuck_count == 1`.
  3. `budget_suggestions.decide`: past `close_month` is NOT written onto `lead.expected_close_month`; archived lead returns `None`.
  4. `insights.pending_comments`: 70 blank comments + 1 real comment with `limit=60` still returns the 1 real comment.
  5. `insights.store_digest`: all-dropped batch when period has real comments does NOT overwrite the previous valid `CommentDigest`.
  6. `POST /worker/v1/insights/budget-suggestions`: 1 bad item (`close_month="2027-03"`) + 1 valid item returns 200 with `stored=1, dropped=1`.
- Frontend (`apps/web/components/lead-card/LeadLeftColumn.test.tsx`, `apps/web/components/today/BudgetCard.test.tsx`):
  1. `LeadLeftColumn` shows `"Аренда в месяц"` and `"/мес"` for `commercial_model === "rental"`.
  2. `BudgetCard` renders `total_rental_mrr` separately when `> 0`.

## Done criteria

- [ ] `cd apps/api && python3 -m py_compile` passes on all modified Python files
- [ ] `cd apps/api && uv run pytest -q tests/test_bug_034_analytics_insights.py` passes (in CI with Postgres)
- [ ] `pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` exits 0
- [ ] `apps/web/app/(app)/guide/page.tsx` and `apps/web/lib/releases.ts` updated if `BudgetCard` visibly adds rental MRR
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `034` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- `apps/api/tests/test_company_budget.py` explicitly tests a different rental aggregation policy than Plan 025 (stop and check with the product owner before changing expected numbers).
- `leads.deal_items` in local test metadata is `JSON` rather than `JSONB` (see Plan 037 `INFRA-05` — use `json_array_length(l.deal_items::json)` or align `deal_items` to `JSONB` first).

## Maintenance notes

- If Plan 037 hasn't yet unified `leads.deal_items` to `JSONB` in `leads/models.py`,
  `jsonb_array_length(l.deal_items::jsonb)` works on both `json` (CI `create_all`)
  and `jsonb` (production Alembic) columns.
