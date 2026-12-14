# Plan 036: Fix FormEditor stale key, participant read-only UI, pool pagination dead-end, Web Push reliability, pipeline storms, and error states

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- apps/web/app/\(app\)/forms/page.tsx apps/web/components/forms/FormEditor.tsx apps/web/components/lead-card/LeadCard.tsx apps/web/components/lead-card/LeadLeftColumn.tsx apps/web/components/lead-card/NotesTab.tsx apps/web/components/lead-card/CustomFieldsPanel.tsx apps/web/components/lead-card/LeadInfoBlock.tsx apps/web/components/pipeline/PipelineLeadCard.tsx apps/web/app/\(app\)/pipeline/page.tsx apps/web/components/pipeline/PipelineHeader.tsx apps/web/lib/hooks/use-leads.ts apps/web/app/\(app\)/leads-pool/page.tsx apps/web/lib/push.ts apps/web/components/notifications/PushSettings.tsx apps/web/lib/desktop-notifications.ts apps/api/app/notifications/routers.py apps/web/components/settings/BaseUpdateSection.tsx apps/web/components/settings/CostsSection.tsx apps/web/lib/hooks/use-import.ts apps/web/components/import/ProgressStep.tsx apps/web/app/\(app\)/forecast/page.tsx`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: LOW
- **Depends on**: Plan 030 (coordinates on `LeadInfoBlock.tsx`, `CustomFieldsPanel.tsx`, `use-leads.ts`)
- **Category**: bug
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-45`, `BUG-46`, `BUG-47`, `BUG-48`, `BUG-49`, `BUG-50`

## Why this matters

Six verified frontend UX, role-consistency, and push-notification bugs degrade
everyday reliability:
1. (`BUG-45`) Rotating an S2S form key in `FormEditor` leaves the modal showing
   the **old revoked** key in `Ключ:` and the `curl` snippet; clicking
   «Скопировать» copies `form.embed_snippet` instead of the `fullSnippet` shown.
2. (`BUG-46`) Lead participants see editable `NotesTab` (fails silently with
   403), editable `CustomFieldsPanel` (403 on edit), and draggable Kanban cards
   (snap back with 403 error toast) despite the backend forbidding those writes.
3. (`BUG-47`) Claiming/assigning the last item on page `N` of `/leads-pool`
   when `total` shrinks strands the user on an empty page (`51–50 из 50`) with
   pagination controls hidden.
4. (`BUG-48`) Web Push `enablePush()` calls `pushManager.subscribe()` without
   awaiting `navigator.serviceWorker.ready` (causing first-click failures),
   blindly reuses stale subscriptions across VAPID rotations or dead endpoints,
   and lets `PUSH_ON_KEY` desync from real subscription state; backend
   `push_subscribe` races to HTTP 500 `UniqueViolation` on concurrent tabs.
5. (`BUG-49`) `/pipeline` fires redundant uncancelled multi-page request storms
   before `me`/`pipelines` load and on every search keystroke, and includes
   hidden lost deals in filter dropdown counts.
6. (`BUG-50`) Broken error states & stale caches: `BaseUpdateSection` renders
   `failed` jobs as `"Всё решено. Можно применить"` and leaves upload errors as
   unhandled rejections; `CostsSection` calls admin-only `useLlmCosts` for
   non-admins (403) and spins forever on API error; `use-import.ts` throws raw
   `SyntaxError` on non-JSON 413/502 responses and never invalidates
   `["leads-pool"]` / `POOL_FACETS_KEY` on success; `LeadInfoBlock` `commit`
   has no `catch`; `/forecast` fires 403 admin queries for managers.

## Current state

- `apps/web/components/forms/FormEditor.tsx:208-213, 365` —
  `onRotateKey={() => rotateKey.mutate(form.id)}` never invokes `onSaved`;
  `copyEmbed` copies `form.embed_snippet` instead of `fullSnippet`.
- `apps/web/components/lead-card/LeadCard.tsx:387` (`<NotesTab leadId={lead.id} />`),
  `LeadLeftColumn.tsx:66` (`<CustomFieldsPanel leadId={lead.id} />`),
  `PipelineLeadCard.tsx:49` (`useSortable({ id: lead.id })` without `disabled: isParticipantOnly`).
