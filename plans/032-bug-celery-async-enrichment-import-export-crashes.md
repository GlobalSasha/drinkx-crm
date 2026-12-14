# Plan 032: Fix Celery event-loop, async `MissingGreenlet`, export `Decimal`, and `base_update` crashes

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/api/app/enrichment/orchestrator.py apps/api/app/enrichment/sources/cache.py apps/api/app/import_export/redis_bytes.py apps/api/app/automation_builder/dispatch.py apps/api/app/automation_builder/services.py apps/api/app/inbox/processor.py apps/api/app/scheduled/jobs.py apps/api/app/import_export/diff_engine.py apps/api/app/import_export/exporters.py apps/api/app/base_update/services.py apps/api/app/base_update/orchestrator.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED
- **Depends on**: none
- **Category**: bug
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-25`, `BUG-26`, `BUG-27`, `BUG-28`, `BUG-29`, `BUG-30`

## Why this matters

Six verified production bugs crash background jobs, AI enrichment, exports,
bulk updates, and `.md` base imports:
1. (`BUG-25`) In `enrichment/orchestrator.py:950-988`, `await db.rollback()`
   expires `lead` and `run`; line 965 immediately reads `lead.assigned_to`,
   raising `MissingGreenlet` BEFORE `db.commit()`, so every failed enrichment
   (including PR #285 `NO_SOURCES_ERROR`) never persists `status='failed'` and
   stays stuck in `running` for 5 minutes.
2. (`BUG-26`) `@lru_cache(maxsize=1)` async Redis clients (`cache.py`,
   `redis_bytes.py`) and the global pooled `get_session_factory()` in
   `automation_builder/dispatch.py:142` are reused across closed `asyncio.run()`
   event loops in Celery workers. Starting from Task #2 in a worker child, they
   crash with `RuntimeError: Event loop is closed`, causing Plan 011's
   fail-closed AI budget guard to block all nightly enrichments and
   `base_update_extract` jobs, crashing exports #2+, and stranding email
   delivery status at `pending`.
3. (`BUG-27`) `scheduled/jobs.py` reads expired ORM attributes (`job.id`,
   `job.failed += 1`, `job.processed += 1`) right after `await session.rollback()`
   in `bulk_import_run` & `run_bulk_update`, and commits failure audit rows
   WITHOUT rolling back aborted transactions first in `_run`, `_run_export`,
   and `_run_gmail_history_sync` — stranding jobs in `running` forever.
4. (`BUG-28`) `import_export/diff_engine.py:507-552` loads `Lead` via
   `session.get()` without `selectinload(Lead.contacts)`, crashing 100% of
   bulk-update YAML contact additions/updates with `MissingGreenlet` (and
   matching trashed/archived leads in `_batch_load_candidates`).
5. (`BUG-29`) `import_export/exporters.py:104` leaves `deal_amount` as a raw
   `Decimal`, crashing 100% of JSON and YAML exports (`TypeError` /
   `RepresenterError`) whenever any exported lead has a non-empty `deal_amount`.
6. (`BUG-30`) `base_update/services.py:262-263,372-373` passes invalid kwargs
   `"telegram"`/`"linkedin"` (instead of `"telegram_url"`/`"linkedin_url"`) to
   `Contact(...)`, crashing 100% of `.md` cards that have contacts; `R_MANUAL`
   at lines 481–486 sets `contact_id = cf.resolved_value` AND `value = cf.resolved_value`;
   `base_update/orchestrator.py:122-145` has no per-group savepoint.

## Current state

- `apps/api/app/enrichment/orchestrator.py:950-988`:
  ```python
  try:
      await db.rollback()
  except Exception:
      pass
  run.status = "failed"
  ...
  if lead is not None and lead.assigned_to is not None:  # MissingGreenlet!
  ```
- `apps/api/app/enrichment/sources/cache.py:20-23` and
  `apps/api/app/import_export/redis_bytes.py:24-30` — both use
  `@lru_cache(maxsize=1)` around `redis.asyncio.from_url(...)`.
- `apps/api/app/automation_builder/dispatch.py:142` — calls
  `factory = get_session_factory()` (pooled `AsyncEngine` from `app/db.py`),
  even when invoked inside Celery `asyncio.run(...)`.
- `apps/api/app/scheduled/jobs.py:921-932, 1095-1100, 1319-1333, 1380-1391, 1465-1476`.
- `apps/api/app/import_export/diff_engine.py:84-87, 507-552` — `session.get(Lead, ...)`
  followed by `lead.contacts`.
- `apps/api/app/import_export/exporters.py:104, 150, 154`:
  `"deal_amount": getattr(lead, "deal_amount", "") or ""` → `json.dumps` / `yaml.safe_dump`.
- `apps/api/app/base_update/services.py:262-263, 372-373, 481-486` and
  `apps/api/app/base_update/orchestrator.py:122-145`.
- **Conventions to match**:
  - `apps/api/app/scheduled/jobs.py:_build_task_engine_and_factory` shows the
    NullPool per-task engine pattern for Celery `asyncio.run(...)`.
  - `apps/api/app/base_update/orchestrator.py:_mark_job_failed` shows the
    rollback → re-fetch → commit failure-recording pattern.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/enrichment/orchestrator.py app/enrichment/sources/cache.py app/import_export/redis_bytes.py app/automation_builder/dispatch.py app/scheduled/jobs.py app/import_export/diff_engine.py app/import_export/exporters.py app/base_update/services.py app/base_update/orchestrator.py` | exit 0 |
