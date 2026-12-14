# Plan 035: Fix Telegram message drops, Gmail outbound/backfill storms, Automation UUID conditions & test-fire, and WebForms bugs

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/api/app/inbox/adapters/telegram.py apps/api/app/inbox/processor.py apps/api/app/inbox/sync.py apps/api/app/inbox/matcher.py apps/api/app/automation_builder/condition.py apps/api/app/automation_builder/services.py apps/api/app/automation_builder/routers.py apps/api/app/forms/lead_factory.py apps/api/app/forms/embed.py apps/api/app/forms/public_routers.py apps/api/app/forms/repositories.py apps/api/app/forms/services.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED
- **Depends on**: coordinate with Plan 031 (`forms/lead_factory.py`), Plan 029 (`forms/public_routers.py`), and Plan 032 (`inbox/processor.py`, `automation_builder/services.py`)
- **Category**: bug
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-41`, `BUG-42`, `BUG-43`, `BUG-44`

## Why this matters

Four high-impact bugs break customer messaging channels, automation rules, and
website lead forms:
1. (`BUG-41`) `TelegramAdapter` sets `external_id = f"tg_{message_id}"` without
   `chat_id`. Telegram `message_id` is sequential per chat (1, 2, 3…), while
   `inbox_messages` deduplicates globally on `(channel, external_id)` — so
   Customer B's messages silently collide with Customer A's and are **dropped
   forever**.
2. (`BUG-42`) Gmail sync routes outbound `SENT` emails using `from_email` (the
   manager's own address), spawning bogus leads/contacts for the manager;
   6-month historical backfill fires live `inbox_match` automations (sending
   real emails!) and hundreds of phone push notifications; workspace-level
   connections (`user_id=None`) pass `"None"` into `UUID(...)` and crash;
   `matcher.py` attaches emails to trashed/archived leads.
3. (`BUG-43`) `automation_builder/condition.py` compares `UUID == str` (always
   `False` in Python), so every automation rule filtering on `stage_id` or
   `pipeline_id` is completely broken (`eq`/`in` never fire, `neq` always
   fires). Also `POST /api/automations/{id}/test` omits the email dispatch
   collector (silently dropping test emails) and runs `http_request`
   synchronously before commit (Plan 021 omission).
4. (`BUG-44`) On repeat webform submissions, `lead_factory.py` unconditionally
   inserts a duplicate `Contact` and overwrites the lead's original UTM
   attribution; `embed.py` sets `novalidate` without calling `reportValidity()`
   and the server never enforces `required` fields; `submissions_count`
   increment is non-atomic; `update_form` ignores all `None` values so
   nullable fields (`default_assignee_id`, `redirect_url`, `notify_email`,
   etc.) can never be cleared back to `null`.

## Current state

- `apps/api/app/inbox/adapters/telegram.py:79, 147`:
  `external_id = f"tg_{message_id}"` and `return f"tg_{tg_message_id}"`.
- `apps/api/app/inbox/processor.py:423-497, 519-549, 612` &
  `apps/api/app/inbox/sync.py:100-114` & `apps/api/app/inbox/matcher.py:89-124`.
- `apps/api/app/automation_builder/condition.py:37-38, 54-78`:
  `lhs == rhs`, `lhs != rhs`, `lhs in rhs` with no `UUID -> str` coercion.
- `apps/api/app/automation_builder/routers.py:285-326` & `services.py:1601-1737`:
  `test_fire` runs without `collect_pending_email_dispatches()` and executes
  step-0 `http_request` inside the DB transaction.
- `apps/api/app/forms/lead_factory.py:335-361` — creates `Contact` and
  overwrites `utm_*_id` even when `existing is not None`.
- `apps/api/app/forms/embed.py:44, 103-119` — `form.setAttribute("novalidate", "novalidate")`
  without `form.reportValidity()`.
- `apps/api/app/forms/repositories.py:84-91` — Python-side
  `form.submissions_count = (form.submissions_count or 0) + 1`.
- `apps/api/app/forms/services.py:209-216` — `if v is None and k != "is_active": continue`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/inbox/adapters/telegram.py app/inbox/processor.py app/inbox/sync.py app/inbox/matcher.py app/automation_builder/condition.py app/automation_builder/services.py app/automation_builder/routers.py app/forms/lead_factory.py app/forms/embed.py app/forms/public_routers.py app/forms/repositories.py app/forms/services.py` | exit 0 |
| API tests | `cd apps/api && uv run pytest -q tests/test_inbox_matcher.py tests/test_inbox_services.py tests/test_automations.py tests/test_webforms.py tests/test_public_submit.py` | all pass |

