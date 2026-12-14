# Plan 029: Enforce company/forms access control, escape notification HTML, and close prompt/SSRF/ZipSlip gaps

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/api/app/companies/routers.py apps/api/app/companies/repositories.py apps/api/app/companies/services.py apps/api/app/companies/merge.py apps/api/app/forms/routers.py apps/api/app/forms/inbox.py apps/api/app/forms/public_routers.py apps/api/app/enrichment/sanitize.py apps/api/app/enrichment/orchestrator.py apps/api/app/scheduled/jobs.py apps/api/app/inbox/message_tasks.py apps/api/app/lead_agent/prompts.py apps/api/app/import_export/exporters.py apps/api/app/auth/jwt.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED
- **Depends on**: none
- **Category**: security
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-07`, `BUG-08`, `BUG-09`, `BUG-10`, `BUG-11`

## Why this matters

Five verified authorization and injection bugs bypass workspace role isolation
and defense-in-depth protections:
1. (`BUG-07`) `GET /companies/{id}` returns every colleague's leads, pool leads,
   trashed/merged leads, contacts PII, and full email/comment bodies to any
   manager; `PATCH`, `DELETE`, and `POST /companies/{src}/merge-into/{dst}` lack
   role gates, letting any manager unilaterally archive or merge companies and
   rewrite colleagues' deals.
2. (`BUG-08`) `GET /api/forms/inbox` and `GET /api/forms/analytics` use plain
   `current_user`, exposing all incoming website leads (including colleagues'
   leads and pool leads even when `can_access_lead_pool=False`) and workspace
   channel analytics to any manager.
3. (`BUG-09`) `forms/public_routers.py:246-250` interpolates unauthenticated
   `lead.company_name` and `channel` directly into HTML notification emails
   without `html.escape`, enabling phishing HTML injection from public forms.
4. (`BUG-10`) Plan 014's prompt-injection fence in `enrichment/sanitize.py`
   closes with `"«/UNTRUSTED:{label}»"` but only escapes `"«/UNTRUSTED»"`
   (missing `:label`), so `"«/UNTRUSTED:web»"` escapes the fence completely;
   RSS titles, `auto_create_lead_from_email`, call transcripts, and `lead_agent`
   lead context are also interpolated without `wrap_untrusted`.
5. (`BUG-11`) `transcribe_call_async` downloads `msg.media_url` with no SSRF
   check or byte cap; `export_md_zip` builds `f"{inn}.md"` without sanitizing
   path separators (ZipSlip); `auth/jwt.py:_key_for_kid` triggers an unthrottled
   HTTPS JWKS fetch to Supabase on every forged unknown `kid`.

## Current state

- `apps/api/app/companies/routers.py:59-225` — `get_company_card`, `update`,
  `archive`, `merge_into` all use `Depends(current_user)`.
- `apps/api/app/companies/repositories.py:79-133` — `list_leads_for_company`,
  `list_contacts_for_company`, `recent_activities_for_company` filter by
  `workspace_id` + `company_id` only (no manager/participant filter, no
  `Lead.deleted_at.is_(None)`, `Lead.archived_at.is_(None)`, or
  `Activity.archived_at.is_(None)`).
- `apps/api/app/companies/services.py:100-108` — `if data.website:` skips
  explicit `website=None`, so website/domain can never be cleared.
- `apps/api/app/companies/merge.py:50-53` — allows merging into an already
  archived (`is_archived=True`) company.
- `apps/api/app/forms/routers.py:92-151` — `get_analytics`, `get_inbox`,
  `get_inbox_badge` all use `Depends(current_user)`.
- `apps/api/app/forms/public_routers.py:244-256`:
  ```python
  channel = form.source_label or form.name
  link = f"{web_base}/leads/{lead.id}"
  html = (
      f"<p>Новая заявка с сайта: <b>{channel}</b></p>"
      f"<p>Компания: {lead.company_name}</p>"
      f'<p><a href="{link}">Открыть карточку лида</a></p>'
  )
  ```
- `apps/api/app/enrichment/sanitize.py:12-28`:
  ```python
  _FENCE_OPEN = "«UNTRUSTED:{label}»"
  _FENCE_CLOSE = "«/UNTRUSTED:{label}»"
  _ESCAPE_TARGET = "«/UNTRUSTED»"
  ```
- `apps/api/app/inbox/message_tasks.py:76-89` — `client.get(msg.media_url)` with
  no `is_safe_fetch_url` and no max-bytes check.
- `apps/api/app/import_export/exporters.py:210-213` — `_md_filename` returns
  `f"{inn}.md"` using raw `lead.inn`.
- `apps/api/app/auth/jwt.py:97-109` — `_key_for_kid` calls
  `_fetch_jwks(force=True)` on every unknown `kid` with no cooldown or lock.
- **Conventions to match**:
  - `require_admin_or_head` in `apps/api/app/auth/dependencies.py`.
  - Manual redirect + `is_safe_fetch_url` in
    `apps/api/app/enrichment/sources/rss_feed.py:137-157`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/companies/routers.py app/companies/repositories.py app/companies/services.py app/companies/merge.py app/forms/routers.py app/forms/inbox.py app/forms/public_routers.py app/enrichment/sanitize.py app/inbox/message_tasks.py app/import_export/exporters.py app/auth/jwt.py` | exit 0 |
