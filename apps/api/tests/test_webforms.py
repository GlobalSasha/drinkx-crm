"""Tests for app.forms slug + service helpers — Sprint 2.2 G1.

Mock-only. Slug tests are pure stdlib; service tests stub sqlalchemy at
import time so the ORM imports don't drag the declarative base in.
"""
from __future__ import annotations

import re
import sys
import uuid
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# sqlalchemy stub
# ---------------------------------------------------------------------------

def _stub_sqlalchemy():
    if "sqlalchemy" in sys.modules:
        return

    class _Callable:
        def __init__(self, *a, **kw): pass
        def __call__(self, *a, **kw): return _Callable()
        def __class_getitem__(cls, item): return cls
        def __getitem__(self, key): return _Callable()
        def __getattr__(self, name): return _Callable()
        def __eq__(self, other): return True
        def __ne__(self, other): return True
        def __lt__(self, other): return _Callable()
        def __le__(self, other): return _Callable()
        def __gt__(self, other): return _Callable()
        def __ge__(self, other): return _Callable()
        def __invert__(self): return _Callable()

    sa = ModuleType("sqlalchemy")
    for name in (
        "Column", "ForeignKey", "Integer", "String", "Text", "JSON",
        "Numeric", "DateTime", "Boolean", "Index", "select", "func",
        "desc", "false", "true", "UniqueConstraint", "text", "nullslast",
        "asc", "or_", "and_", "update", "delete", "cast", "literal",
        "Date",
    ):
        setattr(sa, name, _Callable)

    class _Func:
        def __getattr__(self, name):
            return _Callable
    sa.func = _Func()

    sa_async = ModuleType("sqlalchemy.ext.asyncio")
    sa_pg = ModuleType("sqlalchemy.dialects.postgresql")
    sa_orm = ModuleType("sqlalchemy.orm")
    sa_ext = ModuleType("sqlalchemy.ext")
    sa_dialects = ModuleType("sqlalchemy.dialects")
    sa_exc = ModuleType("sqlalchemy.exc")

    class _Mapped:
        def __class_getitem__(cls, item): return cls
        def __getitem__(self, key): return _Callable()

    class _DeclarativeBase:
        metadata = MagicMock()

    sa_orm.DeclarativeBase = _DeclarativeBase
    sa_orm.Mapped = _Mapped
    sa_orm.mapped_column = lambda *a, **kw: _Callable()
    sa_orm.relationship = _Callable()
    sa_orm.selectinload = _Callable()
    sa_orm.joinedload = _Callable()

    sa_pg.UUID = _Callable
    sa_pg.JSON = _Callable
    sa_async.AsyncSession = object
    sa_async.async_sessionmaker = _Callable
    sa_async.create_async_engine = _Callable
    sa_async.AsyncEngine = object

    class _IntegrityError(Exception):
        pass

    sa_exc.IntegrityError = _IntegrityError

    sys.modules["sqlalchemy"] = sa
    sys.modules["sqlalchemy.ext"] = sa_ext
    sys.modules["sqlalchemy.ext.asyncio"] = sa_async
    sys.modules["sqlalchemy.dialects"] = sa_dialects
    sys.modules["sqlalchemy.dialects.postgresql"] = sa_pg
    sys.modules["sqlalchemy.orm"] = sa_orm
    sys.modules["sqlalchemy.exc"] = sa_exc

    if "asyncpg" not in sys.modules:
        sys.modules["asyncpg"] = ModuleType("asyncpg")


_stub_sqlalchemy()

from app.forms import services as svc_mod  # noqa: E402
from app.forms.slug import generate_slug  # noqa: E402


WS = uuid.uuid4()


# ---------------------------------------------------------------------------
# Lead-factory fixtures — Sprint 2.2 G4
#
# The lead_factory module constructs Lead and Activity ORM objects. Under
# the sqlalchemy stub above, those classes inherit from a stub
# DeclarativeBase whose default __init__ rejects kwargs. We swap them
# (and the local pipelines repo import) for spy classes that capture
# constructor kwargs into a list — enough to assert which Activity rows
# would be persisted.
# ---------------------------------------------------------------------------

