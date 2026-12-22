"""План 028: границы доступа — файлы, слияние лидов, входящие сообщения.

BUG-01. `POST /leads/{id}/activities` принимал `type="file"` вместе с
`file_url`, а скачивание и удаление отдавали этот `file_url` в хранилище как
ключ — с сервисным ключом, то есть к любому файлу бакета.

BUG-03. `POST /leads/{id}/merge` проверял доступ только к основному лиду из
пути; `GET /leads/{id}/duplicates` отдавал карточки коллег целиком.

BUG-04. `PATCH /api/inbox/messages/{id}/assign` сверял только рабочее
пространство.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from app.activity import files as files_svc
from app.activity.models import ActivityType
from app.activity.schemas import ActivityCreate
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")

WS = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
LEAD = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
ACT = uuid.UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
OTHER = uuid.UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


# --- BUG-01: ключ хранилища (без базы) ------------------------------------

def _file_activity(file_url):
    return SimpleNamespace(
        type=ActivityType.file.value, file_url=file_url, id=ACT, lead_id=LEAD
    )


def test_activity_create_schema_drops_server_only_fields():
    """Клиент не задаёт ни ключ файла, ни идентификатор письма."""
    payload = ActivityCreate.model_validate(
        {
            "type": "comment",
            "body": "x",
            "file_url": f"{OTHER}/{OTHER}/{OTHER}/secret.pdf",
            "file_kind": "pdf",
            "gmail_message_id": "abc",
        }
    ).model_dump()
    assert "file_url" not in payload
    assert "file_kind" not in payload
    assert "gmail_message_id" not in payload


FORGED_KEYS = [
    pytest.param(f"{OTHER}/{LEAD}/{ACT}/a.pdf", id="foreign_workspace"),
    pytest.param(f"{WS}/{LEAD}/{OTHER}/a.pdf", id="foreign_activity"),
    pytest.param(f"{WS}/{LEAD}/{ACT}/../../{OTHER}/a.pdf", id="traversal"),
    pytest.param(f"{WS}/../{ACT}/a.pdf", id="traversal_in_lead"),
    pytest.param(f"{WS}/{LEAD}/{ACT}", id="no_filename"),
    pytest.param(f"{WS}/{LEAD}/{ACT}/", id="empty_filename"),
    pytest.param(f"/{WS}/{LEAD}/{ACT}/a.pdf", id="leading_slash"),
    pytest.param(f"{WS}/{LEAD}/{ACT}/a.pdf?token=1", id="query"),
    pytest.param(f"{WS}/{LEAD}/{ACT}/a.pdf#x", id="fragment"),
    pytest.param(f"{WS}/{LEAD}/{ACT}\\a.pdf", id="backslash"),
    pytest.param(f"{WS}/{LEAD}/{ACT}/a\n.pdf", id="newline"),
    pytest.param("https://s3/file.pdf", id="absolute_url"),
    pytest.param("s3://bucket/секрет.pdf", id="scheme"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("key", FORGED_KEYS)
async def test_signed_url_refuses_a_key_that_is_not_the_rows_own(monkeypatch, key):
    client = SimpleNamespace(create_signed_url=AsyncMock(return_value="https://signed"))
    monkeypatch.setattr(files_svc, "get_storage_client", lambda: client)

    with pytest.raises(ValueError):
        await files_svc.signed_download_url(_file_activity(key), workspace_id=WS)
    client.create_signed_url.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("key", FORGED_KEYS)
async def test_delete_refuses_a_key_that_is_not_the_rows_own(monkeypatch, key):
    client = SimpleNamespace(delete=AsyncMock())
    monkeypatch.setattr(files_svc, "get_storage_client", lambda: client)
    db = MagicMock()
    db.delete = AsyncMock()

    with pytest.raises(ValueError):
        await files_svc.delete_file_activity(db, _file_activity(key), workspace_id=WS)
    client.delete.assert_not_awaited()
    db.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_own_key_still_downloads_and_deletes(monkeypatch):
    client = SimpleNamespace(
        create_signed_url=AsyncMock(return_value="https://signed"), delete=AsyncMock()
    )
    monkeypatch.setattr(files_svc, "get_storage_client", lambda: client)
    db = MagicMock()
    db.delete = AsyncMock()
    key = f"{WS}/{LEAD}/{ACT}/dogovor.pdf"

    assert await files_svc.signed_download_url(_file_activity(key), workspace_id=WS) == "https://signed"
    client.create_signed_url.assert_awaited_once_with(key=key, expires_in=300)
    await files_svc.delete_file_activity(db, _file_activity(key), workspace_id=WS)
    client.delete.assert_awaited_once_with(key=key)


@pytest.mark.asyncio
async def test_file_moved_by_a_lead_merge_still_downloads(monkeypatch):
    """Слияние дублей переносит строку на основной лид, а ключ остаётся под
    прежним — такой файл должен открываться."""
    client = SimpleNamespace(create_signed_url=AsyncMock(return_value="https://signed"))
    monkeypatch.setattr(files_svc, "get_storage_client", lambda: client)
    key = f"{WS}/{OTHER}/{ACT}/dogovor.pdf"  # OTHER — прежний лид-дубль

    assert await files_svc.signed_download_url(_file_activity(key), workspace_id=WS) == "https://signed"


# --- обвязка для проверок с базой -----------------------------------------

async def _user(db, workspace_id, role, name):
    from app.auth.models import User

    u = User(
        workspace_id=workspace_id,
        email=f"{name.lower()}-{uuid.uuid4().hex}@example.com",
        name=name,
        role=role,
    )
    db.add(u)
    await db.flush()
    return u


async def _lead(db, workspace_id, owner_id, name, *, phone=None):
    from app.leads import repositories as repo

    data = dict(company_name=name)
    if phone:
        data["phone"] = phone
    if owner_id is None:
        return await repo.create_lead(db, workspace_id, data)
    return await repo.create_lead(
        db, workspace_id, data, assigned_to=owner_id, assignment_status="assigned"
    )


async def call(db, actor, method, path, body=None):
    from app.auth.dependencies import current_user
    from app.db import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: actor
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            kwargs = {"json": body if body is not None else {}} if method != "GET" else {}
            return await c.request(method, path, **kwargs)
    finally:
        app.dependency_overrides.clear()


PHONE = "+7 999 123-45-67"


@pytest.fixture
async def team(db, workspace):
    """Менеджер со своим лидом, коллега со своим, лид в общей базе — все три
    с одним телефоном, то есть дубли друг друга."""
    me = await _user(db, workspace.id, "manager", "Me")
    colleague = await _user(db, workspace.id, "manager", "Colleague")
    head = await _user(db, workspace.id, "head", "Head")
    mine = await _lead(db, workspace.id, me.id, "Моя компания", phone=PHONE)
    mine_too = await _lead(db, workspace.id, me.id, "Моя вторая", phone=PHONE)
    theirs = await _lead(db, workspace.id, colleague.id, "Компания коллеги", phone=PHONE)
    pooled = await _lead(db, workspace.id, None, "Компания из базы", phone=PHONE)
    return SimpleNamespace(
        me=me, colleague=colleague, head=head,
        mine=mine, mine_too=mine_too, theirs=theirs, pooled=pooled,
        workspace=workspace,
    )


# --- BUG-01 через HTTP ------------------------------------------------------

@skip_no_pg
@pytest.mark.asyncio
@pytest.mark.parametrize("type_", ["file", "system", "stage_change", "ai_suggestion", "lead_assigned"])
async def test_server_only_activity_types_cannot_be_posted(db, team, type_):
    res = await call(
        db, team.me, "POST", f"/leads/{team.mine.id}/activities",
        {"type": type_, "body": "x", "file_url": f"{OTHER}/{OTHER}/{OTHER}/secret.pdf"},
    )
    assert res.status_code in (400, 422), res.text


@skip_no_pg
@pytest.mark.asyncio
async def test_comment_cannot_smuggle_a_file_url(db, team):
    res = await call(
        db, team.me, "POST", f"/leads/{team.mine.id}/activities",
        {"type": "comment", "body": "привет", "file_url": f"{OTHER}/{OTHER}/{OTHER}/secret.pdf"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["file_url"] is None


@skip_no_pg
@pytest.mark.asyncio
async def test_forged_file_row_gets_no_signed_url_and_deletes_nothing(db, team, monkeypatch):
    """Строка с чужим ключом, попавшая в базу до правки, не открывает файл."""
    from app.activity.models import Activity

    client = SimpleNamespace(
        create_signed_url=AsyncMock(return_value="https://signed/secret"), delete=AsyncMock()
    )
    monkeypatch.setattr(files_svc, "get_storage_client", lambda: client)
    forged = Activity(
        lead_id=team.mine.id, user_id=team.me.id, type=ActivityType.file.value,
        payload_json={}, body="x",
        file_url=f"{team.workspace.id}/{team.theirs.id}/{uuid.uuid4()}/secret.pdf",
    )
    db.add(forged)
    await db.flush()

    got = await call(db, team.me, "GET", f"/activities/{forged.id}/download")
    assert got.status_code == 404, got.text
    assert "signed" not in got.text
    removed = await call(db, team.me, "DELETE", f"/activities/{forged.id}/file")
    assert removed.status_code == 404, removed.text
    client.create_signed_url.assert_not_awaited()
    client.delete.assert_not_awaited()


# --- BUG-03: слияние и подсказка о дублях ---------------------------------

@skip_no_pg
@pytest.mark.asyncio
async def test_manager_cannot_merge_a_lead_that_is_not_theirs(db, team):
    target = team.theirs
    res = await call(
        db, team.me, "POST", f"/leads/{team.mine.id}/merge",
        {"duplicate_ids": [str(target.id)]},
    )
    assert res.status_code == 403, res.text
    await db.refresh(target)
    assert target.merged_into_id is None
    assert target.archived_at is None


@skip_no_pg
@pytest.mark.asyncio
async def test_one_foreign_lead_blocks_the_whole_merge(db, team):
    res = await call(
        db, team.me, "POST", f"/leads/{team.mine.id}/merge",
        {"duplicate_ids": [str(team.mine_too.id), str(team.theirs.id)]},
    )
    assert res.status_code == 403, res.text
    await db.refresh(team.mine_too)
    assert team.mine_too.merged_into_id is None


@skip_no_pg
@pytest.mark.asyncio
async def test_manager_merges_their_own_leads(db, team):
    res = await call(
        db, team.me, "POST", f"/leads/{team.mine.id}/merge",
        {"duplicate_ids": [str(team.mine_too.id)]},
    )
    assert res.status_code == 200, res.text
    await db.refresh(team.mine_too)
    assert team.mine_too.merged_into_id == team.mine.id


@skip_no_pg
@pytest.mark.asyncio
async def test_manager_merges_a_pool_copy_into_their_lead(db, team):
    """Копию клиента из общей базы менеджер вливает в свой лид (решение
    владельца 21.12.2026): лид ничей, коллег это не раскрывает."""
    res = await call(
        db, team.me, "POST", f"/leads/{team.mine.id}/merge",
        {"duplicate_ids": [str(team.pooled.id)]},
    )
    assert res.status_code == 200, res.text
    await db.refresh(team.pooled)
    assert team.pooled.merged_into_id == team.mine.id


@skip_no_pg
@pytest.mark.asyncio
async def test_head_merges_any_lead(db, team):
    res = await call(
        db, team.head, "POST", f"/leads/{team.mine.id}/merge",
        {"duplicate_ids": [str(team.theirs.id), str(team.pooled.id)]},
    )
    assert res.status_code == 200, res.text
    await db.refresh(team.theirs)
    assert team.theirs.merged_into_id == team.mine.id


@skip_no_pg
@pytest.mark.asyncio
async def test_duplicates_show_a_manager_own_and_pool_leads(db, team):
    res = await call(db, team.me, "GET", f"/leads/{team.mine.id}/duplicates")
    assert res.status_code == 200, res.text
    assert {row["id"] for row in res.json()} == {
        str(team.mine_too.id), str(team.pooled.id)
    }
    assert "Компания коллеги" not in res.text


@skip_no_pg
@pytest.mark.asyncio
async def test_duplicates_show_a_head_everything(db, team):
    res = await call(db, team.head, "GET", f"/leads/{team.mine.id}/duplicates")
    assert res.status_code == 200, res.text
    assert {row["id"] for row in res.json()} == {
        str(team.mine_too.id), str(team.theirs.id), str(team.pooled.id)
    }


# --- BUG-04: привязка входящего сообщения ----------------------------------

async def _message(db, workspace_id, lead_id):
    from app.inbox.models import InboxMessage

    msg = InboxMessage(
        workspace_id=workspace_id, lead_id=lead_id, channel="telegram",
        direction="inbound", body="Расшифровка звонка",
        external_id=f"tg_{uuid.uuid4().hex}",
    )
    db.add(msg)
    await db.flush()
    return msg


@skip_no_pg
@pytest.mark.asyncio
async def test_manager_cannot_take_a_message_from_a_colleagues_lead(db, team):
    msg = await _message(db, team.workspace.id, team.theirs.id)
    res = await call(
        db, team.me, "PATCH", f"/api/inbox/messages/{msg.id}/assign",
        {"lead_id": str(team.mine.id)},
    )
    assert res.status_code == 403, res.text
    assert "Расшифровка" not in res.text
    await db.refresh(msg)
    assert msg.lead_id == team.theirs.id


@skip_no_pg
@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["theirs", "pooled"])
async def test_manager_cannot_attach_a_message_to_a_lead_that_is_not_theirs(db, team, target):
    msg = await _message(db, team.workspace.id, None)
    res = await call(
        db, team.me, "PATCH", f"/api/inbox/messages/{msg.id}/assign",
        {"lead_id": str(getattr(team, target).id)},
    )
    assert res.status_code == 403, res.text
    await db.refresh(msg)
    assert msg.lead_id is None


@skip_no_pg
@pytest.mark.asyncio
async def test_manager_attaches_an_unassigned_message_to_their_own_lead(db, team):
    msg = await _message(db, team.workspace.id, None)
    res = await call(
        db, team.me, "PATCH", f"/api/inbox/messages/{msg.id}/assign",
        {"lead_id": str(team.mine.id)},
    )
    assert res.status_code == 200, res.text
    assert res.json()["lead_id"] == str(team.mine.id)


@skip_no_pg
@pytest.mark.asyncio
async def test_head_rehomes_an_assigned_message(db, team):
    msg = await _message(db, team.workspace.id, team.theirs.id)
    res = await call(
        db, team.head, "PATCH", f"/api/inbox/messages/{msg.id}/assign",
        {"lead_id": str(team.mine.id)},
    )
    assert res.status_code == 200, res.text
    assert res.json()["lead_id"] == str(team.mine.id)


@skip_no_pg
@pytest.mark.asyncio
async def test_message_cannot_be_attached_to_a_trashed_lead(db, team):
    from datetime import datetime, timezone

    team.mine.deleted_at = datetime.now(timezone.utc)
    await db.flush()
    msg = await _message(db, team.workspace.id, None)
    res = await call(
        db, team.head, "PATCH", f"/api/inbox/messages/{msg.id}/assign",
        {"lead_id": str(team.mine.id)},
    )
    assert res.status_code == 400, res.text


@skip_no_pg
@pytest.mark.asyncio
async def test_old_oversized_quantity_does_not_break_merge_or_card(db, team):
    """Старая запись с количеством выше нынешней границы (200 000 шт. из
    старого поля) не ломает ни карточку, ни ответ слияния: 22.12.2026
    слияние проходило, а экран получал 500 и «no valid duplicates»."""
    team.mine.deal_items = [{"equipment": "Aeromilk", "quantity": 200_000}]
    await db.flush()

    card = await call(db, team.me, "GET", f"/leads/{team.mine.id}")
    assert card.status_code == 200, card.text

    path, body = f"/leads/{team.mine.id}/merge", {"duplicate_ids": [str(team.pooled.id)]}
    res = await call(db, team.me, "POST", path, body)
    assert res.status_code == 200, res.text
    assert res.json()["deal_items"][0]["quantity"] == 200_000

    again = await call(db, team.me, "POST", path, body)
    assert again.status_code == 400
    assert "уже объединён" in again.json()["detail"]
