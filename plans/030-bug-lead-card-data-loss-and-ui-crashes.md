# Plan 030: Fix Lead Card silent data loss, custom-field crash, frozen stage UI, and broken pool/company actions

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/web/components/lead-card/LeadInfoBlock.tsx apps/web/components/lead-card/CustomFieldsPanel.tsx apps/web/components/leads-pool/NeedsReviewRow.tsx apps/api/app/leads/schemas.py apps/web/lib/hooks/use-leads.ts apps/web/components/pipeline/PipelineBoard.tsx apps/web/components/lead-card/GateModal.tsx apps/web/app/\(app\)/companies/\[id\]/page.tsx`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P0
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-12`, `BUG-13`, `BUG-14`, `BUG-15`, `BUG-16`, `BUG-17`

## Why this matters

Six high-frequency daily-use bugs directly destroy data, crash the UI, or make
primary CRM buttons silently fail:
1. (`BUG-12`) Clicking the Deal Amount field on any Lead Card and clicking away
   **silently erases `deal_amount` to `null`** in Postgres (`rawValue` is
   omitted, so `"2\u00a0400\u00a0000 ₽"` is parsed with `Number(...)` → `NaN`
   → serialized as `null`).
2. (`BUG-13`) Clicking any `number` or `date` custom field on a Lead Card throws
   an uncaught `DOMException: InvalidStateError` (`setSelectionRange` is illegal
   on `<input type="number|date">`), and typing in `text` custom fields jumps
   the cursor to the end on every keystroke (`useEffect` depends on `[draft]`).
3. (`BUG-14`) Clicking «Подтвердить» on an AI-auto-created lead in `/leads-pool`
   is a permanent no-op: it sends `{ needs_review: false }`, which `LeadUpdate`
   does not declare, so Pydantic drops it and returns 200 OK unchanged.
4. (`BUG-15`) Moving a lead's stage (or closing Won/Lost) inside `/leads/[id]`
   leaves the card frozen on the old stage because `useMoveStage` never
   invalidates `["lead", leadId]`, `["stage-durations", leadId]`, or
   `["feed", leadId]`.
5. (`BUG-16`) 409 gate violations never display their criteria list on the
   Kanban board or in `GateModal` because neither unwraps FastAPI's
   `{ detail: { message, violations } }` envelope.
6. (`BUG-17`) Clicking «Создать лид» on `/companies/[id]` omits `company_id`,
   creating an orphaned lead never linked to that company.

## Current state

- `apps/web/components/lead-card/LeadInfoBlock.tsx:122-125,213-235`:
  ```tsx
  const onDealAmount = async (v: string | null) =>
    updateDeal.mutateAsync({
      deal_amount: v == null || v === "" ? null : Number(v),
    });
  ...
  <Row
    ...
    value={lead.deal_amount != null ? formatRub(lead.deal_amount) : null}
    onSave={onDealAmount}
    inputType="number"
    inputProps={{ min: 0, step: "1", placeholder: "2400000" }}
  />
  ```
  (Compare lines 206 and 244 which DO pass `rawValue`.)
- `apps/web/components/lead-card/CustomFieldsPanel.tsx:105-114`:
  ```tsx
  useEffect(() => {
    if (draft !== null && inputRef.current) {
      inputRef.current.focus();
      if (inputRef.current instanceof HTMLInputElement) {
        const v = inputRef.current.value;
        inputRef.current.setSelectionRange(v.length, v.length);
      }
    }
  }, [draft]);
  ```
- `apps/web/components/leads-pool/NeedsReviewRow.tsx:29-43` — sends
  `api.patch(\`/leads/\${lead.id}\`, { needs_review: false })` and only
  invalidates `["leads-pool"]` (missing `POOL_FACETS_KEY`).
- `apps/api/app/leads/schemas.py:65-93` — `LeadUpdate` has no `needs_review` field.
- `apps/web/lib/hooks/use-leads.ts:218-220`:
  ```ts
  onSettled: () => {
    qc.invalidateQueries({ queryKey: ["leads"] });
  },
  ```
- `apps/web/components/pipeline/PipelineBoard.tsx:89-99` and
  `apps/web/components/lead-card/GateModal.tsx:66-72` — read `err.body` as
  `{ message, violations }` directly without checking `err.body?.detail`.