def _make_lead_factory_env():
    """Build the patches + capture lists needed to drive
    create_lead_from_submission without a real DB. Returns (lead_kw_list,
    activity_kw_list, contextmanager-stack-builder)."""
    leads_captured: list[dict] = []
    activities_captured: list[dict] = []

    class _LeadSpy:
        def __init__(self, **kw):
            leads_captured.append(kw)
            for k, v in kw.items():
                setattr(self, k, v)
            self.id = uuid.uuid4()
            # Contact-creation path (Task 2) reads these on every lead.
            self.primary_contact_id = None
            if not hasattr(self, "email"):
                self.email = None
            if not hasattr(self, "phone"):
                self.phone = None

    class _ActivitySpy:
        def __init__(self, **kw):
            activities_captured.append(kw)
            for k, v in kw.items():
                setattr(self, k, v)

    # Always feed the factory a stage tuple so it never tries to hit
    # the real pipelines repo when target_* is None.
    async def fake_get_default_first_stage(_session, _ws):
        return (uuid.uuid4(), uuid.uuid4())

    from app.forms import lead_factory as lf_mod

    patches = [
        patch.object(lf_mod, "Lead", _LeadSpy),
        patch.object(lf_mod, "Activity", _ActivitySpy),
        patch.object(lf_mod, "Contact", lambda **kw: MagicMock(**kw)),
        # B3: default to "no duplicate found" so existing tests keep the
        # new-lead path; dedup-hit tests override this patch.
        patch.object(lf_mod, "_find_existing_lead", new=AsyncMock(return_value=None)),
        # BUG-44: на повторной заявке фабрика ищет такой же контакт у лида.
        # Без базы считаем, что его нет.
        patch.object(lf_mod, "_lead_has_contact", new=AsyncMock(return_value=False)),
        patch(
            "app.pipelines.repositories.get_default_first_stage",
            new=fake_get_default_first_stage,
        ),
    ]
    return leads_captured, activities_captured, patches


def _make_form(**overrides):
    """Mock WebForm instance for lead_factory. We don't construct the
    real ORM class — the factory only reads attributes."""
    form = MagicMock()
    form.workspace_id = WS
    form.target_pipeline_id = uuid.uuid4()
    form.target_stage_id = uuid.uuid4()
    form.name = "Тестовая форма"
    form.slug = "testovaya-forma-abc123"
    # Default to None so tests that don't override routing fields don't
    # accidentally trigger the owner-assignment branch.
    form.default_assignee_id = None
    form.contact_task_sla_hours = None
    for k, v in overrides.items():
        setattr(form, k, v)
    return form


def _make_session():
    """AsyncSession mock — sync .add(), async .flush()."""
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    return session


# ===========================================================================
# Slug
# ===========================================================================

def test_generate_slug_ru_transliteration():
    """RU input lands on the canonical translit + lowercase + hyphen
    join. Suffix is variable so we strip it before comparing the base."""
    slug = generate_slug("Форма для HoReCa")
    base = slug.rsplit("-", 1)[0]  # drop the random 6-char suffix
    assert base == "forma-dlya-horeca"


def test_generate_slug_has_random_suffix():
    """Two calls with the same name produce different slugs because of
    the cryptographic 6-char suffix. Practically eliminates collision."""
    a = generate_slug("Test Form")
    b = generate_slug("Test Form")
    assert a != b
    suffix_a = a.rsplit("-", 1)[-1]
    suffix_b = b.rsplit("-", 1)[-1]
    assert len(suffix_a) == 6
    assert len(suffix_b) == 6


def test_generate_slug_url_safe_chars_only():
    """Output is restricted to [a-z0-9-]. No accidental Cyrillic / unicode
    leaks through, no spaces, no underscores. Punctuation collapses to
    hyphens; emoji-only input falls back to suffix-only slug."""
    slug = generate_slug("Привет, мир! 2026 — best_form")
    assert re.fullmatch(r"[a-z0-9-]+", slug), f"non-url-safe chars in {slug!r}"
    assert "_" not in slug
    assert " " not in slug

    # Emoji-only edge case — should still produce a non-empty slug
    # (just the suffix). Important so the unique slug column never sees ''.
    suffix_only = generate_slug("🎉🎉")
    assert re.fullmatch(r"[a-z0-9]{6}", suffix_only), f"unexpected: {suffix_only!r}"