| API tests | `cd apps/api && uv run pytest -q tests/test_exporters.py tests/test_bulk_update.py tests/test_enrichment_orchestrator.py tests/base_update/` | all pass |

## Scope

**In scope**:
- `apps/api/app/enrichment/orchestrator.py`
- `apps/api/app/enrichment/sources/cache.py`
- `apps/api/app/import_export/redis_bytes.py`
- `apps/api/app/automation_builder/dispatch.py`
- `apps/api/app/automation_builder/services.py` (pass Celery `session_factory` to `flush_pending_email_dispatches`)
- `apps/api/app/inbox/processor.py` (pass Celery `session_factory` to `flush_pending_email_dispatches`)
- `apps/api/app/scheduled/jobs.py`
- `apps/api/app/import_export/diff_engine.py`
- `apps/api/app/import_export/exporters.py`
- `apps/api/app/base_update/services.py`
- `apps/api/app/base_update/orchestrator.py`
- Tests under `apps/api/tests/`

**Out of scope**:
- `exporters.py:_md_filename` ZipSlip fix (Plan 029)
- `inbox/processor.py` outbound email routing & history backfill flood (Plan 035)
- `enrichment/sanitize.py` prompt fence (Plan 029)

## Git workflow

- Branch: `fix/032-celery-async-enrichment-import-export`
- Commit message: `G1: починены падения Celery, AI-обогащения, экспорта и base_update`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Fix `MissingGreenlet` in `enrichment/orchestrator.py` failure path (`BUG-25`)

1. Immediately after loading `lead` (around line 694) and creating/loading `run`,
   snapshot plain Python scalars:
   `lead_id_val = lead.id`, `lead_ws_id = lead.workspace_id`,
   `lead_assigned_to = lead.assigned_to`, `lead_company_name = lead.company_name`,
   `run_id_val = run.id`.
2. In the `except Exception as exc:` block (lines 950–988):
   - Call `await db.rollback()`.
   - Re-fetch `failed_run = await db.get(EnrichmentRun, run_id_val)` (never read
     attributes on the expired `lead` or `run` objects).
   - Update `failed_run.status = "failed"`, `failed_run.error`, `duration_ms`,
     `finished_at`.
   - Use the scalar snapshots (`lead_ws_id`, `lead_assigned_to`,
     `lead_company_name`, `lead_id_val`) for the nested `notify(...)` call.
   - Commit cleanly.