- `apps/web/app/(app)/companies/[id]/page.tsx:107-116` — calls
  `createLead.mutate({ company_name: company.name })` without `company_id: company.id`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/leads/schemas.py` | exit 0 |
| Web typecheck | `pnpm --filter web run typecheck` | exit 0 |
| Web lint | `pnpm --filter web run lint` | exit 0 (0 errors) |
| Web tests | `pnpm --filter web run test` | all pass |
| Web build | `pnpm --filter web run build` | exit 0 |

## Scope

**In scope**:
- `apps/web/components/lead-card/LeadInfoBlock.tsx`
- `apps/web/components/lead-card/CustomFieldsPanel.tsx`
- `apps/web/components/leads-pool/NeedsReviewRow.tsx`
- `apps/api/app/leads/schemas.py` (add `needs_review: bool | None = None` to `LeadUpdate`)
- `apps/web/lib/hooks/use-leads.ts`
- `apps/web/components/pipeline/PipelineBoard.tsx`
- `apps/web/components/lead-card/GateModal.tsx`
- `apps/web/app/(app)/companies/[id]/page.tsx`
- New/updated tests in `apps/web/` and `apps/api/tests/`

**Out of scope**:
- Removing `stage_id`/`pipeline_id`/`assignment_status` from `LeadUpdate` (Plan 031)
- `LeadLeftColumn.tsx` rental label and `CustomFieldsPanel` `readOnly` prop (Plans 034 & 036)
- `LeadInfoBlock.tsx` save-error catch handling (Plan 036 — or include only the `onDealAmount` NaN guard here)

## Git workflow

- Branch: `fix/030-lead-card-data-loss-and-ui-crashes`
- Commit message: `G1: починены сброс суммы сделки, кастомные поля, «Подтвердить» и обновление карточки`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Fix Deal Amount silent wipe in `LeadInfoBlock.tsx` (`BUG-12`)

1. At `apps/web/components/lead-card/LeadInfoBlock.tsx:213-235`, pass
   `rawValue={lead.deal_amount != null ? String(lead.deal_amount) : ""}` to the
   Deal Amount `<Row>`.
2. In `onDealAmount` (lines 122–125):
   - Trim input; if `v == null || v.trim() === ""`, send `{ deal_amount: null }`.
   - Parse `const num = Number(v.replace(/\s+/g, "").replace(",", "."))`; if
     `!Number.isFinite(num) || num < 0`, return without calling `updateDeal`
     (never send `NaN`).
3. In `Row.commit` (around line 520), compare the trimmed draft against
   `(rawValue ?? value ?? "").trim()` and skip `onSave` when unchanged.

**Verify**:
`pnpm --filter web run typecheck` → exit 0.

### Step 2: Fix `CustomFieldsPanel.tsx` `InvalidStateError` and caret jump (`BUG-13`)

1. In `apps/web/components/lead-card/CustomFieldsPanel.tsx:105-114`:
   - Derive `const isEditing = draft !== null;` and change the `useEffect`
     dependency array from `[draft]` to `[isEditing]`.
   - Only call `setSelectionRange` when
     `inputRef.current instanceof HTMLInputElement && inputRef.current.type === "text"`
     (wrapped in `try { ... } catch {}`).

**Verify**:
`pnpm --filter web run typecheck` → exit 0.

### Step 3: Make «Подтвердить» (`needs_review: false`) work and invalidate facets (`BUG-14`)

1. In `apps/api/app/leads/schemas.py`, add `needs_review: bool | None = None` to
   `LeadUpdate` (keeping `needs_review` writeable through `PATCH /leads/{id}`).
   Verify `apps/api/app/leads/repositories.py:update_lead` writes it normally via
   `setattr`.
2. In `apps/web/components/leads-pool/NeedsReviewRow.tsx`:
   - Import `POOL_FACETS_KEY` (check `apps/web/lib/hooks/use-leads.ts` for exact
     exported key name, e.g. `["leads-pool-facets"]`) and invalidate both
     `["leads-pool"]` and `POOL_FACETS_KEY` in both `confirm.onSuccess` and
     `dismiss.onSuccess`.
   - Render a small inline error message when `confirm.isError || dismiss.isError`.

**Verify**:
`cd apps/api && python3 -m py_compile app/leads/schemas.py && pnpm --filter web run typecheck` → exit 0.

### Step 4: Invalidate Lead Card caches in `useMoveStage` and link `company_id` in `useCreateLead` (`BUG-15`, `BUG-17`)

1. In `apps/web/lib/hooks/use-leads.ts`:
   - In `useMoveStage`:
     - Add `onSuccess: (data, { leadId }) => { qc.setQueryData(["lead", leadId], data); }`.
     - Change `onSettled: (_data, _err, { leadId }) => { ... }` to invalidate
       `["leads"]`, `["lead", leadId]`, `["stage-durations", leadId]`, and
       `["feed", leadId]`.
   - In `useCreateLead`:
     - Update `onSuccess: (_data, vars) =>` to also invalidate
       `["company", vars.company_id]` when `vars.company_id` is set.
     - Check `LeadCreate` type in `apps/web/lib/types.ts` — add
       `company_id?: string | null;` if missing.
2. In `apps/web/app/(app)/companies/[id]/page.tsx:107-116`, pass
   `{ company_name: company.name, company_id: company.id }` to `createLead.mutate`.

**Verify**:
`pnpm --filter web run typecheck` → exit 0.

### Step 5: Unwrap FastAPI `detail` envelope on 409 gate violations (`BUG-16`)

1. In `apps/web/components/pipeline/PipelineBoard.tsx:89-99` and
   `apps/web/components/lead-card/GateModal.tsx:66-72`:
   - Extract:
     ```ts
     type GateBody = { message?: string; violations?: GateViolationOut[] };
     const raw = err.body as (GateBody & { detail?: GateBody }) | null;
     const detail = raw?.detail ?? raw;
     ```
   - Use `detail?.violations` and `detail?.message` safely with optional chaining.

**Verify**:
`pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` → all exit 0.

## Test plan

- Add Vitest unit tests (model after existing `apps/web/components/**/*.test.tsx`):
  1. `LeadInfoBlock` Deal Amount edit: clicking Deal Amount when `deal_amount = 2400000` populates input with `"2400000"` and blurring unchanged triggers **zero** `PATCH /leads/{id}/deal` calls.
  2. `CustomFieldsPanel`: clicking a `number` and a `date` custom field enters edit mode without throwing `InvalidStateError`; typing in a `text` field does not crash or re-run focus effect.
  3. `GateModal` / `PipelineBoard`: 409 response `{ detail: { message: "Blocked", violations: [{ code: "economic_buyer_required", message: "Нужен ЛПР", hard: false }] } }` displays `"Нужен ЛПР"`.
  4. `useMoveStage`: invalidates `["lead", leadId]`, `["stage-durations", leadId]`, and `["feed", leadId]`.
- Add backend test in `apps/api/tests/test_leads_needs_review.py` verifying
  `PATCH /leads/{id}` with `{"needs_review": false}` persists `needs_review is False`.

## Done criteria

- [ ] `pnpm --filter web run typecheck` exits 0
- [ ] `pnpm --filter web run lint` exits 0 (0 errors)
- [ ] `pnpm --filter web run test` exits 0 with new regression tests passing
- [ ] `pnpm --filter web run build` exits 0
- [ ] `cd apps/api && python3 -m py_compile app/leads/schemas.py` exits 0
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `030` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- `NeedsReviewRow` is called by a manager who shouldn't be allowed to confirm leads in `leads/access.py` (note: `PATCH /leads/{id}` goes through `lead_access_guard`, so only admin/head or assigned owner can reach it — verify if pool leads require admin/head).
- `pnpm --filter web run build` fails on typedRoutes or Suspense constraints.

## Maintenance notes

- Pure bug fixes matching existing documented UI behavior — `/guide` and
  `lib/releases.ts` do not need new sections, though a brief release note is
  optional if bundled with other user-visible fixes (set PR checkbox
  «Гайд не меняется» if not updating guide).
- Watch `LeadInfoBlock.tsx` whenever adding a new formatted `<Row>` — every
  formatted field MUST pass `rawValue` alongside `value`.