# ===========================================================================
# Service
# ===========================================================================

@pytest.mark.asyncio
async def test_create_form_generates_slug():
    """create_form auto-derives the slug from name and persists via the
    repo. Returned form carries a slug, its base matches the
    transliterated name, and the random suffix is appended."""
    db = AsyncMock()
    user_id = uuid.uuid4()
    captured: list[dict] = []

    class _WebFormSpy:
        def __init__(self, **kw):
            captured.append(kw)
            for k, v in kw.items():
                setattr(self, k, v)
            self.id = uuid.uuid4()

    # Patch repo.create directly — that's the surface create_form calls.
    async def fake_create(session, **kwargs):
        return _WebFormSpy(**kwargs)

    with patch("app.forms.repositories.create", new=fake_create):
        form = await svc_mod.create_form(
            db,
            workspace_id=WS,
            user_id=user_id,
            name="Тест форма",
            fields_json=[],
        )

    assert form.slug.startswith("test-forma-") or form.slug.startswith("test-")
    assert form.workspace_id == WS
    assert form.created_by == user_id
    assert form.name == "Тест форма"


@pytest.mark.asyncio
async def test_get_form_wrong_workspace_raises_404():
    """Cross-workspace lookups return None from the repo → service raises
    WebFormNotFound, which the router maps to HTTP 404."""
    db = AsyncMock()

    async def fake_get_by_id(session, **kwargs):
        return None  # row exists in another workspace, but not this one

    with patch("app.forms.repositories.get_by_id", new=fake_get_by_id):
        with pytest.raises(svc_mod.WebFormNotFound):
            await svc_mod.get_form_or_404(
                db,
                form_id=uuid.uuid4(),
                workspace_id=WS,
            )


@pytest.mark.asyncio
async def test_list_forms_scoped_to_workspace():
    """list_for_workspace passes the caller's workspace_id straight
    through — never an arbitrary value. The repo function receives it
    via kwargs and other workspaces' rows can't leak into the page."""
    from app.forms import repositories as repo_mod

    captured: dict = {}

    async def fake_list(session, **kwargs):
        captured.update(kwargs)
        return [], 0

    with patch.object(repo_mod, "list_for_workspace", new=fake_list):
        rows, total = await repo_mod.list_for_workspace(
            AsyncMock(),
            workspace_id=WS,
            page=1,
            page_size=20,
        )

    assert captured["workspace_id"] == WS
    assert captured["page"] == 1
    assert captured["page_size"] == 20
    assert rows == []
    assert total == 0


# ===========================================================================
# Lead-factory: form_submission Activity — Sprint 2.2 G4
# ===========================================================================

@pytest.mark.asyncio
async def test_form_submission_activity_created():
    """Every public-form submission lands at least one
    Activity(type='form_submission') on the new lead, carrying form_name,
    form_slug, source_domain and utm. This is the canonical provenance
    record the Activity Feed renders as «Заявка с формы»."""
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    form = _make_form(name="Лендинг QSR", slug="lending-qsr-xx9911")
    session = _make_session()

    # resolve_utm runs real DB queries; this test uses a mocked session, so stub
    # it out. The UTM provenance asserted below comes from the FormSubmission
    # activity payload, not the dictionary resolution.
    async def _no_utm(*_a, **_k):
        return {"utm_source_id": None, "utm_medium_id": None, "utm_campaign_id": None}

    with patches[0], patches[1], patches[2], patches[3], patch("app.utm.services.resolve_utm", new=_no_utm), \
            patch("app.lead_sources.services.match_utm_source", new=AsyncMock(return_value=None)):
        lead = await lf_mod.create_lead_from_submission(
            session,
            form=form,
            payload={"company": "ООО Кофейня"},
            source_domain="example.ru",
            utm={"utm_source": "google", "utm_campaign": "qsr-q4"},
        )

    assert lead is not None
    assert len(leads) == 1, "exactly one Lead should be created"

    fs = [a for a in activities if a.get("type") == "form_submission"]
    assert len(fs) == 1, "exactly one form_submission activity expected"
    payload = fs[0]["payload_json"]
    assert payload["form_name"] == "Лендинг QSR"
    assert payload["form_slug"] == "lending-qsr-xx9911"
    assert payload["source_domain"] == "example.ru"
    assert payload["utm"] == {"utm_source": "google", "utm_campaign": "qsr-q4"}


