"""Доступ к Google Диску: только чтение, полный список, понятные отказы."""
from __future__ import annotations

import inspect
import json
from datetime import datetime, timezone

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt

from app.config import Settings
from app.drive import client, sync
from app.drive.kinds import kind_of

FOLDER = "application/vnd.google-apps.folder"
PROVIDER = "projects/1/locations/global/workloadIdentityPools/p/providers/x"


@pytest.fixture
def settings(tmp_path, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = tmp_path / "key.pem"
    pem.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    s = Settings(
        _env_file=None,
        drive_root_folder_id="root",
        drive_service_account="robot@example.com",
        drive_wif_provider=PROVIDER,
        drive_signing_key_id="kid-1",
        drive_signing_key_file=str(pem),
    )
    monkeypatch.setattr(client, "get_settings", lambda: s)
    s.__dict__["public_pem"] = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    return s


def _google(pages, seen):
    """Поддельный Google: запоминает запросы, отдаёт страницы по порядку."""
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "sts.googleapis.com":
            return httpx.Response(200, json={"access_token": "federated"})
        if request.url.host == "iamcredentials.googleapis.com":
            return httpx.Response(200, json={"accessToken": "robot"})
        index = int(request.url.params.get("pageToken", "0"))
        page = pages[index]
        if isinstance(page, httpx.Response):
            return page
        return httpx.Response(200, json=page)

    return httpx.MockTransport(handler)


async def test_reads_every_page_with_a_readonly_token(settings):
    seen: list[httpx.Request] = []
    pages = [{"files": [{"id": "a"}], "nextPageToken": "1"}, {"files": [{"id": "b"}]}]
    items = await client.list_everything(_google(pages, seen))
    assert [i["id"] for i in items] == ["a", "b"]

    sts, impersonate, *drive = seen
    claims = jwt.decode(
        json.loads(sts.content)["subjectToken"],
        settings.__dict__["public_pem"],
        algorithms=["RS256"],
        audience=f"https://iam.googleapis.com/{PROVIDER}",
    )
    assert (claims["iss"], claims["sub"]) == ("https://crm.drinkx.tech", "crm-server")
    assert json.loads(impersonate.content)["scope"] == [
        "https://www.googleapis.com/auth/drive.readonly"
    ]
    # Главное правило: на Диск уходят только запросы на чтение.
    assert len(drive) == 2 and {r.method for r in drive} == {"GET"}
    assert drive[0].url.params["supportsAllDrives"] == "true"
    assert drive[0].headers["Authorization"] == "Bearer robot"


def test_client_cannot_change_the_drive():
    """CRM ничего не удаляет и не меняет на Диске. Понадобилась загрузка —
    добавьте только создание файла и поправьте этот тест осознанно."""
    source = inspect.getsource(client)
    for call in (".delete(", ".patch(", ".put(", ".request("):
        assert call not in source
    # Единственные POST — два запроса за токеном.
    assert source.count("http.post(") == 2
    assert "STS_URL,\n" in source and "IMPERSONATE_URL.format" in source


@pytest.mark.parametrize("page", [
    {"files": [], "incompleteSearch": True},
    httpx.Response(503, text="secret-token-body"),
])
async def test_partial_or_failed_answer_is_an_error(settings, page):
    with pytest.raises(client.DriveError) as err:
        await client.list_everything(_google([page], []))
    assert "secret" not in str(err.value)


async def test_network_failure_and_missing_key(settings):
    def broken(_request):
        raise httpx.ConnectError("no route")

    with pytest.raises(client.DriveError):
        await client.list_everything(httpx.MockTransport(broken))
    settings.drive_signing_key_file = "/nope.pem"
    with pytest.raises(client.DriveError):
        await client.list_everything(_google([{"files": []}], []))


def test_disabled_until_everything_is_set(settings):
    assert client.drive_enabled(settings)
    settings.drive_signing_key_id = ""
    assert not client.drive_enabled(settings)


@pytest.mark.parametrize(("mime", "name", "kind"), [
    (None, "Договор.DOCX", "word"),
    ("application/octet-stream", "Расчёт.xlsm", "excel_macro"),
    ("application/vnd.ms-excel.sheet.macroEnabled.12", "Расчёт", "excel_macro"),
    ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "ТТК.xlsx", "excel"),
    ("application/vnd.google-apps.spreadsheet", "Таблица", "gsheet"),
    ("application/vnd.google-apps.document", "Приёмка 4.32", "gdoc"),
    ("image/heif", "IMG_1.HEIC", "image"),
    ("video/mp4", "ролик.mp4", "other"),
    (FOLDER, "Договоры.pdf", "folder"),
])
def test_kind_of(mime, name, kind):
    assert kind_of(mime, name) == kind


NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def test_build_rows_keeps_only_the_root_tree():
    raw = [
        {"id": "root", "name": "Партнеры", "mimeType": FOLDER},
        {"id": "f", "name": "Лента", "mimeType": FOLDER, "parents": ["root"]},
        {"id": "doc", "name": "Прие\u0308мка.pdf", "parents": ["f"], "size": "12",
         "mimeType": "application/pdf", "modifiedTime": "2026-12-01T10:00:00.000Z",
         "lastModifyingUser": {"displayName": "Кирилл"}, "webViewLink": "https://d/doc"},
        {"id": "link", "name": "Ярлык", "parents": ["f"],
         "mimeType": "application/vnd.google-apps.shortcut",
         "shortcutDetails": {"targetMimeType": FOLDER}},
        {"id": "alien", "name": "Чужое", "parents": ["elsewhere"], "mimeType": "text/plain"},
    ]
    rows = {r["id"]: r for r in sync.build_rows(raw, "root", NOW)}
    assert set(rows) == {"root", "f", "doc", "link"}
    # Буква «ё», разложенная macOS на две, собрана обратно — иначе не найти.
    assert rows["doc"]["name"] == "Приёмка.pdf"
    assert (rows["doc"]["size"], rows["doc"]["modified_by"]) == (12, "Кирилл")
    assert rows["doc"]["modified_at"] == datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    assert rows["link"]["kind"] == "other"


def test_build_rows_refuses_when_root_is_gone():
    with pytest.raises(client.DriveError):
        sync.build_rows([], "root", NOW)