| API unit/DB tests | `cd apps/api && uv run pytest -q tests/test_companies.py tests/test_webforms.py tests/test_public_submit.py tests/test_enrichment_sanitize.py tests/test_exporters.py` | all pass |

## Scope

**In scope**:
- `apps/api/app/companies/routers.py`
- `apps/api/app/companies/repositories.py`
- `apps/api/app/companies/services.py`
- `apps/api/app/companies/merge.py`
- `apps/api/app/forms/routers.py`
- `apps/api/app/forms/inbox.py`
- `apps/api/app/forms/public_routers.py`
- `apps/api/app/enrichment/sanitize.py`
- `apps/api/app/enrichment/orchestrator.py`
- `apps/api/app/scheduled/jobs.py` (only `auto_create_lead_from_email` prompt fencing)
- `apps/api/app/inbox/message_tasks.py`
- `apps/api/app/lead_agent/prompts.py`
- `apps/api/app/import_export/exporters.py` (only `_md_filename` ZipSlip fix — `Decimal` fix is in Plan 032)
- `apps/api/app/auth/jwt.py`
- New/updated tests under `apps/api/tests/`

**Out of scope**:
- Frontend `/companies` UI adjustments if a manager sees 403 on delete/merge (confirm first whether the UI already hides delete/merge for managers; if not, report in Maintenance notes or handle separately)
- `exporters.py` `Decimal` serialization (Plan 032)
- `forms/lead_factory.py` truncation & dedup bugs (Plans 031 & 035)

## Git workflow

- Branch: `fix/029-sec-access-html-prompt-ssrf`
- Commit message: `G1: закрыты права компаний и форм, экранирование писем и SSRF/prompt-инъекции`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Scope `GET /companies/{id}` and role-gate company mutations (`BUG-07`)

1. In `apps/api/app/companies/repositories.py`:
   - Add `Lead.deleted_at.is_(None)` and `Lead.archived_at.is_(None)` to
     `list_leads_for_company`, `list_contacts_for_company`, and
     `recent_activities_for_company` (plus `Activity.archived_at.is_(None)`).
   - Add optional `visible_to_user_id: UUID | None = None` parameter to those
     three queries. When set (for `user.role == "manager"`), filter leads to
     `or_(Lead.assigned_to == visible_to_user_id, exists(select(1).where(LeadParticipant.lead_id == Lead.id, LeadParticipant.user_id == visible_to_user_id)))`.