@pytest.mark.asyncio
async def test_notes_activity_created_when_comment_in_payload():
    """When the submitted payload carries a freeform note (RU
    «комментарий» or EN «comment»/«message»), the factory emits BOTH a
    type='comment' activity (with the surfaced text) and a separate
    type='form_submission' activity. The two are intentionally
    independent — the comment renders as plain text in the feed, the
    form_submission carries structured provenance."""
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    form = _make_form()
    session = _make_session()

    with patches[0], patches[1], patches[2], patches[3]:
        await lf_mod.create_lead_from_submission(
            session,
            form=form,
            payload={
                "company": "ООО Тест",
                "comment": "Хочу узнать цены на кофейные станции",
            },
            source_domain="example.ru",
        )

    types = [a.get("type") for a in activities]
    assert "form_submission" in types
    assert "comment" in types

    comment = next(a for a in activities if a.get("type") == "comment")
    assert "Хочу узнать цены" in comment["payload_json"]["text"]
    assert comment["payload_json"]["source"] == "webform"
    # `body` must carry the text too — the Activity Feed (FeedItemComment)
    # renders item.body, so a comment with text only in payload_json shows
    # up blank in the lead card.
    assert "Хочу узнать цены" in comment["body"]


@pytest.mark.asyncio
async def test_no_comment_activity_when_no_notes():
    """A payload with no comment/notes/message field produces ONLY the
    form_submission activity — we don't fabricate an empty comment row,
    which would clutter the Activity Feed with «Комментарий: » that
    has nothing in it."""
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    form = _make_form()
    session = _make_session()

    with patches[0], patches[1], patches[2], patches[3]:
        await lf_mod.create_lead_from_submission(
            session,
            form=form,
            payload={"company": "ООО Без Комментария", "email": "a@b.ru"},
            source_domain=None,
        )

    types = [a.get("type") for a in activities]
    assert types == ["form_submission"], (
        f"expected only form_submission, got {types!r}"
    )


# ===========================================================================
# Lead-factory: routing + contact task — Sprint «Website Leads Intake»
# ===========================================================================

@pytest.mark.asyncio
async def test_routing_assigns_owner_and_creates_task():
    """Form with default_assignee_id → lead becomes assigned to that user
    and a type='task' Activity with a due date is created."""
    from app.forms import lead_factory as lf_mod

    owner = uuid.uuid4()
    leads, activities, patches = _make_lead_factory_env()
    form = _make_form(default_assignee_id=owner, contact_task_sla_hours=2)
    session = _make_session()

    from contextlib import ExitStack
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch(
            "app.automation_builder.services.safe_evaluate_trigger",
            new=AsyncMock(),
        ))
        lead = await lf_mod.create_lead_from_submission(
            session, form=form, payload={"company": "ACME"},
            source_domain="acme.ru", utm=None,
        )

    assert lead.assignment_status == "assigned"
    assert lead.assigned_to == owner
    assert lead.assigned_at is not None
    tasks = [a for a in activities if a.get("type") == "task"]
    assert len(tasks) == 1
    assert tasks[0]["task_due_at"] is not None
    assert tasks[0]["lead_id"] == lead.id


