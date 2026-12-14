"""Регрессия плана 035 (трек T8): каналы, автоматизации, веб-формы.

- BUG-41: id сообщения Telegram без id чата — сообщения второго клиента
  совпадали с первым и молча выбрасывались.
- BUG-42: Gmail — исходящие разбирались по адресу менеджера, историческая
  загрузка запускала автоматизации и уведомления, общий ящик без владельца
  ронял задачу, письма цеплялись к лидам из корзины и архива.
- BUG-43: условия автоматизаций по этапу/воронке (UUID против строки) и
  тестовый запуск (письма терялись, веб-хук уходил до commit).
- BUG-44: веб-формы — дубли контактов и перезапись UTM на повторной заявке,
  обязательные поля не проверялись, счётчик заявок, очистка полей формы.

Тесты с базой — на PostgreSQL; без неё они пропускаются.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


# ===========================================================================
# BUG-41 — Telegram
# ===========================================================================

def _tg_update(chat_id: int, message_id: int, text: str = "Здравствуйте") -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": message_id,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id},
            "text": text,
        },
    }


@pytest.mark.asyncio
async def test_telegram_external_id_includes_chat_id():
    from app.inbox.adapters.telegram import TelegramAdapter

    adapter = TelegramAdapter(bot_token="x")
    a = await adapter.parse_webhook(_tg_update(100, 1))
    b = await adapter.parse_webhook(_tg_update(200, 1))
    assert a.external_id == "tg_100_1"
    assert b.external_id == "tg_200_1"


@skip_no_pg
@pytest.mark.asyncio
async def test_telegram_same_message_id_from_two_chats_both_persist(db, workspace):
    """Сообщение №1 от второго клиента больше не считается дублем первого."""
    from sqlalchemy import func, select

    from app.inbox.adapters.telegram import TelegramAdapter
    from app.inbox.message_services import receive
    from app.inbox.models import InboxMessage

    adapter = TelegramAdapter(bot_token="x")
    created = []
    for chat_id in (100, 200):
        payload = await adapter.parse_webhook(_tg_update(chat_id, 1, f"от {chat_id}"))
        _msg, was_created, _after = await receive(
            db, workspace_id=workspace.id, payload=payload
        )
        created.append(was_created)
    await db.flush()

    assert created == [True, True]
    count = await db.scalar(
        select(func.count())
        .select_from(InboxMessage)
        .where(InboxMessage.workspace_id == workspace.id)
    )
    assert count == 2

    # Повторная доставка того же обновления — по-прежнему дубль.
    again = await adapter.parse_webhook(_tg_update(100, 1))
    _msg, was_created, _after = await receive(db, workspace_id=workspace.id, payload=again)
    assert was_created is False


# ===========================================================================
# BUG-42 — Gmail
# ===========================================================================

MANAGER_EMAIL = "manager@drinkx-t8.ru"
CLIENT_EMAIL = "client@acme-coffee-t8.ru"


def _gmail(mid: str, *, frm: str, to: str, sent: bool = False, subject: str = "Станция") -> dict:
    return {
        "id": mid,
        "labelIds": ["SENT"] if sent else ["INBOX"],
        "snippet": "Добрый день, интересует кофейная станция",
        "payload": {
            "headers": [
                {"name": "From", "value": frm},
                {"name": "To", "value": to},
                {"name": "Subject", "value": subject},
                {"name": "Date", "value": "Mon, 14 Dec 2026 10:00:00 +0300"},
            ],
        },
    }


@pytest.fixture
def gmail_side_effects(monkeypatch):
    """Подменяет всё, что письмо может запустить наружу."""
    import app.automation_builder.services as automation_services
    import app.notifications.services as notification_services
    import app.scheduled.jobs as jobs
    from app.scheduled.celery_app import celery_app

    fx = SimpleNamespace(
        trigger=AsyncMock(),
        notify=AsyncMock(),
        refresh=MagicMock(),
        send_task=MagicMock(),
    )
    monkeypatch.setattr(automation_services, "safe_evaluate_trigger", fx.trigger)
    monkeypatch.setattr(notification_services, "safe_notify", fx.notify)
    monkeypatch.setattr(jobs, "lead_agent_refresh_suggestion", fx.refresh)
    monkeypatch.setattr(celery_app, "send_task", fx.send_task)
    return fx


async def _client_lead(db, workspace, *, assigned_to=None, **kw):
    from app.contacts.models import Contact
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace.id,
        company_name=kw.pop("company_name", "Кофейня Акме"),
        assignment_status="assigned" if assigned_to else "pool",
        assigned_to=assigned_to,
        **kw,
    )
    db.add(lead)
    await db.flush()
    db.add(Contact(
        workspace_id=workspace.id, lead_id=lead.id, name="Клиент", email=CLIENT_EMAIL,
    ))
    await db.flush()
    return lead


async def _activities(db, lead_id):
    from sqlalchemy import select

    from app.activity.models import Activity

    return (
        await db.execute(select(Activity).where(Activity.lead_id == lead_id, Activity.channel == "gmail"))
    ).scalars().all()


@skip_no_pg
@pytest.mark.asyncio
async def test_gmail_backfill_attaches_without_live_side_effects(
    db, workspace, user, gmail_side_effects, monkeypatch
):
    from app.inbox.processor import process_message

    monkeypatch.setattr(db, "commit", db.flush)
    lead = await _client_lead(db, workspace, assigned_to=user.id)

    ok = await process_message(
        db,
        raw_message=_gmail("bf-1", frm=CLIENT_EMAIL, to=MANAGER_EMAIL),
        user_id=user.id,
        workspace_id=workspace.id,
        backfill=True,
    )

    assert ok is True
    assert len(await _activities(db, lead.id)) == 1  # письмо в карточке для контекста
    gmail_side_effects.trigger.assert_not_awaited()
    gmail_side_effects.notify.assert_not_awaited()
    gmail_side_effects.refresh.apply_async.assert_not_called()
    gmail_side_effects.send_task.assert_not_called()


@skip_no_pg
@pytest.mark.asyncio
async def test_gmail_live_sync_keeps_side_effects(
    db, workspace, user, gmail_side_effects, monkeypatch
):
    """Обычная синхронизация каждые 5 минут работает как раньше."""
    from app.inbox.processor import process_message

    monkeypatch.setattr(db, "commit", db.flush)
    lead = await _client_lead(db, workspace, assigned_to=user.id)

    ok = await process_message(
        db,
        raw_message=_gmail("live-1", frm=CLIENT_EMAIL, to=MANAGER_EMAIL),
        user_id=user.id,
        workspace_id=workspace.id,
    )

    assert ok is True
    assert len(await _activities(db, lead.id)) == 1
    gmail_side_effects.trigger.assert_awaited_once()
    assert gmail_side_effects.trigger.await_args.kwargs["trigger"] == "inbox_match"
    gmail_side_effects.notify.assert_awaited_once()
    gmail_side_effects.refresh.apply_async.assert_called_once()


@skip_no_pg
@pytest.mark.asyncio
async def test_gmail_live_unknown_sender_still_dispatches_auto_create(
    db, workspace, user, gmail_side_effects, monkeypatch
):
    from app.inbox.processor import process_message

    monkeypatch.setattr(db, "commit", db.flush)
    await process_message(
        db,
        raw_message=_gmail("live-2", frm="buyer@new-chain-t8.ru", to=MANAGER_EMAIL),
        user_id=user.id,
        workspace_id=workspace.id,
    )
    gmail_side_effects.send_task.assert_called_once()
    args = gmail_side_effects.send_task.call_args.kwargs["args"]
    assert args[1] == str(user.id)
    assert args[2] == "buyer@new-chain-t8.ru"


@skip_no_pg
@pytest.mark.asyncio
async def test_gmail_outbound_matches_recipient_not_manager(
    db, workspace, user, gmail_side_effects, monkeypatch
):
    """Исходящее письмо менеджера клиенту ложится в карточку клиента; на
    адрес менеджера не появляется ни контакта, ни лида."""
    from sqlalchemy import select

    from app.contacts.models import Contact
    from app.inbox.processor import process_message

    monkeypatch.setattr(db, "commit", db.flush)
    lead = await _client_lead(db, workspace, assigned_to=user.id)

    ok = await process_message(
        db,
        raw_message=_gmail("out-1", frm=MANAGER_EMAIL, to=CLIENT_EMAIL, sent=True),
        user_id=user.id,
        workspace_id=workspace.id,
    )

    assert ok is True
    acts = await _activities(db, lead.id)
    assert len(acts) == 1 and acts[0].direction == "outbound"
    manager_contacts = (
        await db.execute(select(Contact.id).where(Contact.email == MANAGER_EMAIL))
    ).all()
    assert manager_contacts == []
    gmail_side_effects.send_task.assert_not_called()
    gmail_side_effects.notify.assert_not_awaited()


@skip_no_pg
@pytest.mark.asyncio
async def test_gmail_outbound_to_unknown_never_creates_lead(
    db, workspace, user, gmail_side_effects, monkeypatch
):
    from app.inbox.processor import process_message

    monkeypatch.setattr(db, "commit", db.flush)
    await process_message(
        db,
        raw_message=_gmail("out-2", frm=MANAGER_EMAIL, to="someone@unknown-corp-t8.ru", sent=True),
        user_id=user.id,
        workspace_id=workspace.id,
    )
    gmail_side_effects.send_task.assert_not_called()


@skip_no_pg
@pytest.mark.asyncio
async def test_gmail_backfill_unknown_sender_never_creates_lead(
    db, workspace, user, gmail_side_effects, monkeypatch
):
    from app.inbox.processor import process_message

    monkeypatch.setattr(db, "commit", db.flush)
    await process_message(
        db,
        raw_message=_gmail("bf-2", frm="buyer@new-chain-t8.ru", to=MANAGER_EMAIL),
        user_id=user.id,
        workspace_id=workspace.id,
        backfill=True,
    )
    gmail_side_effects.send_task.assert_not_called()


@skip_no_pg
@pytest.mark.asyncio
async def test_gmail_workspace_mailbox_passes_none_not_string(
    db, workspace, gmail_side_effects, monkeypatch
):
    from app.inbox.processor import process_message

    monkeypatch.setattr(db, "commit", db.flush)
    await process_message(
        db,
        raw_message=_gmail("ws-1", frm="buyer@new-chain-t8.ru", to="sales@drinkx-t8.ru"),
        user_id=None,
        workspace_id=workspace.id,
    )
    args = gmail_side_effects.send_task.call_args.kwargs["args"]
    assert args[1] is None


@pytest.mark.parametrize("channel_user_id", [None, "None"])
def test_auto_create_task_accepts_mailbox_without_owner(monkeypatch, channel_user_id):
    """`UUID("None")` больше не роняет задачу (и для задач, что уже в очереди)."""
    import app.scheduled.jobs as jobs

    runner = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(jobs, "_run_auto_create_or_ignore", runner)
    jobs.auto_create_lead_from_email(
        str(uuid.uuid4()), channel_user_id, "a@b.ru", "s", "b", "gid", ""
    )
    assert runner.await_args.kwargs["channel_user_id"] is None


@skip_no_pg
@pytest.mark.asyncio
async def test_matcher_skips_trashed_and_archived_leads(db, workspace):
    from app.contacts.models import Contact
    from app.inbox.matcher import match_email
    from app.leads.models import Lead

    now = datetime.now(timezone.utc)
    trashed = Lead(workspace_id=workspace.id, company_name="В корзине",
                   assignment_status="pool", deleted_at=now)
    archived = Lead(workspace_id=workspace.id, company_name="В архиве",
                    assignment_status="pool", archived_at=now, email="old@archived-t8.ru",
                    website="https://archived-t8.ru")
    db.add_all([trashed, archived])
    await db.flush()
    db.add(Contact(workspace_id=workspace.id, lead_id=trashed.id, name="К", email="c@trashed-t8.ru"))
    await db.flush()

    for addr in ("c@trashed-t8.ru", "old@archived-t8.ru", "boss@archived-t8.ru"):
        m = await match_email(db, from_email=addr, to_emails=[], workspace_id=workspace.id)
        assert m.lead_id is None, addr

    # Живой лид с той же почтой — находится.
    live = Lead(workspace_id=workspace.id, company_name="Живой",
                assignment_status="pool", email="old@archived-t8.ru")
    db.add(live)
    await db.flush()
    m = await match_email(db, from_email="old@archived-t8.ru", to_emails=[], workspace_id=workspace.id)
    assert m.lead_id == live.id


# ===========================================================================
# BUG-43 — автоматизации
# ===========================================================================

def _lead_ns(stage_id, pipeline_id):
    return SimpleNamespace(stage_id=stage_id, pipeline_id=pipeline_id)


def test_condition_matches_uuid_fields_against_json_strings():
    from app.automation_builder.condition import evaluate

    stage, other_stage, pipeline = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    lead = _lead_ns(stage, pipeline)

    def cond(field, op, value):
        return {"all": [{"field": field, "op": op, "value": value}]}

    assert evaluate(cond("stage_id", "eq", str(stage)), lead) is True
    assert evaluate(cond("stage_id", "eq", str(other_stage)), lead) is False
    assert evaluate(cond("stage_id", "neq", str(stage)), lead) is False
    assert evaluate(cond("stage_id", "neq", str(other_stage)), lead) is True
    assert evaluate(cond("stage_id", "in", [str(other_stage), str(stage)]), lead) is True
    assert evaluate(cond("stage_id", "in", [str(other_stage)]), lead) is False
    assert evaluate(cond("pipeline_id", "eq", str(pipeline)), lead) is True
    assert evaluate(cond("pipeline_id", "neq", str(pipeline)), lead) is False


class _AsyncCM:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False


@pytest.mark.asyncio
async def test_test_fire_defers_step0_http_request():
    """Тестовый запуск не дёргает веб-хук внутри транзакции: шаг 0 ждёт
    планировщика, как у живого срабатывания."""
    from app.automation_builder import services as svc

    automation = MagicMock()
    automation.id = uuid.uuid4()
    automation.steps_json = [
        {"type": "http_request", "config": {"url": "https://hooks.example.com/x", "method": "POST"}},
    ]
    lead = MagicMock()
    lead.id = uuid.uuid4()
    lead_result = MagicMock()
    lead_result.scalar_one_or_none = MagicMock(return_value=lead)
    db = AsyncMock()
    db.execute = AsyncMock(return_value=lead_result)
    db.begin_nested = MagicMock(return_value=_AsyncCM())

    step_rows: list[dict] = []

    async def fake_create_run(_db, **kw):
        return SimpleNamespace(id=uuid.uuid4(), **kw)

    async def fake_create_step_run(_db, **kw):
        step_rows.append(kw)

    dispatch = AsyncMock()
    with patch("app.automation_builder.repositories.get_by_id", new=AsyncMock(return_value=automation)), \
         patch("app.automation_builder.repositories.create_run", new=fake_create_run), \
         patch("app.automation_builder.repositories.create_step_run", new=fake_create_step_run), \
         patch.object(svc, "_dispatch_step", new=dispatch):
        run = await svc.test_fire(
            db, workspace_id=uuid.uuid4(), automation_id=automation.id, lead_id=lead.id
        )

    dispatch.assert_not_awaited()
    assert run.status == "success"
    assert len(step_rows) == 1
    assert step_rows[0]["status"] == "pending"
    assert step_rows[0]["executed_at"] is None


@pytest.mark.asyncio
async def test_test_fire_endpoint_collects_and_flushes_emails_after_commit():
    """Письмо шага «Отправить шаблон» не теряется: сборщик есть, а
    отправка идёт после commit."""
    from app.automation_builder import routers as routers_mod
    from app.automation_builder.dispatch import PendingDispatch, append_pending_dispatch

    order: list[str] = []
    appended: list[bool] = []

    async def fake_test_fire(_db, **_kw):
        appended.append(append_pending_dispatch(PendingDispatch(
            activity_id=uuid.uuid4(), to="c@x.ru", subject="s", body="b",
            automation_id=uuid.uuid4(), template_id=uuid.uuid4(),
        )))
        return SimpleNamespace(status="success")

    db = AsyncMock()
    db.commit = AsyncMock(side_effect=lambda: order.append("commit"))
    flushed: list[list] = []

    async def fake_flush(pending, **_kw):
        order.append("flush")
        flushed.append(list(pending))

    user = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4())
    with patch.object(routers_mod.svc, "test_fire", new=fake_test_fire), \
         patch.object(routers_mod, "log_audit_event", new=AsyncMock()), \
         patch.object(routers_mod, "flush_pending_email_dispatches", new=fake_flush), \
         patch.object(routers_mod, "AutomationRunOut", MagicMock()):
        await routers_mod.test_fire_automation_endpoint(
            uuid.uuid4(),
            SimpleNamespace(lead_id=uuid.uuid4()),
            db=db,
            user=user,
        )

    assert appended == [True]
    assert order == ["commit", "flush"]
    assert len(flushed) == 1 and len(flushed[0]) == 1


# ===========================================================================
# BUG-44 — веб-формы
# ===========================================================================

async def _form(db, workspace, **kw):
    from app.forms.models import WebForm

    form = WebForm(
        workspace_id=workspace.id,
        name="Сайт",
        slug=f"site-{uuid.uuid4().hex[:8]}",
        fields_json=kw.pop("fields_json", []),
        **kw,
    )
    db.add(form)
    await db.flush()
    return form


async def _contacts(db, lead_id):
    from sqlalchemy import select

    from app.contacts.models import Contact

    return (await db.execute(select(Contact).where(Contact.lead_id == lead_id))).scalars().all()


@skip_no_pg
@pytest.mark.asyncio
async def test_repeat_submission_keeps_contacts_and_original_utm(db, workspace):
    from app.forms.lead_factory import create_lead_from_submission

    form = await _form(db, workspace)
    first = await create_lead_from_submission(
        db, form=form,
        payload={"company_name": "Ромашка", "email": "Client@Romashka-t8.ru"},
        source_domain=None, utm={"utm_source": "google", "utm_campaign": "spring"},
    )
    original_source = first.utm_source_id
    original_campaign = first.utm_campaign_id
    assert original_source is not None

    second = await create_lead_from_submission(
        db, form=form,
        payload={"company_name": "Ромашка", "email": "client@romashka-t8.ru"},
        source_domain=None, utm={"utm_source": "yandex", "utm_campaign": "autumn"},
    )

    assert second.id == first.id
    assert len(await _contacts(db, first.id)) == 1
    assert second.utm_source_id == original_source
    assert second.utm_campaign_id == original_campaign


@skip_no_pg
@pytest.mark.asyncio
async def test_repeat_submission_contact_takes_submitted_data(db, workspace):
    """Лид завели вручную, контактов нет. Заявка с сайта по его телефону даёт
    контакт с почтой и телефоном из заявки, а не копию полей лида; повтор
    той же заявки второй контакт не создаёт."""
    from app.forms.lead_factory import create_lead_from_submission
    from app.leads.models import Lead

    lead = Lead(workspace_id=workspace.id, company_name="Ромашка",
                assignment_status="pool", phone="+7 900 111-22-33")
    db.add(lead)
    await db.flush()
    form = await _form(db, workspace)
    payload = {"company_name": "Ромашка", "email": "Buyer@Romashka2-t8.ru", "phone": "8 (900) 111-22-33"}

    for _ in range(2):
        got = await create_lead_from_submission(db, form=form, payload=payload, source_domain=None)
        assert got.id == lead.id

    contacts = await _contacts(db, lead.id)
    assert len(contacts) == 1
    assert contacts[0].email == "Buyer@Romashka2-t8.ru"
    assert contacts[0].phone == "8 (900) 111-22-33"


@skip_no_pg
@pytest.mark.asyncio
async def test_update_form_clears_nullable_fields(db, workspace, user):
    from app.forms.services import update_form

    form = await _form(
        db, workspace,
        redirect_url="https://drinkx.ru/thanks",
        default_assignee_id=user.id,
        notify_email="sales@drinkx.ru",
    )

    updated = await update_form(
        db, form_id=form.id, workspace_id=workspace.id,
        patch={"default_assignee_id": None, "redirect_url": None, "notify_email": None,
               "is_active": None},
    )

    assert updated.default_assignee_id is None
    assert updated.redirect_url is None
    assert updated.notify_email is None
    assert updated.is_active is True  # None для обязательного поля = «не менять»


@skip_no_pg
@pytest.mark.asyncio
async def test_submissions_counter_increments_in_database(db, workspace):
    """Счётчик прибавляет в базе, а не по устаревшему числу в памяти."""
    from sqlalchemy import update

    from app.forms.models import WebForm
    from app.forms.repositories import increment_submissions_count

    form = await _form(db, workspace)
    # Другой запрос уже успел записать свои заявки, наш объект об этом не знает.
    await db.execute(
        update(WebForm).where(WebForm.id == form.id).values(submissions_count=5)
        .execution_options(synchronize_session=False)
    )
    assert form.submissions_count == 0

    await increment_submissions_count(db, form=form)
    await db.refresh(form)
    assert form.submissions_count == 6


def _submit_form_stub(fields_json):
    return SimpleNamespace(
        id=uuid.uuid4(), workspace_id=uuid.uuid4(), slug="site-t8", name="Сайт",
        fields_json=fields_json, is_active=True, ingest_token=None,
        redirect_url=None, notify_email=None, autoreply_enabled=False,
    )


async def _call_submit(form, payload):
    from app.forms import public_routers as public_mod

    redis = AsyncMock()
    redis.incr = AsyncMock(return_value=1)
    db = AsyncMock()
    db.add = MagicMock()
    lead = SimpleNamespace(id=uuid.uuid4(), company_name="X")
    create = AsyncMock(return_value=lead)
    submissions: list[dict] = []
    with patch("app.forms.public_routers.get_bytes_redis", return_value=redis), \
         patch("app.forms.repositories.get_by_slug", new=AsyncMock(return_value=form)), \
         patch.object(public_mod, "create_lead_from_submission", new=create), \
         patch.object(public_mod, "FormSubmission", lambda **kw: submissions.append(kw) or MagicMock()), \
         patch("app.forms.repositories.increment_submissions_count", new=AsyncMock()), \
         patch.object(public_mod, "_notify_workspace_admins", new=AsyncMock()), \
         patch.object(public_mod, "_send_lead_email_notification", new=AsyncMock()), \
         patch.object(public_mod, "_send_autoreply", new=AsyncMock()):
        req = MagicMock()
        req.headers = {}
        result = await public_mod.submit_form(slug=form.slug, request=req, payload=payload, db=db)
    return result, create, submissions


_REQUIRED_FIELDS = [
    {"key": "company_name", "label": "Компания", "type": "text", "required": True},
    {"key": "phone", "label": "Телефон", "type": "phone", "required": True},
    {"key": "comment", "label": "Комментарий", "type": "textarea", "required": False},
]


@pytest.mark.asyncio
async def test_embed_submit_missing_required_field_is_422():
    from fastapi import HTTPException

    from app.forms.embed import EMBED_MARKER_KEY

    form = _submit_form_stub(_REQUIRED_FIELDS)
    with pytest.raises(HTTPException) as ei:
        await _call_submit(form, {"company_name": "Ромашка", "phone": "  ", EMBED_MARKER_KEY: "1"})
    assert ei.value.status_code == 422
    assert "Телефон" in ei.value.detail
    assert "Компания" not in ei.value.detail


@pytest.mark.asyncio
async def test_embed_submit_complete_passes_and_marker_is_not_stored():
    from app.forms.embed import EMBED_MARKER_KEY

    form = _submit_form_stub(_REQUIRED_FIELDS)
    result, create, submissions = await _call_submit(
        form, {"company_name": "Ромашка", "phone": "+79001112233", EMBED_MARKER_KEY: "1"}
    )
    assert result["ok"] is True
    assert EMBED_MARKER_KEY not in create.await_args.kwargs["payload"]
    assert EMBED_MARKER_KEY not in submissions[0]["raw_payload"]


@pytest.mark.asyncio
async def test_server_to_server_freeform_payload_is_not_validated():
    """Сайт со своего сервера шлёт `company` вместо `company_name` и без
    телефона — заявка принимается, как и раньше."""
    form = _submit_form_stub(_REQUIRED_FIELDS)
    result, create, _ = await _call_submit(form, {"company": "ООО Ромашка", "email": "a@b.ru"})
    assert result["ok"] is True
    create.assert_awaited_once()


def test_embed_js_runs_browser_validation_and_sets_marker():
    from app.forms.embed import EMBED_MARKER_KEY, generate_embed_js

    form = SimpleNamespace(slug="site-t8", name="Сайт", redirect_url=None, fields_json=_REQUIRED_FIELDS)
    js = generate_embed_js(form, api_base_url="https://crm.example")
    assert "form.reportValidity()" in js
    assert f'"markerKey": "{EMBED_MARKER_KEY}"' in js
    assert "payload[CONFIG.markerKey]" in js