## Scope

**In scope**:
- `apps/api/app/inbox/adapters/telegram.py`
- `apps/api/app/inbox/processor.py`
- `apps/api/app/inbox/sync.py`
- `apps/api/app/inbox/matcher.py`
- `apps/api/app/automation_builder/condition.py`
- `apps/api/app/automation_builder/services.py`
- `apps/api/app/automation_builder/routers.py`
- `apps/api/app/forms/lead_factory.py`
- `apps/api/app/forms/embed.py`
- `apps/api/app/forms/public_routers.py`
- `apps/api/app/forms/repositories.py`
- `apps/api/app/forms/services.py`
- Tests under `apps/api/tests/`

**Out of scope**:
- `inbox/message_services.py` IDOR (Plan 028) and phone-match query refactor (Plan 003)
- `forms/lead_factory.py` column truncation limits (Plan 031)
- `forms/public_routers.py` email HTML escaping (Plan 029)

## Git workflow

- Branch: `fix/035-channels-automations-webforms`
- Commit message: `G1: починены Telegram dedup, Gmail-синхронизация, условия автоматизаций и веб-формы`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Scope Telegram `external_id` by `chat_id` (`BUG-41`)

1. In `apps/api/app/inbox/adapters/telegram.py`:
   - Line 79 (`parse_webhook`):
     `external_id = f"tg_{sender_id}_{message_id}" if (message_id is not None and sender_id is not None) else (f"tg_{message_id}" if message_id is not None else None)`
   - Line 147 (`send`):
     `return f"tg_{msg.recipient_id}_{tg_message_id}"`

**Verify**:
`cd apps/api && python3 -m py_compile app/inbox/adapters/telegram.py` → exit 0.

### Step 2: Fix Gmail outbound routing, history-backfill storms, `user_id=None`, and trashed/archived matching (`BUG-42`)