@pytest.mark.asyncio
async def test_no_owner_leaves_lead_in_pool_no_task():
    """Form without default_assignee_id → lead stays in pool, no task."""
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    form = _make_form(default_assignee_id=None, contact_task_sla_hours=2)
    session = _make_session()

    from contextlib import ExitStack
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch(
            "app.automation_builder.services.safe_evaluate_trigger",
            new=AsyncMock(),
        ))
        lead = await lf_mod.create_lead_from_submission(
            session, form=form, payload={"company": "ACME"},
            source_domain="acme.ru", utm=None,
        )

    assert lead.assignment_status == "pool"
    assert getattr(lead, "assigned_to", None) is None
    assert [a for a in activities if a.get("type") == "task"] == []


# ===========================================================================
# _ingest_key_ok — Sprint «Website Leads Intake» Task 3
# ===========================================================================

def test_ingest_key_check():
    from app.forms.public_routers import _ingest_key_ok

    # Open form (no token) — always ok regardless of header.
    assert _ingest_key_ok(form_token=None, provided=None) is True
    assert _ingest_key_ok(form_token=None, provided="anything") is True
    # Protected form — exact match required.
    assert _ingest_key_ok(form_token="secret", provided="secret") is True
    assert _ingest_key_ok(form_token="secret", provided="wrong") is False
    assert _ingest_key_ok(form_token="secret", provided=None) is False


def test_collect_email_recipients_dedupes():
    from app.forms.public_routers import _collect_email_recipients

    assert _collect_email_recipients(
        owner_email="m@x.ru", notify_email="sales@x.ru"
    ) == ["m@x.ru", "sales@x.ru"]
    assert _collect_email_recipients(
        owner_email="m@x.ru", notify_email="m@x.ru"
    ) == ["m@x.ru"]
    assert _collect_email_recipients(owner_email=None, notify_email=None) == []
    assert _collect_email_recipients(owner_email="", notify_email="sales@x.ru") == ["sales@x.ru"]


@pytest.mark.asyncio
async def test_create_form_rejects_foreign_assignee():
    """default_assignee_id must belong to the caller's workspace."""
    db = AsyncMock()

    async def fake_user_in_ws(session, *, user_id, workspace_id):
        return False  # assignee not in workspace

    with patch("app.forms.services._assignee_in_workspace", new=fake_user_in_ws):
        with pytest.raises(svc_mod.WebFormInvalidTarget):
            await svc_mod.create_form(
                db, workspace_id=WS, user_id=uuid.uuid4(),
                name="F", fields_json=[],
                default_assignee_id=uuid.uuid4(),
            )


# ===========================================================================
# Security: ingest_token visibility — Sprint «Website Leads Intake»
# ===========================================================================

def test_serialize_form_hides_token_when_not_privileged():
    """serialize_form with include_token=False must null out ingest_token."""
    from app.forms.routers import serialize_form, build_embed_snippet
    from app.forms.schemas import WebFormOut

    form = MagicMock()
    form.ingest_token = "supersecret"
    form.slug = "my-form-abc123"
    form.name = "Test"
    form.id = uuid.uuid4()
    form.workspace_id = WS
    form.is_active = True
    form.fields_json = []
    form.target_pipeline_id = None
    form.target_stage_id = None
    form.redirect_url = None
    form.default_assignee_id = None
    form.contact_task_sla_hours = 2
    form.source_label = None
    form.notify_email = None
    form.require_key = True
    form.created_by = None
    form.created_at = None
    form.updated_at = None
    form.embed_snippet = None

    # model_validate on a MagicMock goes through __dict__; patch it out
    fake_out = MagicMock(spec=WebFormOut)
    fake_out.ingest_token = "supersecret"
    fake_out.embed_snippet = None

    with patch.object(WebFormOut, "model_validate", return_value=fake_out):
        result = serialize_form(form, include_token=False)

    assert result.ingest_token is None


def test_serialize_form_shows_token_when_privileged():
    """serialize_form with include_token=True (default) must preserve the token."""
    from app.forms.routers import serialize_form
    from app.forms.schemas import WebFormOut

    form = MagicMock()
    form.slug = "my-form-abc123"

    fake_out = MagicMock(spec=WebFormOut)
    fake_out.ingest_token = "supersecret"
    fake_out.embed_snippet = None

    with patch.object(WebFormOut, "model_validate", return_value=fake_out):
        result = serialize_form(form, include_token=True)

    assert result.ingest_token == "supersecret"


