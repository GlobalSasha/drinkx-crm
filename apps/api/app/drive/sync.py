"""Обновление копии сведений с Диска. Запускает Celery beat раз в 5 минут."""
from __future__ import annotations

import unicodedata
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.drive.client import DriveError, list_everything
from app.drive.kinds import FOLDER, kind_of
from app.drive.models import DriveItem

# Две синхронизации сразу могли бы записать старый список поверх нового.
_LOCK_KEY = 7_276_001
_CHUNK = 500


def build_rows(raw: list[dict], root_id: str, synced_at: datetime) -> list[dict]:
    """Строки для таблицы: корневая папка и всё, что лежит внутри неё."""
    children: dict[str, list[dict]] = {}
    root = None
    for item in raw:
        if item["id"] == root_id:
            root = item
        for parent in item.get("parents", []):
            children.setdefault(parent, []).append(item)
    if root is None:
        # Доступ отозван или папку удалили: старую копию не затираем.
        raise DriveError("root folder is not visible")

    rows = {root_id: item_row(root, None, synced_at)}
    queue = [root_id]
    while queue:
        parent = queue.pop()
        for item in children.get(parent, []):
            if item["id"] in rows:
                continue
            row = rows[item["id"]] = item_row(item, parent, synced_at)
            if row["kind"] == FOLDER:
                queue.append(item["id"])
    return list(rows.values())


def item_row(item: dict, parent_id: str | None, synced_at: datetime) -> dict:
    # macOS раскладывает «й» и «ё» на две буквы — такой файл не нашёлся бы поиском.
    name = unicodedata.normalize("NFC", item["name"])
    kind = kind_of(item.get("mimeType"), name)
    target = (item.get("shortcutDetails") or {}).get("targetMimeType")
    if target:
        # Ярлык: значок — от файла, на который он ведёт. Ярлык на папку
        # остаётся строкой-ссылкой: открыть её внутри CRM нельзя.
        kind = kind_of(target, name)
        if kind == FOLDER:
            kind = "other"
    modified = item.get("modifiedTime")
    editor = item.get("lastModifyingUser") or {}
    return {
        "id": item["id"],
        "parent_id": parent_id,
        "name": name,
        "kind": kind,
        "size": int(item["size"]) if item.get("size") and kind != FOLDER else None,
        "modified_at": datetime.fromisoformat(modified) if modified else None,
        # Свою служебную учётку не показываем: кто загрузил — в drive_uploads.
        "modified_by": None if editor.get("me") else editor.get("displayName") or None,
        "url": item.get("webViewLink") or f"https://drive.google.com/open?id={item['id']}",
        "synced_at": synced_at,
    }


async def sync_drive(db: AsyncSession) -> int:
    """Забрать список с Диска и заменить им копию. Возвращает число строк."""
    if not await db.scalar(select(func.pg_try_advisory_xact_lock(_LOCK_KEY))):
        return 0
    synced_at = datetime.now(timezone.utc)
    rows = build_rows(await list_everything(), get_settings().drive_root_folder_id, synced_at)
    for start in range(0, len(rows), _CHUNK):
        stmt = pg_insert(DriveItem).values(rows[start:start + _CHUNK])
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["id"],
                set_={c: stmt.excluded[c] for c in rows[0] if c != "id"},
            )
        )
    # Чего Диск в этот раз не назвал, того там больше нет. Удаляются строки
    # копии в CRM, а не файлы.
    await db.execute(delete(DriveItem).where(DriveItem.synced_at < synced_at))
    return len(rows)