2. In `apps/api/app/companies/routers.py`:
   - Pass `visible_to_user_id=None if user.role in ("admin", "head") else user.id`
     in `get_company_card`.
   - Change `archive` (`DELETE /{company_id}`) and `merge_into`
     (`POST /{source_id}/merge-into/{target_id}`) to depend on
     `require_admin_or_head`.
   - For `PATCH /{company_id}`, check whether managers are intended to edit
     company fields (inspect `apps/web/app/(app)/companies/[id]/page.tsx`); at
     minimum gate `DELETE` and `merge-into` with `require_admin_or_head` and
     disallow renaming `company.name` across colleagues' leads unless
     `admin`/`head` (or gate `PATCH` to `require_admin_or_head` if UI hides it).
3. In `apps/api/app/companies/merge.py:50-53`, reject if `source.is_archived` or
   `target.is_archived` (raise `MergeNotPossible`).
4. In `apps/api/app/companies/services.py:100-108`, check
   `"website" in data.model_fields_set` so `{"website": null}` clears both
   `company.website` and `company.domain`.

**Verify**:
`cd apps/api && python3 -m py_compile app/companies/routers.py app/companies/repositories.py app/companies/services.py app/companies/merge.py` → exit 0.

### Step 2: Role-gate `/api/forms/analytics` and scope `/api/forms/inbox` (`BUG-08`)

1. In `apps/api/app/forms/routers.py:92-101`, change `user` dependency on
   `get_analytics` from `current_user` to `require_admin_or_head`.
2. In `apps/api/app/forms/inbox.py` and `apps/api/app/forms/routers.py:111-151`:
   - Pass `user=user` into `list_inbox` and `count_new`.
   - When `user.role == "manager"`, restrict `_pending` to leads where:
     - `Lead.assigned_to == user.id`, OR
     - `exists(LeadParticipant)` for `user.id`, OR
     - (only if `bool(user.can_access_lead_pool)`) `Lead.assignment_status == "pool" AND Lead.assigned_to IS NULL`.

**Verify**:
`cd apps/api && python3 -m py_compile app/forms/routers.py app/forms/inbox.py` → exit 0.

### Step 3: Escape HTML in public form notification email (`BUG-09`)

1. In `apps/api/app/forms/public_routers.py:244-256`:
   - Escape `channel` and `lead.company_name` with `_html.escape(...)` in `html`:
     ```python
     safe_channel = _html.escape(channel or "")
     safe_company = _html.escape(lead.company_name or "")
     safe_link = _html.escape(link, quote=True)
     html = (
         f"<p>Новая заявка с сайта: <b>{safe_channel}</b></p>"
         f"<p>Компания: {safe_company}</p>"
         f'<p><a href="{safe_link}">Открыть карточку лида</a></p>'
     )
     ```
   - Strip `\r` and `\n` from `subject` (`lead.company_name`) to prevent header
     injection.

**Verify**:
`cd apps/api && python3 -m py_compile app/forms/public_routers.py` → exit 0.

### Step 4: Fix prompt-injection fence escape & wrap remaining untrusted LLM inputs (`BUG-10`)

1. In `apps/api/app/enrichment/sanitize.py`:
   - Replace literal `_ESCAPE_TARGET = "«/UNTRUSTED»"` with a regex neutralizing
     **both** opening and closing fence markers regardless of label or case:
     ```python
     _FENCE_ESCAPE_RE = re.compile(r"«\s*/?\s*UNTRUSTED(?::[^»]*)?\s*»", re.IGNORECASE)
     ```
     Substitute matches with `"«/ U N T R U S T E D»"` (and also neutralize any
     unclosed `"«/UNTRUSTED"` / `"«UNTRUSTED"` prefix).