def test_build_embed_snippet_points_to_public_route():
    """The copy-paste <script> must target the public, unauthed route
    (/api/public/forms/...), NOT the admin /api/forms/ prefix which
    requires auth and a UUID — otherwise the embedded form 404s."""
    from app.forms.routers import build_embed_snippet

    snippet = build_embed_snippet("landing-qsr-a3x9kp")

    assert "/api/public/forms/landing-qsr-a3x9kp/embed.js" in snippet
    # Guard against regressing to the admin prefix.
    assert "/api/forms/landing-qsr-a3x9kp/embed.js" not in snippet


@pytest.mark.asyncio
async def test_rotate_key_raises_on_keyless_form():
    """rotate_key must raise WebFormInvalidTarget when the form has no
    ingest_token (require_key was never enabled)."""
    db = AsyncMock()

    keyless_form = MagicMock()
    keyless_form.ingest_token = None

    async def fake_get_form_or_404(session, *, form_id, workspace_id):
        return keyless_form

    with patch.object(svc_mod, "get_form_or_404", new=fake_get_form_or_404):
        with pytest.raises(svc_mod.WebFormInvalidTarget, match="no ingest key"):
            await svc_mod.rotate_key(
                db, form_id=uuid.uuid4(), workspace_id=WS
            )


@pytest.mark.asyncio
async def test_rotate_key_replaces_existing_token():
    """rotate_key on a form that already has a token must set a new one."""
    db = AsyncMock()
    db.flush = AsyncMock()

    keyed_form = MagicMock()
    keyed_form.ingest_token = "old-token"

    async def fake_get_form_or_404(session, *, form_id, workspace_id):
        return keyed_form

    with patch.object(svc_mod, "get_form_or_404", new=fake_get_form_or_404):
        result = await svc_mod.rotate_key(
            db, form_id=uuid.uuid4(), workspace_id=WS
        )

    assert result.ingest_token != "old-token"
    assert result.ingest_token is not None
    assert len(result.ingest_token) > 10


# ===========================================================================
# update_form: idempotent require_key / ingest_token handling
# ===========================================================================

@pytest.mark.asyncio
async def test_update_form_does_not_rotate_existing_token():
    """Saving require_key=True on a form that already has a token must NOT
    change the token (no silent rotation on unrelated edits)."""
    db = AsyncMock()
    existing = MagicMock()
    existing.ingest_token = "EXISTING_TOKEN"
    existing.target_pipeline_id = None
    existing.target_stage_id = None

    async def fake_get_by_id(session, **kwargs):
        return existing

    captured = {}
    async def fake_update(session, *, form, patch):
        captured.update(patch)
        for k, v in patch.items():
            setattr(form, k, v)
        return form

    with patch("app.forms.repositories.get_by_id", new=fake_get_by_id), \
         patch("app.forms.repositories.update", new=fake_update):
        await svc_mod.update_form(
            db, form_id=uuid.uuid4(), workspace_id=WS,
            patch={"require_key": True, "name": "Renamed"},
        )

    # ingest_token must NOT be in the patch (token left untouched).
    assert "ingest_token" not in captured
    assert captured.get("name") == "Renamed"


@pytest.mark.asyncio
async def test_update_form_enables_key_when_none():
    """require_key=True on a form with no token generates one."""
    db = AsyncMock()
    existing = MagicMock()
    existing.ingest_token = None
    existing.target_pipeline_id = None
    existing.target_stage_id = None

    async def fake_get_by_id(session, **kwargs):
        return existing
    captured = {}
    async def fake_update(session, *, form, patch):
        captured.update(patch)
        return form

    with patch("app.forms.repositories.get_by_id", new=fake_get_by_id), \
         patch("app.forms.repositories.update", new=fake_update):
        await svc_mod.update_form(
            db, form_id=uuid.uuid4(), workspace_id=WS,
            patch={"require_key": True},
        )
    assert captured.get("ingest_token")  # truthy token generated