1. In `apps/api/app/inbox/processor.py` and `apps/api/app/inbox/sync.py`:
   - Add `backfill: bool = False` parameter to `process_message(...)` and pass
     `backfill=True` from `history_sync_for_user` (`sync.py:100-114`).
   - When `backfill=True`: suppress `safe_notify(kind="email_inbound")`,
     suppress `safe_evaluate_trigger("inbox_match", ...)`, and suppress
     `auto_create_lead_from_email` dispatch (historical emails still attach to
     known leads for context without firing live outbound automations or push
     storms).
   - When `direction == "outbound"`:
     - Route/match using `to_emails` (external recipients), NEVER `from_email`
       (the manager's own mailbox).
     - Never dispatch `auto_create_lead_from_email` for outbound messages and
       never call `_ensure_contact_for_email(from_email)` on outbound messages.
   - At line 612, only pass `str(user_id)` when `user_id is not None` (pass
     `None` otherwise, and handle `channel_user_id is None` in `scheduled/jobs.py:96`).
2. In `apps/api/app/inbox/matcher.py:89-124` and `processor.py:324-330`:
   - Add `Lead.deleted_at.is_(None)` and `Lead.archived_at.is_(None)` to all
     lead lookup queries.

**Verify**:
`cd apps/api && python3 -m py_compile app/inbox/processor.py app/inbox/sync.py app/inbox/matcher.py` → exit 0.

### Step 3: Fix Automation `UUID == str` conditions and `test_fire` dispatch/deferral (`BUG-43`)

1. In `apps/api/app/automation_builder/condition.py`:
   - Normalize `uuid.UUID` values to `str` inside `_resolve` (or `_check_op`):
     ```python
     if isinstance(lhs, uuid.UUID):
         lhs = str(lhs)
     if isinstance(rhs, uuid.UUID):
         rhs = str(rhs)
     elif isinstance(rhs, (list, tuple)):
         rhs = [str(x) if isinstance(x, uuid.UUID) else x for x in rhs]
     ```
2. In `apps/api/app/automation_builder/routers.py:285-326` (`test_fire_automation_endpoint`):
   - Wrap `await svc.test_fire(...)` in `with collect_pending_email_dispatches() as pending:`
     and call `await flush_pending_email_dispatches(pending)` after `await db.commit()`.
3. In `apps/api/app/automation_builder/services.py:1601-1737` (`test_fire`):
   - Apply the same step-0 `http_request` deferral as `_evaluate_trigger_inner`
     (`services.py:663, 683, 729-744`) so webhooks fire via the Celery
     `AutomationStepRun` worker after commit with a deterministic
     `idempotency_key`, not synchronously inside `begin_nested()`.

**Verify**:
`cd apps/api && python3 -m py_compile app/automation_builder/condition.py app/automation_builder/services.py app/automation_builder/routers.py` → exit 0.

### Step 4: Fix WebForm dedup Contact/UTM overwrite, required validation, atomic counter, and nullable `update_form` (`BUG-44`)

1. In `apps/api/app/forms/lead_factory.py:335-361`:
   - For `Contact` creation: use `sub_email = projected.get("email")` and
     `sub_phone = projected.get("phone")`. When `existing is not None`, check
     whether a `Contact` on `existing.id` already has the same normalized email
     or E.164 phone before inserting a new `Contact`.
   - For UTM stamping: only write `utm_source_id`/`utm_medium_id`/`utm_campaign_id`
     when `existing is None` (or when `lead.utm_source_id is None`).
2. In `apps/api/app/forms/embed.py:103-119`:
   - At the start of the `submit` listener (after `e.preventDefault()`), run
     `if (!form.reportValidity()) return;` so browser required/email validation
     actually runs before `fetch(...)`.
3. In `apps/api/app/forms/public_routers.py:265-350`:
   - Validate submitted payload against `form.fields_json`: for every field
     with `field.get("required") is True`, verify `str(payload.get(key) or "").strip()`
     is non-empty; return HTTP 422 with the missing field label(s) otherwise.
     (Only enforce when `form.fields_json` is non-empty and request is not a
     minimal S2S payload — check existing `tests/test_public_submit.py` first so
     we don't break S2S tests!)
4. In `apps/api/app/forms/repositories.py:84-91`:
   - Replace Python increment with atomic SQL:
     `await session.execute(update(WebForm).where(WebForm.id == form.id).values(submissions_count=WebForm.submissions_count + 1))`.
5. In `apps/api/app/forms/services.py:209-216` (`update_form`):
   - Because `routers.py:285` already uses `payload.model_dump(exclude_unset=True)`,
     define an explicit set of clearable nullable columns
     (`_NULLABLE_FORM_FIELDS = {"target_pipeline_id", "target_stage_id", "redirect_url", "default_assignee_id", "notify_email", "source_label", "autoreply_subject", "autoreply_body"}`)
     and allow `v is None` for keys in `_NULLABLE_FORM_FIELDS`.

**Verify**:
`cd apps/api && python3 -m py_compile app/forms/lead_factory.py app/forms/embed.py app/forms/public_routers.py app/forms/repositories.py app/forms/services.py` → exit 0.

## Test plan

Create `apps/api/tests/test_bug_035_channels_automations_forms.py`:
- Two Telegram inbound webhooks with `message_id=1` from different `chat_id`s produce distinct `external_id`s (`tg_100_1` vs `tg_200_1`) and both persist.
- Gmail `process_message(..., backfill=True)` attaches email without calling `safe_notify` or `safe_evaluate_trigger`; outbound email matches `to_emails` and never triggers `auto_create_lead_from_email` on `from_email`.
- `automation_builder.condition.evaluate` with `{"all": [{"field": "stage_id", "op": "eq", "value": str(stage_id)}]}` returns `True` when `lead.stage_id == stage_id` (UUID object) and `False` otherwise; `in` and `neq` likewise.
- Repeat webform submission for existing email does NOT create a second identical `Contact` and does NOT overwrite `lead.utm_source_id`.
- `update_form` with `{"default_assignee_id": None, "redirect_url": None}` clears both columns to `None`.
- `submit_form` rejects missing `required: true` field with 422.

## Done criteria

- [ ] `cd apps/api && python3 -m py_compile` passes on all modified files
- [ ] `cd apps/api && uv run pytest -q tests/test_bug_035_channels_automations_forms.py tests/test_inbox_matcher.py tests/test_inbox_services.py tests/test_automations.py tests/test_webforms.py tests/test_public_submit.py` passes
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `035` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- `tests/test_public_submit.py` submits S2S payloads that omit form-builder `fields_json` required keys (if S2S forms with `ingest_token` use freeform payloads rather than `fields_json`, only enforce `fields_json` required checks when `not form.ingest_token` or confirm expected behavior before changing).
- Changing `TelegramAdapter` `external_id` format breaks an existing Telegram test asserting literal `"tg_42"` — inspect and update only tests verifying the adapter format.

## Maintenance notes

- Existing `inbox_messages` rows from Telegram with old `tg_<id>` format remain
  readable; new messages use `tg_<chat_id>_<id>` with no migration needed.
- `test_fire` deferring step-0 `http_request` means the UI test-fire modal will
  see `scheduled` / `pending` instead of synchronous response status — verify
  `apps/web/components/automations/` renders that cleanly.
