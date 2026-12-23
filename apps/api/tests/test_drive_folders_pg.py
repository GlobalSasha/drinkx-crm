"""Папка клиента в карточке лида: привязка, просмотр, доступ, слияние.
Needs PostgreSQL."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")
pytestmark = [skip_no_pg, pytest.mark.asyncio]

NOW = datetime.now(timezone.utc)

# id, родитель, название, тип, сколько часов назад изменён
TREE = [
    ("root", None, "Партнеры", "folder", 0),
    ("lenta", "root", "Лента", "folder", 0),
    ("lenta-docs", "lenta", "Договоры", "folder", 0),
    ("lenta-old", "lenta-docs", "Архив", "folder", 0),
    ("lavka", "root", "Яндекс Лавка", "folder", 0),
    ("five", "root", "Пятерочка", "folder", 0),
    ("dist", "root", "Дистрибьюторы", "folder", 0),
    ("proxima", "dist", "Проксима", "folder", 0),
    ("common", "root", "общие", "folder", 0),
    ("f1", "lenta", "Приёмка Лента.pdf", "pdf", 5),
    ("f2", "lenta", "ТТК.xlsx", "excel", 1),
    ("f3", "lenta-docs", "договор 100%_финал.docx", "word", 3),
    ("f4", "lenta-old", "Старая приемка", "gdoc", 90),
    ("f5", "lavka", "Секрет Лавки.pdf", "pdf", 2),
]


@pytest.fixture
def drive_on(monkeypatch):
    from app.config import get_settings

    s = get_settings()
    for field in ("service_account", "wif_provider", "signing_key_id", "signing_key_file"):
        monkeypatch.setattr(s, f"drive_{field}", "x")
    monkeypatch.setattr(s, "drive_root_folder_id", "root")


async def _fill(db, synced_at=None):
    from sqlalchemy import delete

    from app.drive.models import DriveItem, DriveUpload

    # Обработчики записи делают commit, а таблица одна на всю установку:
    # строки прошлого теста остаются, поэтому начинаем с чистой.
    await db.execute(delete(DriveItem))
    await db.execute(delete(DriveUpload))
    db.add_all([
        DriveItem(
            id=i, parent_id=parent, name=name, kind=kind,
            url=f"https://drive.google.com/{i}", synced_at=synced_at or NOW,
            modified_at=None if kind == "folder" else NOW - timedelta(hours=hours),
        )
        for i, parent, name, kind, hours in TREE
    ])
    await db.flush()


@pytest.fixture
async def mirror(db, drive_on):
    await _fill(db)


async def _user(db, workspace, name, role="manager"):
    from app.auth.models import User

    u = User(workspace_id=workspace.id, email=f"{uuid.uuid4().hex}@example.com", name=name, role=role)
    db.add(u)
    await db.flush()
    return u


async def _lead(db, workspace, owner, name="Лента", **kw):
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace.id, company_name=name, tags_json=[],
        assignment_status="assigned" if owner else "pool",
        assigned_to=owner.id if owner else None, **kw,
    )
    db.add(lead)
    await db.flush()
    return lead


async def _call(db, actor, method, path, **kwargs):
    from app.auth.dependencies import current_user
    from app.db import get_db
    from app.main import app as api

    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[current_user] = lambda: actor
    try:
        async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as c:
            return await c.request(method, path, **kwargs)
    finally:
        api.dependency_overrides.clear()


async def _feed(db, lead):
    from app.activity.models import Activity

    return (await db.scalars(select(Activity.body).where(Activity.lead_id == lead.id))).all()


async def test_hidden_when_not_configured(db, workspace, user):
    lead = await _lead(db, workspace, user)
    r = await _call(db, user, "GET", f"/leads/{lead.id}/drive")
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert (await _call(db, user, "GET", f"/leads/{lead.id}/drive/items")).status_code == 404
    r = await _call(db, user, "PUT", f"/leads/{lead.id}/drive", json={"folder_id": "lenta"})
    assert r.status_code == 404


async def test_not_ready_then_stale(db, workspace, user, drive_on):
    from sqlalchemy import delete

    from app.drive.models import DriveItem

    await db.execute(delete(DriveItem))
    lead = await _lead(db, workspace, user)
    assert (await _call(db, user, "GET", f"/leads/{lead.id}/drive")).json()["ready"] is False
    await _fill(db, NOW - timedelta(hours=2))
    body = (await _call(db, user, "GET", f"/leads/{lead.id}/drive")).json()
    assert body["ready"] and body["stale"]


async def test_suggest_link_browse_unlink(db, workspace, user, mirror):
    lead = await _lead(db, workspace, user, "ООО «Лента»")
    path = f"/leads/{lead.id}/drive"
    body = (await _call(db, user, "GET", path)).json()
    assert body["folder"] is None
    assert [s["id"] for s in body["suggestions"]] == ["lenta"]
    assert body["suggestions"][0]["files_total"] == 4

    body = (await _call(db, user, "PUT", path, json={"folder_id": "lenta"})).json()
    assert body["folder"]["path"] == ["Партнеры", "Лента"]
    assert body["latest"]["name"] == "ТТК.xlsx"
    assert body["groups"] == ["documents", "tables", "pdf"]
    assert body["shared_leads"] == 0

    top = (await _call(db, user, "GET", f"{path}/items")).json()
    assert [f["name"] for f in top["folders"]] == ["Договоры"]
    assert top["folders"][0]["files_total"] == 2
    assert [f["id"] for f in top["files"]] == ["f2", "f1"]  # новые сверху

    sub = (await _call(db, user, "GET", f"{path}/items?folder=lenta-old")).json()
    assert [b["name"] for b in sub["breadcrumbs"]] == ["Лента", "Договоры", "Архив"]
    assert [f["id"] for f in sub["files"]] == ["f4"]

    r = await _call(db, user, "DELETE", path)
    assert r.json()["folder"] is None and lead.drive_linked_by is None
    assert await _feed(db, lead) == [
        "Привязана папка на Google Диске: «Лента»",
        "Отвязана папка на Google Диске: «Лента»",
    ]


async def test_search_covers_the_whole_client_folder_only(db, workspace, user, mirror):
    lead = await _lead(db, workspace, user, drive_folder_id="lenta")
    path = f"/leads/{lead.id}/drive/items"
    # «ё» и «е» — одно и то же; ищем и во вложенных, показываем, где лежит.
    found = (await _call(db, user, "GET", path, params={"q": "ПРИЕМКА"})).json()
    assert {f["id"]: f["path"] for f in found["files"]} == {
        "f1": ["Лента"], "f4": ["Лента", "Договоры", "Архив"],
    }
    assert (await _call(db, user, "GET", path, params={"q": "лавки"})).json()["total"] == 0
    # % и _ — обычные символы, а не шаблон.
    assert (await _call(db, user, "GET", path, params={"q": "100%_ф"})).json()["total"] == 1
    assert (await _call(db, user, "GET", path, params={"q": "%"})).json()["total"] == 1
    docs = (await _call(db, user, "GET", path, params={"group": "documents"})).json()
    assert [f["id"] for f in docs["files"]] == ["f3", "f4"] and docs["folders"] == []
    dirs = (await _call(db, user, "GET", path, params={"q": "договор"})).json()
    assert [f["id"] for f in dirs["folders"]] == ["lenta-docs"]
    assert (await _call(db, user, "GET", path, params={"group": "nope"})).status_code == 422


async def test_cannot_reach_another_clients_folder(db, workspace, user, mirror):
    lead = await _lead(db, workspace, user, drive_folder_id="lenta")
    for foreign in ("lavka", "root", "f5", "nope"):
        r = await _call(db, user, "GET", f"/leads/{lead.id}/drive/items?folder={foreign}")
        assert r.status_code == 404, foreign


async def test_access_follows_the_lead(db, workspace, user, mirror):
    from app.leads.models import LeadParticipant

    stranger = await _user(db, workspace, "Антон")
    lead = await _lead(db, workspace, user, drive_folder_id="lenta")
    path = f"/leads/{lead.id}/drive"
    writes = [("PUT", path, {"json": {"folder_id": "lavka"}}), ("DELETE", path, {})]

    for method, url, kw in [("GET", path, {}), ("GET", f"{path}/items", {}),
                            ("GET", f"{path}/folders", {}), *writes]:
        assert (await _call(db, stranger, method, url, **kw)).status_code == 404, url

    db.add(LeadParticipant(lead_id=lead.id, user_id=stranger.id))
    await db.flush()
    assert (await _call(db, stranger, "GET", f"{path}/items")).status_code == 200
    for method, url, kw in [("GET", f"{path}/folders", {}), *writes]:
        assert (await _call(db, stranger, method, url, **kw)).status_code == 403, url
    assert lead.drive_folder_id == "lenta"

    lead.drive_folder_id = None
    await db.flush()
    assert (await _call(db, stranger, "GET", path)).json()["suggestions"] == []


async def test_picker_and_service_folders(db, workspace, user, mirror):
    lead = await _lead(db, workspace, user, "Проксима")
    path = f"/leads/{lead.id}/drive"
    # Клиент внутри «Дистрибьюторов» предлагается, сама папка — нет.
    body = (await _call(db, user, "GET", path)).json()
    assert [s["path"] for s in body["suggestions"]] == [["Партнеры", "Дистрибьюторы", "Проксима"]]
    top = {f["id"]: f for f in (await _call(db, user, "GET", f"{path}/folders")).json()["folders"]}
    assert not top["dist"]["linkable"] and top["dist"]["has_folders"]
    assert not top["common"]["linkable"] and top["lenta"]["linkable"]
    inside = (await _call(db, user, "GET", f"{path}/folders?parent=dist")).json()
    assert [b["name"] for b in inside["breadcrumbs"]] == ["Партнеры", "Дистрибьюторы"]
    found = (await _call(db, user, "GET", f"{path}/folders", params={"q": "прокс"})).json()
    assert [f["id"] for f in found["folders"]] == ["proxima"]
    for bad, status in (("dist", 400), ("root", 400), ("f1", 404), ("nope", 404)):
        r = await _call(db, user, "PUT", path, json={"folder_id": bad})
        assert r.status_code == status, bad


async def test_shared_and_missing_folder(db, workspace, user, mirror):
    lead = await _lead(db, workspace, user, "Пятёрочка", drive_folder_id="five")
    await _lead(db, workspace, None, "Пятёрочка Москва", drive_folder_id="five")
    await _lead(db, workspace, None, "Архивный", drive_folder_id="five", archived_at=NOW)
    assert (await _call(db, user, "GET", f"/leads/{lead.id}/drive")).json()["shared_leads"] == 1

    # Предупредить надо до привязки — и в подсказке, и в выборе вручную.
    other = await _lead(db, workspace, user, "Пятёрочка")
    body = (await _call(db, user, "GET", f"/leads/{other.id}/drive")).json()
    assert [(s["id"], s["linked_leads"]) for s in body["suggestions"]] == [("five", 2)]
    picked = (await _call(db, user, "GET", f"/leads/{other.id}/drive/folders")).json()["folders"]
    assert {f["id"]: f["linked_leads"] for f in picked}["five"] == 2

    lead.drive_folder_id = "gone"
    await db.flush()
    body = (await _call(db, user, "GET", f"/leads/{lead.id}/drive")).json()
    assert body["missing"] and body["folder"] is None


async def test_matches_for_leaders_only(db, workspace, user, admin_user, mirror):
    linked = await _lead(db, workspace, user, "Лента СПб", drive_folder_id="lenta-docs")
    free = await _lead(db, workspace, None, "Пятёрочка (Pyaterochka)")
    await _lead(db, workspace, None, "Совсем другое")
    assert (await _call(db, user, "GET", "/drive/matches")).status_code == 403
    items = {
        i["folder"]["id"]: i
        for i in (await _call(db, admin_user, "GET", "/drive/matches")).json()["items"]
    }
    assert set(items) == {"lenta", "lavka", "five", "proxima", "lenta-docs"}
    assert [x["id"] for x in items["five"]["candidates"]] == [str(free.id)]
    assert [x["id"] for x in items["lenta-docs"]["linked"]] == [str(linked.id)]
    # У лида папка уже есть — в кандидаты «Ленты» он не попадает.
    assert items["lenta"]["candidates"] == []


async def test_merge_takes_or_keeps_the_folder(db, workspace, user, mirror):
    from app.leads.dedup import merge_leads

    async def merge(master, *dups):
        await merge_leads(
            db, workspace_id=workspace.id, master_id=master.id,
            duplicate_ids=[d.id for d in dups], user_id=user.id,
        )

    empty = await _lead(db, workspace, user)
    await merge(empty, await _lead(db, workspace, user, drive_folder_id="lenta",
                                   drive_linked_by=user.id, drive_linked_at=NOW))
    assert (empty.drive_folder_id, empty.drive_linked_by) == ("lenta", user.id)
    assert not any("другая папка" in b for b in await _feed(db, empty))

    own = await _lead(db, workspace, user, drive_folder_id="lenta")
    await merge(own, await _lead(db, workspace, user, drive_folder_id="lavka"),
                await _lead(db, workspace, user, drive_folder_id="lenta"))
    assert own.drive_folder_id == "lenta"
    assert [b for b in await _feed(db, own) if "другая папка" in b] == [
        "У дубля была другая папка на Google Диске: «Яндекс Лавка». "
        "Она осталась на Диске, к этому лиду не привязана"
    ]


async def test_sync_replaces_the_copy_and_survives_failure(db, workspace, user, mirror, monkeypatch):
    from app.drive import sync
    from app.drive.client import DriveError
    from app.drive.models import DriveItem

    lead = await _lead(db, workspace, user, drive_folder_id="lavka")
    folder = "application/vnd.google-apps.folder"

    async def broken():
        raise DriveError("network")

    monkeypatch.setattr(sync, "list_everything", broken)
    with pytest.raises(DriveError):
        await sync.sync_drive(db)
    assert len((await db.scalars(select(DriveItem.id))).all()) == len(TREE)

    async def fresh():
        return [
            {"id": "root", "name": "Партнеры", "mimeType": folder},
            {"id": "lenta", "name": "Лента 2", "mimeType": folder, "parents": ["root"]},
        ]

    monkeypatch.setattr(sync, "list_everything", fresh)
    assert await sync.sync_drive(db) == 2
    rows = dict((await db.execute(select(DriveItem.id, DriveItem.name))).all())
    assert rows == {"root": "Партнеры", "lenta": "Лента 2"}
    # Папка исчезла с Диска — привязка лида цела.
    await db.refresh(lead)
    assert lead.drive_folder_id == "lavka"


PDF = b"%PDF-1.7 test"


@pytest.fixture
def google(monkeypatch):
    """Поддельный Диск: запоминает, что и куда положили."""
    from app.drive import services

    calls: list[dict] = []

    async def create_file(**kw):
        calls.append(kw)
        return {
            "id": f"new-{len(calls)}", "name": kw["name"], "mimeType": kw["content_type"],
            "size": str(len(kw["content"])), "modifiedTime": datetime.now(timezone.utc).isoformat(),
            "lastModifyingUser": {"displayName": "crm-drive", "me": True},
        }

    monkeypatch.setattr(services, "create_file", create_file)
    return calls


def _file(name="Акт.pdf", content=PDF, folder=None):
    return {"files": {"file": (name, content)}, "data": {"folder": folder} if folder else {}}


async def test_upload_lands_in_the_open_folder_and_names_the_employee(
    db, workspace, user, mirror, google, monkeypatch
):
    from app.drive import sync

    lead = await _lead(db, workspace, user, drive_folder_id="lenta")
    path = f"/leads/{lead.id}/drive"
    r = await _call(db, user, "POST", f"{path}/files", **_file("Прие\u0308мка.pdf", folder="lenta-docs"))
    assert r.status_code == 201, r.text
    assert (r.json()["name"], r.json()["kind"], r.json()["modified_by"]) == ("Приёмка.pdf", "pdf", user.name)
    assert (google[0]["folder_id"], google[0]["content"]) == ("lenta-docs", PDF)
    assert (await _call(db, user, "POST", f"{path}/files", **_file())).status_code == 201
    assert google[1]["folder_id"] == "lenta"

    sub = (await _call(db, user, "GET", f"{path}/items?folder=lenta-docs")).json()
    assert [f["id"] for f in sub["files"]] == ["new-1", "f3"]
    latest = (await _call(db, user, "GET", path)).json()["latest"]
    assert (latest["id"], latest["modified_by"]) == ("new-2", user.name)

    # Обновление списка переписывает строку — имя сотрудника остаётся. Файл
    # потом поправил человек на Диске — показываем его.
    folder = "application/vnd.google-apps.folder"

    def listing(editor):
        async def fresh():
            return [
                {"id": "root", "name": "Партнеры", "mimeType": folder},
                {"id": "lenta", "name": "Лента", "mimeType": folder, "parents": ["root"]},
                {"id": "new-2", "name": "Акт.pdf", "parents": ["lenta"], "lastModifyingUser": editor},
            ]
        return fresh

    for editor, shown in [({"displayName": "crm-drive", "me": True}, user.name),
                          ({"displayName": "Кирилл"}, "Кирилл")]:
        monkeypatch.setattr(sync, "list_everything", listing(editor))
        await sync.sync_drive(db)
        files = (await _call(db, user, "GET", f"{path}/items")).json()["files"]
        assert [(f["id"], f["modified_by"]) for f in files] == [("new-2", shown)]


async def test_upload_refusals_do_not_reach_google(db, workspace, user, mirror, google):
    from app.leads.models import LeadParticipant

    lead = await _lead(db, workspace, user, drive_folder_id="lenta")
    path = f"/leads/{lead.id}/drive/files"
    for foreign in ("lavka", "root", "f1", "nope"):
        assert (await _call(db, user, "POST", path, **_file(folder=foreign))).status_code == 404, foreign
    assert (await _call(db, user, "POST", path, **_file("вирус.exe", b"MZ"))).status_code == 400
    assert (await _call(db, user, "POST", path, **_file(content=b""))).status_code == 400
    big = PDF + b"0" * (25 * 1024 * 1024)
    assert (await _call(db, user, "POST", path, **_file(content=big))).status_code == 413
    unlinked = await _lead(db, workspace, user)
    r = await _call(db, user, "POST", f"/leads/{unlinked.id}/drive/files", **_file())
    assert r.status_code == 404

    stranger = await _user(db, workspace, "Антон")
    assert (await _call(db, stranger, "POST", path, **_file())).status_code == 404
    assert google == []
    # Участник лида загружает файлы наравне с ответственным.
    db.add(LeadParticipant(lead_id=lead.id, user_id=stranger.id))
    await db.flush()
    assert (await _call(db, stranger, "POST", path, **_file())).json()["modified_by"] == "Антон"


async def test_upload_failure_leaves_no_trace(db, workspace, user, mirror, monkeypatch):
    from app.drive import services
    from app.drive.client import DriveError
    from app.drive.models import DriveItem, DriveUpload

    async def broken(**_kw):
        raise DriveError("upload: HTTP 500")

    monkeypatch.setattr(services, "create_file", broken)
    lead = await _lead(db, workspace, user, drive_folder_id="lenta")
    r = await _call(db, user, "POST", f"/leads/{lead.id}/drive/files", **_file())
    assert (r.status_code, r.json()["detail"]) == (502, "Google Диск не принял файл")
    assert len((await db.scalars(select(DriveItem.id))).all()) == len(TREE)
    assert (await db.scalars(select(DriveUpload.file_id))).all() == []