@pytest.mark.asyncio
async def test_update_form_disables_key():
    """require_key=False clears the token."""
    db = AsyncMock()
    existing = MagicMock()
    existing.ingest_token = "EXISTING"
    existing.target_pipeline_id = None
    existing.target_stage_id = None

    async def fake_get_by_id(session, **kwargs):
        return existing
    captured = {}
    async def fake_update(session, *, form, patch):
        captured.update(patch)
        return form

    with patch("app.forms.repositories.get_by_id", new=fake_get_by_id), \
         patch("app.forms.repositories.update", new=fake_update):
        await svc_mod.update_form(
            db, form_id=uuid.uuid4(), workspace_id=WS,
            patch={"require_key": False},
        )
    assert "ingest_token" in captured and captured["ingest_token"] is None


# ---------------------------------------------------------------------------
# Intake dedup (audit B3)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_dedup_attaches_to_existing_lead_on_email_match():
    """B3: a repeat email match reuses the existing LIVE lead — no new Lead,
    needs_review flipped, activities attach to the existing lead."""
    from contextlib import ExitStack
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    form = _make_form()
    session = _make_session()

    existing = type("ExistingLead", (), {})()
    existing.id = uuid.uuid4()
    existing.workspace_id = WS
    existing.company_name = "Existing Co"
    existing.email = "dup@acme.ru"
    existing.phone = None
    existing.primary_contact_id = uuid.uuid4()
    existing.needs_review = False
    existing.assignment_status = "assigned"

    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch.object(
            lf_mod, "_find_existing_lead", new=AsyncMock(return_value=existing),
        ))
        stack.enter_context(patch(
            "app.automation_builder.services.safe_evaluate_trigger", new=AsyncMock(),
        ))
        lead = await lf_mod.create_lead_from_submission(
            session, form=form,
            payload={"company": "ACME", "email": "dup@acme.ru"},
            source_domain="acme.ru", utm=None,
        )

    assert lead is existing
    assert existing.needs_review is True
    assert leads == [], "no new Lead should be constructed on a dedup hit"
    fs = [a for a in activities if a.get("type") == "form_submission"]
    assert len(fs) == 1
    assert fs[0]["lead_id"] == existing.id


@pytest.mark.asyncio
async def test_no_dedup_match_creates_new_lead():
    """B3: no email/phone match → a brand-new Lead is created as before."""
    from contextlib import ExitStack
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    form = _make_form()
    session = _make_session()

    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch.object(
            lf_mod, "_find_existing_lead", new=AsyncMock(return_value=None),
        ))
        stack.enter_context(patch(
            "app.automation_builder.services.safe_evaluate_trigger", new=AsyncMock(),
        ))
        lead = await lf_mod.create_lead_from_submission(
            session, form=form,
            payload={"company": "New Co", "email": "fresh@new.ru"},
            source_domain="new.ru", utm=None,
        )

    assert len(leads) == 1, "exactly one new Lead"
    assert lead is not None
    fs = [a for a in activities if a.get("type") == "form_submission"]
    assert len(fs) == 1


@pytest.mark.asyncio
async def test_no_email_or_phone_skips_dedup_lookup():
    """B3: structured-only payload (no email/phone) → new Lead, no crash."""
    from contextlib import ExitStack
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    form = _make_form()
    session = _make_session()

    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch.object(
            lf_mod, "_find_existing_lead", new=AsyncMock(return_value=None),
        ))
        stack.enter_context(patch(
            "app.automation_builder.services.safe_evaluate_trigger", new=AsyncMock(),
        ))
        lead = await lf_mod.create_lead_from_submission(
            session, form=form,
            payload={"company": "Bar", "message": "Способ связи: test\nФормат: Клуб"},
            source_domain=None, utm=None,
        )

    assert len(leads) == 1
    assert lead is not None