- `apps/web/app/(app)/leads-pool/page.tsx:157-160, 538-570` — no `useEffect`
  clamping `page` when `page > pageCount`.
- `apps/web/lib/push.ts:77-118` — `registerServiceWorker()` returns the raw
  `register()` promise without waiting for `navigator.serviceWorker.ready`;
  `enablePush` reuses `getSubscription()` without comparing `applicationServerKey`.
- `apps/api/app/notifications/routers.py:134-147` — check-then-insert on
  `push_subscriptions.endpoint` UNIQUE constraint.
- `apps/web/components/settings/BaseUpdateSection.tsx:14, 28, 37-42, 133-181` —
  no `status === "failed"` branch; `handleUpload` lacks `try/catch`.
- `apps/web/components/settings/CostsSection.tsx:36, 72-76` — unconditional
  `useLlmCosts(period)` and `isLoading || !data` with no `isError` branch.
- `apps/web/app/(app)/forecast/page.tsx:29-30` — unconditional `useUtmStats()`
  and `useStageDwell()` for manager role.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile app/notifications/routers.py` | exit 0 |
| Web typecheck | `pnpm --filter web run typecheck` | exit 0 |
| Web lint | `pnpm --filter web run lint` | exit 0 (0 errors) |
| Web tests | `pnpm --filter web run test` | all pass |
| Web build | `pnpm --filter web run build` | exit 0 |

## Scope

**In scope**:
- `apps/web/app/(app)/forms/page.tsx`
- `apps/web/components/forms/FormEditor.tsx`
- `apps/web/components/lead-card/LeadCard.tsx`
- `apps/web/components/lead-card/LeadLeftColumn.tsx`
- `apps/web/components/lead-card/NotesTab.tsx`
- `apps/web/components/lead-card/CustomFieldsPanel.tsx`
- `apps/web/components/lead-card/LeadInfoBlock.tsx`
- `apps/web/components/pipeline/PipelineLeadCard.tsx`
- `apps/web/app/(app)/pipeline/page.tsx`
- `apps/web/components/pipeline/PipelineHeader.tsx`
- `apps/web/lib/hooks/use-leads.ts`
- `apps/web/app/(app)/leads-pool/page.tsx`
- `apps/web/lib/push.ts`
- `apps/web/components/notifications/PushSettings.tsx`
- `apps/web/lib/desktop-notifications.ts`
- `apps/api/app/notifications/routers.py`
- `apps/web/components/settings/BaseUpdateSection.tsx`
- `apps/web/components/settings/CostsSection.tsx`
- `apps/web/lib/hooks/use-llm-costs.ts` (if `enabled` param needed)
- `apps/web/lib/hooks/use-import.ts`
- `apps/web/components/import/ProgressStep.tsx`
- `apps/web/app/(app)/forecast/page.tsx`
- Tests under `apps/web/` and `apps/api/tests/`

**Out of scope**:
- `FormEditor.tsx` `/api/api/` URL unification (Plan 037, coordinated with nginx)
- `sw.js` URL origin check (Plan 028) and `middleware.ts` `/sw.js` bypass (Plan 037)
- `LeadLeftColumn.tsx` rental label (Plan 034)

## Git workflow

- Branch: `fix/036-frontend-roles-push-forms-ux`
- Commit message: `G1: починены формы, права участников в UI, пагинация пула, Web Push и ошибки экранов`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Fix `FormEditor` rotated key staleness and embed copy (`BUG-45`)

1. In `apps/web/components/forms/FormEditor.tsx`:
   - Pass `{ onSuccess: (updated) => onSaved(updated) }` (check exact `onSaved`
     prop signature in `forms/page.tsx:170-180`) in
     `onRotateKey={() => rotateKey.mutate(form.id, { onSuccess: onSaved })}`,
     and in `apps/web/app/(app)/forms/page.tsx` ensure `onSaved` updates
     `setEditing(updated)` (or derive `editing` from `items.find((f) => f.id === editingId)`).
   - Update `copyEmbed()` to copy the exact `fullSnippet` shown in `EmbedTab`
     (`<div id="drinkx-form-${form.slug}"></div>\n${form.embed_snippet}`).

**Verify**:
`pnpm --filter web run typecheck` → exit 0.

### Step 2: Enforce participant read-only mode on `NotesTab`, `CustomFieldsPanel`, and `PipelineLeadCard` (`BUG-46`)

1. In `apps/web/components/lead-card/NotesTab.tsx`, add optional
   `readOnly?: boolean` prop: hide the add/edit/delete controls when `readOnly`
   is true, and render an inline error banner when `createNote.isError`. Pass
   `readOnly={!canManage}` from `LeadCard.tsx:387`.
2. In `apps/web/components/lead-card/CustomFieldsPanel.tsx`, add optional
   `readOnly?: boolean` prop: when `readOnly`, disable `startEdit()` and hide
   edit hover cues. Pass `readOnly={readOnly}` from `LeadLeftColumn.tsx:66`.
3. In `apps/web/components/pipeline/PipelineLeadCard.tsx:49`, pass
   `disabled: isParticipantOnly` to `useSortable({ id: lead.id, disabled: isParticipantOnly })`.

**Verify**:
`pnpm --filter web run typecheck` → exit 0.

### Step 3: Clamp `/leads-pool` `page` to `pageCount` (`BUG-47`)

1. In `apps/web/app/(app)/leads-pool/page.tsx`, after computing `pageCount`, add:
   ```ts
   useEffect(() => {
     if (!poolQuery.isPlaceholderData && !poolQuery.isLoading && page > pageCount) {
       setPage(pageCount);
     }
   }, [poolQuery.isPlaceholderData, poolQuery.isLoading, page, pageCount]);
   ```

**Verify**:
`pnpm --filter web run typecheck` → exit 0.

### Step 4: Fix Web Push cold-start race, VAPID/dead-sub handling, and backend upsert (`BUG-48`)

1. In `apps/web/lib/push.ts`:
   - In `registerServiceWorker()`, register `/sw.js` with `{ scope: "/", updateViaCache: "none" }`.
   - In `enablePush()`, await `const readyReg = await navigator.serviceWorker.ready;`
     before calling `readyReg.pushManager.subscribe(...)`.
   - Compare an existing subscription's `options?.applicationServerKey` byte-for-byte
     against `urlBase64ToUint8Array(config.public_key)`; if they differ,
     `await existing.unsubscribe()` before calling `subscribe(...)`.
   - In `setPushFlag(on)`, dispatch `window.dispatchEvent(new Event("drinkx:push-change"))`.
2. In `apps/web/components/notifications/PushSettings.tsx`:
   - On mount, sync `setPushFlag(Boolean(sub))` with `currentSubscription()`.
   - When `/notifications/push/test` returns `sent === 0`, call
     `await disablePush()` (clearing both the dead browser subscription and
     `PUSH_ON_KEY`) so clicking «Включить» creates a fresh subscription.
3. In `apps/web/lib/desktop-notifications.ts`:
   - Listen to `"drinkx:push-change"` (and `"storage"`) so in-tab desktop
     notifications stay in sync when push is toggled in the drawer.
4. In `apps/api/app/notifications/routers.py:134-147` (`push_subscribe`):
   - Replace check-then-insert with atomic PostgreSQL
     `pg_insert(PushSubscription).values(...).on_conflict_do_update(index_elements=["endpoint"], set_={"user_id": user.id, "workspace_id": user.workspace_id, "p256dh": ..., "auth": ..., "user_agent": ...})`
     (and enforce a reasonable per-user cap, e.g. pruning oldest beyond 20 devices).

**Verify**:
`cd apps/api && python3 -m py_compile app/notifications/routers.py && pnpm --filter web run typecheck` → exit 0.

### Step 5: Gate `/pipeline` `useAllLeads`, debounce search, and exclude lost leads from facets (`BUG-49`)

1. In `apps/web/lib/hooks/use-leads.ts` (`useAllLeads`):
   - Accept `{ enabled?: boolean }` option and forward TanStack Query's `signal`
     into `api.get(..., { signal })` (add `signal?: AbortSignal` support to
     `api.get` if absent, or pass via `RequestInit`).
2. In `apps/web/app/(app)/pipeline/page.tsx`:
   - Pass `enabled: Boolean(meQuery.data && activePipelineId)` to `useAllLeads`.
   - Debounce `filters.q` by 250ms before feeding it into `useAllLeads`.
   - Pass non-lost leads (excluding `lost_at != null` / lost stage) into
     `PipelineHeader` facet calculations so dropdown counts match visible cards.

**Verify**:
`pnpm --filter web run typecheck` → exit 0.

### Step 6: Fix error states & cache invalidations in `BaseUpdateSection`, `CostsSection`, `use-import`, `LeadInfoBlock`, and `/forecast` (`BUG-50`)

1. `apps/web/components/settings/BaseUpdateSection.tsx`:
   - Add explicit `if (status === "failed")` view showing `job.data?.error` and
     a `"Попробовать снова"` (`reset`) button (never showing `"Применить решения"`).
   - Render `apply.isError` error text in the ready branch.
   - Wrap `await create.mutateAsync(picked)` in `try/catch` (errors render via
     `create.isError`).
2. `apps/web/components/settings/CostsSection.tsx` (and `lib/hooks/use-llm-costs.ts`):
   - Pass `{ enabled: isAdmin }` to `useLlmCosts(period, { enabled: isAdmin })`.
   - Render an explicit error state when `isError` instead of infinite spinner.
3. `apps/web/lib/hooks/use-import.ts` & `apps/web/components/import/ProgressStep.tsx`:
   - Guard `JSON.parse(text)` in `uploadImport` with `try/catch` (returning a
     readable `ApiError` with status text when Nginx returns HTML 413/502/504).
   - In `ProgressStep.tsx`, invalidate `["leads"]`, `["leads-pool"]`, and
     `POOL_FACETS_KEY` inside a `useEffect` when `job.status === "succeeded"`.
4. `apps/web/components/lead-card/LeadInfoBlock.tsx`:
   - In `DescriptionField.commit` and `Row.commit`, catch errors from `await onSave(...)`,
     keep edit draft (or show inline error text), and never emit unhandled rejections.
5. `apps/web/app/(app)/forecast/page.tsx`:
   - Gate `useUtmStats` and `useStageDwell` with `{ enabled: isPrivileged }`
     (`me?.role === "admin" || me?.role === "head"`).

**Verify**:
`pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` → all exit 0.

## Test plan

Add Vitest tests:
- `BaseUpdateSection.test.tsx`: `status === "failed"` renders error and reset button, NOT `"Применить решения"`.
- `CostsSection.test.tsx`: non-admin does NOT trigger `GET /admin/llm-costs`; API error renders error UI (not infinite spinner).
- `PipelineLeadCard.test.tsx` / `NotesTab.test.tsx`: participant `readOnly` disables drag and hides note creation.
- `leads-pool`: page clamps from 2 → 1 when `total` drops from 51 → 50.
- `lib/push.test.ts`: `enablePush` awaits `navigator.serviceWorker.ready` before `pushManager.subscribe`.
- Backend test in `apps/api/tests/test_push.py`: duplicate endpoint upsert updates in place without 500.

## Done criteria

- [ ] `cd apps/api && python3 -m py_compile app/notifications/routers.py` exits 0
- [ ] `pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` exits 0
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `036` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- `api.get` in `apps/web/lib/api-client.ts` does not accept `RequestInit`/AbortSignal (add `api-client.ts` only after confirming, or report scope expansion).
- `pnpm --filter web run build` fails on typedRoutes or Suspense checks.

## Maintenance notes

- Pair `lib/push.ts` `updateViaCache: "none"` with Plan 037's `next.config.mjs`
  `Cache-Control: no-cache` header on `/sw.js`.
- Check `apps/web/app/(app)/guide/page.tsx`: these fixes align the UI with
  already-documented behavior (mark «Гайд не меняется» in PR unless copy changes).
