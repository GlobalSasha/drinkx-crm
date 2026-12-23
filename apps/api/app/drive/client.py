"""Чтение Google Диска от имени служебной учётки.

ТОЛЬКО ЧТЕНИЕ. На Диске лежит единственный экземпляр документов клиентов,
поэтому CRM ничего там не удаляет, не переименовывает и не перемещает. Здесь
нет и не должно быть таких вызовов, а токен берётся с правом readonly. Это
закрепляет tests/test_drive_client.py.

Скачанного ключа у нас нет: организация запрещает их создавать. Сервер
подписывает короткий JWT своим ключом, Google меняет его на токен
(Workload Identity Federation), а тот — на токен служебной учётки на час.
"""
from __future__ import annotations

import time
from pathlib import Path

import httpx
from jose import jwt

from app.config import Settings, get_settings

DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
STS_URL = "https://sts.googleapis.com/v1/token"
IMPERSONATE_URL = (
    "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{account}"
    ":generateAccessToken"
)
CLOUD_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"

# Совпадают с настройкой провайдера в Google Cloud.
JWT_ISSUER = "https://crm.drinkx.tech"
JWT_SUBJECT = "crm-server"

_FIELDS = (
    "nextPageToken,incompleteSearch,files(id,name,mimeType,parents,size,modifiedTime,"
    "lastModifyingUser(displayName),webViewLink,shortcutDetails(targetMimeType))"
)
# Предохранитель от бесконечной выдачи; сейчас страниц шесть.
_MAX_PAGES = 200


class DriveError(Exception):
    """Диск не ответил или ответил не полностью."""


def drive_enabled(settings: Settings | None = None) -> bool:
    """Настроен ли доступ. Нет настройки — раздел скрыт, CRM работает как раньше."""
    s = settings or get_settings()
    return all((
        s.drive_root_folder_id,
        s.drive_service_account,
        s.drive_wif_provider,
        s.drive_signing_key_id,
        s.drive_signing_key_file,
    ))


def _signed_jwt(s: Settings) -> str:
    try:
        key = Path(s.drive_signing_key_file).read_text()
    except OSError as exc:
        raise DriveError(f"signing key is not readable: {type(exc).__name__}") from exc
    now = int(time.time())
    return jwt.encode(
        {
            "iss": JWT_ISSUER,
            "sub": JWT_SUBJECT,
            "aud": f"https://iam.googleapis.com/{s.drive_wif_provider}",
            "iat": now,
            "exp": now + 600,
        },
        key,
        algorithm="RS256",
        headers={"kid": s.drive_signing_key_id},
    )


async def _json(response: httpx.Response, step: str) -> dict:
    # Тело ответа в ошибку не кладём: рядом с ним ходят токены.
    if response.status_code != 200:
        raise DriveError(f"{step}: HTTP {response.status_code}")
    return response.json()


async def _access_token(http: httpx.AsyncClient, s: Settings) -> str:
    exchanged = await _json(
        await http.post(
            STS_URL,
            json={
                "grantType": "urn:ietf:params:oauth:grant-type:token-exchange",
                "audience": f"//iam.googleapis.com/{s.drive_wif_provider}",
                "scope": CLOUD_SCOPE,
                "requestedTokenType": "urn:ietf:params:oauth:token-type:access_token",
                "subjectTokenType": "urn:ietf:params:oauth:token-type:jwt",
                "subjectToken": _signed_jwt(s),
            },
        ),
        "token exchange",
    )
    robot = await _json(
        await http.post(
            IMPERSONATE_URL.format(account=s.drive_service_account),
            headers={"Authorization": f"Bearer {exchanged['access_token']}"},
            json={"scope": [READONLY_SCOPE]},
        ),
        "service account token",
    )
    return robot["accessToken"]


async def list_everything(transport: httpx.AsyncBaseTransport | None = None) -> list[dict]:
    """Все файлы и папки, которые видит служебная учётка, одним списком.

    Учётке открыта только папка «Партнеры», поэтому выдача и есть всё её
    дерево: один постраничный запрос вместо обхода сотен папок."""
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=60, transport=transport) as http:
            headers = {"Authorization": f"Bearer {await _access_token(http, s)}"}
            params = {
                "q": "trashed=false",
                "corpora": "allDrives",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
                "pageSize": "1000",
                "fields": _FIELDS,
            }
            items: list[dict] = []
            for _ in range(_MAX_PAGES):
                page = await _json(
                    await http.get(DRIVE_FILES_URL, headers=headers, params=params), "file list"
                )
                # Неполный список нельзя отличить от удалённых файлов.
                if page.get("incompleteSearch"):
                    raise DriveError("file list is incomplete")
                items.extend(page.get("files", []))
                token = page.get("nextPageToken")
                if not token:
                    return items
                params = {**params, "pageToken": token}
    except httpx.HTTPError as exc:
        raise DriveError(f"network: {type(exc).__name__}") from exc
    raise DriveError("file list is too long")