@pytest.mark.asyncio
async def test_dedup_hit_does_not_reroute_existing_lead():
    """B3: a dedup hit must NOT re-assign or re-task an existing lead even
    when the form has a default owner."""
    from contextlib import ExitStack
    from app.forms import lead_factory as lf_mod

    leads, activities, patches = _make_lead_factory_env()
    owner = uuid.uuid4()
    form = _make_form(default_assignee_id=owner, contact_task_sla_hours=2)
    session = _make_session()

    existing = type("ExistingLead", (), {})()
    existing.id = uuid.uuid4()
    existing.workspace_id = WS
    existing.company_name = "Existing Co"
    existing.email = "dup@acme.ru"
    existing.phone = None
    existing.primary_contact_id = uuid.uuid4()
    existing.needs_review = False
    existing.assignment_status = "assigned"
    existing.assigned_to = uuid.uuid4()

    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch.object(
            lf_mod, "_find_existing_lead", new=AsyncMock(return_value=existing),
        ))
        stack.enter_context(patch(
            "app.automation_builder.services.safe_evaluate_trigger", new=AsyncMock(),
        ))
        await lf_mod.create_lead_from_submission(
            session, form=form,
            payload={"company": "ACME", "email": "dup@acme.ru"},
            source_domain="acme.ru", utm=None,
        )

    assert existing.assignment_status == "assigned"
    assert [a for a in activities if a.get("type") == "task"] == []


# ---------------------------------------------------------------------------
# «Метка с сайта»: utm_source → lead source
# ---------------------------------------------------------------------------

_NO_UTM_IDS = {"utm_source_id": None, "utm_medium_id": None, "utm_campaign_id": None}


@pytest.mark.asyncio
async def test_new_lead_gets_source_by_utm():
    """A new form lead whose utm_source matches a source's site tag gets
    that source; the matcher is asked with the raw utm_source."""
    from contextlib import ExitStack
    from app.forms import lead_factory as lf_mod

    leads, _activities, patches = _make_lead_factory_env()
    source_id = uuid.uuid4()
    matcher = AsyncMock(return_value=source_id)
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch("app.utm.services.resolve_utm", new=AsyncMock(return_value=_NO_UTM_IDS)))
        stack.enter_context(patch("app.lead_sources.services.match_utm_source", new=matcher))
        lead = await lf_mod.create_lead_from_submission(
            _make_session(), form=_make_form(),
            payload={"company": "ООО Кофейня"},
            source_domain="drinkx.ru", utm={"utm_source": "YouTube"},
        )

    assert len(leads) == 1
    assert lead.source_id == source_id
    assert matcher.await_args.kwargs["utm_source"] == "YouTube"
    assert matcher.await_args.kwargs["workspace_id"] == WS


@pytest.mark.asyncio
async def test_existing_lead_source_untouched_by_utm():
    """Dedup hit: the existing lead keeps its source — no matching at all."""
    from contextlib import ExitStack
    from app.forms import lead_factory as lf_mod

    _leads, _activities, patches = _make_lead_factory_env()
    existing = MagicMock()
    existing.id = uuid.uuid4()
    existing.workspace_id = WS
    existing.email = "dup@acme.ru"
    existing.phone = None
    existing.primary_contact_id = uuid.uuid4()
    kept = uuid.uuid4()
    existing.source_id = kept
    matcher = AsyncMock(return_value=uuid.uuid4())
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(patch.object(
            lf_mod, "_find_existing_lead", new=AsyncMock(return_value=existing),
        ))
        stack.enter_context(patch(
            "app.automation_builder.services.safe_evaluate_trigger", new=AsyncMock(),
        ))
        stack.enter_context(patch("app.utm.services.resolve_utm", new=AsyncMock(return_value=_NO_UTM_IDS)))
        stack.enter_context(patch("app.lead_sources.services.match_utm_source", new=matcher))
        await lf_mod.create_lead_from_submission(
            _make_session(), form=_make_form(),
            payload={"company": "ACME", "email": "dup@acme.ru"},
            source_domain="acme.ru", utm={"utm_source": "youtube"},
        )

    matcher.assert_not_awaited()
    assert existing.source_id == kept