**Verify**:
`cd apps/api && python3 -m py_compile app/enrichment/orchestrator.py` → exit 0.

### Step 2: Fix closed-event-loop async Redis and DB pool reuse in Celery (`BUG-26`)

1. In `apps/api/app/enrichment/sources/cache.py` and
   `apps/api/app/import_export/redis_bytes.py`:
   - Replace `@lru_cache(maxsize=1)` with a loop-keyed `WeakKeyDictionary` (from
     `weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, redis_asyncio.Redis]`)
     so each running event loop (`asyncio.get_running_loop()`) gets its own
     Redis client and closed Celery loops are automatically garbage-collected
     without leaking or throwing `Event loop is closed`.
   - Keep `get_redis.cache_clear()` / `get_bytes_redis.cache_clear()` compatibility
     helpers if any test calls `.cache_clear()` (grep `cache_clear` in
     `apps/api/tests/` first!).
2. In `apps/api/app/automation_builder/dispatch.py:142`:
   - Add optional `session_factory=None` parameter to
     `flush_pending_email_dispatches(pending, *, session_factory=None)`.
   - Default to `get_session_factory()` for FastAPI requests; pass the
     NullPool per-task `session_factory` from Celery call sites in
     `automation_builder/services.py:1401` and `inbox/processor.py:563`.

**Verify**:
`cd apps/api && python3 -m py_compile app/enrichment/sources/cache.py app/import_export/redis_bytes.py app/automation_builder/dispatch.py app/automation_builder/services.py app/inbox/processor.py` → exit 0.

### Step 3: Fix `MissingGreenlet` & `PendingRollbackError` in `scheduled/jobs.py` (`BUG-27`)

1. In `_run_bulk_update` (`jobs.py:905-955`) and `_run_bulk_import`
   (`jobs.py:1310-1356`):
   - Keep `succeeded`, `failed`, `processed` as local Python ints (initialized
     from `job` before the loop) and `job_id` as a local UUID.
   - Wrap each row's work in `async with session.begin_nested():` (SAVEPOINT)
     so a row error rolls back only the savepoint without expiring `job`.
   - In the outer `except Exception as exc:` handler, call
     `await session.rollback()`, re-fetch `job = await session.get(ImportJob, job_id)`,
     set `job.status = ImportJobStatus.failed.value`, `job.error_summary`,
     `job.finished_at`, and `await session.commit()`.
2. In `_run` (`:1465-1476`), `_run_gmail_history_sync` (`:1380-1391`), and
   `_run_export` (`:1095-1100`):
   - Call `await session.rollback()` BEFORE re-fetching the `ScheduledJob` /
     `ExportJob` row by ID, setting `status="failed"` + `error`, and committing.

**Verify**:
`cd apps/api && python3 -m py_compile app/scheduled/jobs.py` → exit 0.

### Step 4: Eager-load `Lead.contacts` in `diff_engine.py` and convert `Decimal` in `exporters.py` (`BUG-28`, `BUG-29`)

1. In `apps/api/app/import_export/diff_engine.py`:
   - In `apply_diff_item` (`:507`), replace `session.get(Lead, UUID(item.lead_id))`
     with `select(Lead).options(selectinload(Lead.contacts)).where(Lead.id == UUID(item.lead_id), Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None), Lead.archived_at.is_(None))`.
   - In `_batch_load_candidates` (`:84-87`), add `Lead.deleted_at.is_(None)`
     and `Lead.archived_at.is_(None)`.