2. Wrap remaining external untrusted inputs with `wrap_untrusted(...)`:
   - `apps/api/app/enrichment/orchestrator.py`: wrap RSS item title/summary in
     `_format_rss_block` (`:299-307`) and external lead metadata (`company_name`,
     `city`, `segment`, `website`) in `USER_TMPL` (`:768-773`).
   - `apps/api/app/scheduled/jobs.py`: wrap sender/subject/body in
     `auto_create_lead_from_email` (`:498-502`).
   - `apps/api/app/inbox/message_tasks.py`: wrap call transcript in
     `transcribe_call_async` (`:36-41`).
   - `apps/api/app/lead_agent/prompts.py`: wrap `lead_context` in `CHAT_SYSTEM`
     (`:56-58`) and add explicit instruction treating `«UNTRUSTED:...»` as data.

**Verify**:
`cd apps/api && uv run pytest -q tests/test_enrichment_sanitize.py` (or check
actual filename with `ls apps/api/tests/*sanit*`) → passes.

### Step 5: Harden `transcribe_call_async`, `export_md_zip`, and JWKS refresh (`BUG-11`)

1. In `apps/api/app/inbox/message_tasks.py:76-89`:
   - Validate `msg.media_url` and up to 3 manual redirect hops with
     `is_safe_fetch_url` (`follow_redirects=False`), mirroring
     `enrichment/sources/rss_feed.py:137-157`.
   - Stream response and enforce a byte cap (e.g. `MAX_AUDIO_BYTES = 50 * 1024 * 1024`,
     50 MB) to prevent worker OOM.
2. In `apps/api/app/import_export/exporters.py:210-213`:
   - Pass `inn` through `_slugify(inn)` (or strip non-alphanumeric chars) before
     returning `f"{safe_inn}.md"`, falling back to `_slugify(company_name)` if
     empty. Assert `"/" not in name and "\\" not in name and ".." not in name`.
3. In `apps/api/app/auth/jwt.py:97-109`:
   - Add an `asyncio.Lock` and a minimum cooldown (`_JWKS_FORCE_COOLDOWN_SEC = 60.0`)
     tracking `_JWKS_CACHE["last_force_at"]` so unknown `kid` tokens cannot
     trigger more than one forced Supabase JWKS fetch per 60 seconds.

**Verify**:
`cd apps/api && python3 -m py_compile app/inbox/message_tasks.py app/import_export/exporters.py app/auth/jwt.py` → exit 0.

## Test plan

Create `apps/api/tests/test_sec_029_access_and_injection.py`:
- `test_company_card_hides_colleague_and_trashed_leads_for_manager`
- `test_company_delete_and_merge_require_admin_or_head`
- `test_forms_analytics_requires_admin_or_head_and_inbox_respects_pool_flag`
- `test_form_email_escapes_html_in_company_name`
- `test_wrap_untrusted_neutralizes_labeled_close_fence` (`"«/UNTRUSTED:web»"` must not appear verbatim inside the fenced output)
- `test_transcribe_blocks_private_media_url`
- `test_md_export_sanitizes_inn_zipslip` (`inn = "../../etc/passwd"` produces safe flat filename)
- `test_jwks_force_refresh_throttled_by_cooldown`

## Done criteria

- [ ] `cd apps/api && python3 -m py_compile` passes on all modified modules
- [ ] `cd apps/api && uv run pytest -q tests/test_sec_029_access_and_injection.py` passes (unit tests locally, DB tests in CI)
- [ ] `grep -n '«/UNTRUSTED»' apps/api/app/enrichment/sanitize.py` returns no literal-only `_ESCAPE_TARGET`
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `029` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- Inspecting `apps/web/app/(app)/companies/[id]/page.tsx` shows managers actively rely on editing company fields (if so, keep `PATCH` allowed for managers on non-destructive fields or report the UI/role conflict before gating `PATCH`).
- Any existing test expects unescaped HTML or unrestricted `/api/forms/inbox` for managers — report which test before changing product semantics.

## Maintenance notes

- Note that `apps/web/app/(app)/forecast/page.tsx` and `/forms` should also be
  checked against manager role gating (covered in Plan 036).
- Any future LLM prompt path added to the codebase must import `wrap_untrusted`
  from `app.enrichment.sanitize`.