2. In `apps/api/app/import_export/exporters.py:104`:
   - Convert `Decimal` safely:
     ```python
     raw_amount = getattr(lead, "deal_amount", None)
     deal_amount = float(raw_amount) if raw_amount is not None else ""
     ```
     (Check if `fit_score` on line 114 also returns `Decimal` and convert
     similarly if `_isoformat` doesn't handle `Decimal`.)

**Verify**:
`cd apps/api && python3 -m py_compile app/import_export/diff_engine.py app/import_export/exporters.py` → exit 0.

### Step 5: Fix `base_update` Contact kwargs, `R_MANUAL` contact_id, and savepoints (`BUG-30`)

1. In `apps/api/app/base_update/services.py:262-263` and `372-373`:
   - Rename `"telegram": ctc.telegram` → `"telegram_url": ctc.telegram`
   - Rename `"linkedin": ctc.linkedin` → `"linkedin_url": ctc.linkedin`
2. In `apps/api/app/base_update/services.py` (where `C_CONTACT_MISMATCH` conflicts
   are created and in `_decide_apply` lines 481–486):
   - Store the target `contact_id` in `candidates_json` (e.g.
     `{"base_contact_id": str(existing_contact.id), ...}`) when creating the
     `C_CONTACT_MISMATCH` conflict row.
   - In `_decide_apply` for `R_MANUAL`, read `contact_id` from
     `cf.candidates_json` (falling back safely if missing) and use
     `cf.resolved_value` ONLY as the new field `value`.
3. In `apps/api/app/base_update/orchestrator.py:122-145`:
   - Wrap each group's `svc.apply_record(...)` in `async with db.begin_nested():`
     so a failure on one record does not abort the transaction for subsequent
     records.

**Verify**:
`cd apps/api && python3 -m py_compile app/base_update/services.py app/base_update/orchestrator.py` → exit 0.

## Test plan

Create `apps/api/tests/test_bug_032_workers_and_exports.py`:
- `test_get_redis_and_bytes_redis_survive_two_sequential_asyncio_run_loops` (runs two `asyncio.run(...)` calls sequentially and asserts distinct clients without `Event loop is closed`).
- `test_export_json_and_yaml_with_decimal_deal_amount` (lead stub with `deal_amount=Decimal("1629000.50")` exports cleanly to JSON and YAML).
- `test_enrichment_failure_commits_failed_status_after_rollback` (mock/DB session where `rollback()` expires ORM objects, verifies `run.status == "failed"` commits without `MissingGreenlet`).
- `test_diff_engine_contacts_add_and_update_with_real_async_session` (DB test verifying `contacts.add` / `contacts.update_by_email` do not raise `MissingGreenlet` and skip trashed/archived leads).
- `test_base_update_creates_contact_with_telegram_and_linkedin_urls` (verifies no `TypeError` and `telegram_url`/`linkedin_url` populated; plus `C_CONTACT_MISMATCH` + `R_MANUAL` updates the right contact's field).

## Done criteria

- [ ] `cd apps/api && python3 -m py_compile` passes on all modified files
- [ ] `cd apps/api && uv run pytest -q tests/test_bug_032_workers_and_exports.py tests/test_exporters.py tests/test_bulk_update.py tests/base_update/` passes
- [ ] `grep -n '"telegram":\|"linkedin":' apps/api/app/base_update/services.py` returns no matches
- [ ] `grep -n "@lru_cache" apps/api/app/enrichment/sources/cache.py apps/api/app/import_export/redis_bytes.py` returns no matches
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `032` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- `C_CONTACT_MISMATCH` conflict rows in `base_update/services.py` use a schema consumed by `apps/web/components/settings/ConflictCard.tsx` that would break if a new key is added to `candidates_json` (inspect `ConflictCard.tsx` before changing `candidates_json`).
- Any test patches `get_redis.cache_clear()` and breaks when switching to `WeakKeyDictionary` (provide a `.cache_clear` attribute on the wrapper or update the test).

## Maintenance notes

- Never cache async I/O clients (`redis.asyncio`, `httpx.AsyncClient`, SQLAlchemy
  pooled engines) in process-global `@lru_cache` when shared between FastAPI
  and Celery `asyncio.run(...)` tasks.
- Always snapshot ORM scalar attributes before calling `await db.rollback()`.
