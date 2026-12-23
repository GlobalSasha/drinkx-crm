"""Папка клиента: дерево, список файлов, подсказки и привязка к лиду.

Всё читается из копии (`drive_items`); в Google ходит только загрузка файла.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.config import get_settings
from app.drive.client import create_file, drive_enabled
from app.drive.kinds import FOLDER, GROUPS
from app.drive.models import DriveItem, DriveUpload
from app.drive.schemas import (
    DriveCrumb,
    DriveFileOut,
    DriveFolderMatchOut,
    DriveFolderOut,
    DriveLeadBrief,
    DriveListingOut,
    DriveMatchesOut,
    DrivePickFolderOut,
    DrivePickOut,
    LeadDriveOut,
)
from app.drive.sync import item_row
from app.leads.duplicate_pairs import company_name_score
from app.leads.models import Lead

# Папки «Партнеров», которые сами не клиент: их не предлагаем и не даём
# привязать, но внутри них клиент может лежать («Дистрибьюторы / Проксима»).
SERVICE_FOLDERS = frozenset({"общие", "неактивные клиенты", "дистрибьюторы"})

STALE_AFTER = timedelta(minutes=30)
FILES_LIMIT = 500
SUGGESTIONS_LIMIT = 3
PICK_LIMIT = 100


class FolderNotFound(Exception):
    """Папки нет, или она лежит вне папки этого лида."""


class FolderNotLinkable(Exception):
    """Корневая или служебная папка."""


def _plain(value: str) -> str:
    return " ".join(value.lower().replace("ё", "е").split())


@dataclass(frozen=True)
class _Folder:
    id: str
    parent_id: str | None
    name: str
    url: str


class FolderTree:
    """Все папки «Партнеров» разом — их несколько сотен."""

    def __init__(self, root_id: str, folders: list[_Folder], files: dict[str, tuple[int, datetime | None]]):
        self.root_id = root_id
        self.by_id = {f.id: f for f in folders}
        self._files = files
        self.children: dict[str, list[_Folder]] = {}
        for folder in sorted(folders, key=lambda f: _plain(f.name)):
            if folder.parent_id:
                self.children.setdefault(folder.parent_id, []).append(folder)

    @classmethod
    async def load(cls, db: AsyncSession) -> FolderTree:
        rows = await db.execute(
            select(DriveItem.id, DriveItem.parent_id, DriveItem.name, DriveItem.url).where(
                DriveItem.kind == FOLDER
            )
        )
        files = await db.execute(
            select(DriveItem.parent_id, func.count(), func.max(DriveItem.modified_at))
            .where(DriveItem.kind != FOLDER)
            .group_by(DriveItem.parent_id)
        )
        return cls(
            get_settings().drive_root_folder_id,
            [_Folder(*row) for row in rows.all()],
            {parent: (count, latest) for parent, count, latest in files.all()},
        )

    def subtree(self, folder_id: str) -> list[str]:
        ids = [folder_id]
        for current in ids:
            ids.extend(child.id for child in self.children.get(current, []))
        return ids

    def chain(self, folder_id: str) -> list[_Folder]:
        """Папки от корня до этой включительно."""
        chain: list[_Folder] = []
        folder = self.by_id.get(folder_id)
        while folder is not None:
            chain.append(folder)
            folder = self.by_id.get(folder.parent_id) if folder.parent_id else None
        return chain[::-1]

    def out(self, folder_id: str, linked_leads: int = 0) -> DriveFolderOut:
        folder = self.by_id[folder_id]
        stats = [self._files[i] for i in self.subtree(folder_id) if i in self._files]
        return DriveFolderOut(
            id=folder.id,
            name=folder.name,
            path=[f.name for f in self.chain(folder_id)],
            url=folder.url,
            files_total=sum(count for count, _ in stats),
            modified_at=max((at for _, at in stats if at), default=None),
            linked_leads=linked_leads,
        )

    def is_service(self, folder: _Folder) -> bool:
        return folder.parent_id == self.root_id and _plain(folder.name) in SERVICE_FOLDERS

    def linkable(self, folder: _Folder) -> bool:
        return folder.id != self.root_id and not self.is_service(folder)

    def client_folders(self) -> list[_Folder]:
        """Папки, похожие на клиентов: верхний уровень, а у служебных — их
        содержимое."""
        found: list[_Folder] = []
        for folder in self.children.get(self.root_id, []):
            found.extend(self.children.get(folder.id, []) if self.is_service(folder) else [folder])
        return found


def _file_out(row: DriveItem, path: list[str] | None = None) -> DriveFileOut:
    return DriveFileOut(
        id=row.id,
        name=row.name,
        kind=row.kind,
        size=row.size,
        modified_at=row.modified_at,
        modified_by=row.modified_by,
        url=row.url,
        path=path or [],
    )


async def _files_out(
    db: AsyncSession, rows: list[DriveItem], paths: list[list[str]] | None = None
) -> list[DriveFileOut]:
    """Файлы для ответа. Где последней правила служебная учётка, автор —
    сотрудник, загрузивший файл из CRM."""
    ours = [row.id for row in rows if row.modified_by is None]
    names: dict[str, str] = {}
    if ours:
        found = await db.execute(
            select(DriveUpload.file_id, User.name)
            .join(User, User.id == DriveUpload.user_id)
            .where(DriveUpload.file_id.in_(ours))
        )
        names = dict(found.tuples().all())
    out = [_file_out(row, paths[i] if paths else None) for i, row in enumerate(rows)]
    for file in out:
        file.modified_by = file.modified_by or names.get(file.id)
    return out


def _newest_first():
    return DriveItem.modified_at.desc().nulls_last(), DriveItem.name, DriveItem.id


async def _synced_at(db: AsyncSession) -> datetime | None:
    return await db.scalar(
        select(DriveItem.synced_at).where(DriveItem.id == get_settings().drive_root_folder_id)
    )


async def _linked_leads(db: AsyncSession, lead: Lead) -> dict[str, int]:
    """Папка → сколько живых лидов, кроме этого, с ней связано."""
    rows = await db.execute(
        select(Lead.drive_folder_id, func.count())
        .where(
            Lead.workspace_id == lead.workspace_id,
            Lead.drive_folder_id.is_not(None),
            Lead.id != lead.id,
            Lead.archived_at.is_(None),
            Lead.deleted_at.is_(None),
        )
        .group_by(Lead.drive_folder_id)
    )
    return dict(rows.tuples().all())


async def lead_drive(db: AsyncSession, lead: Lead, *, can_link: bool) -> LeadDriveOut:
    if not drive_enabled():
        return LeadDriveOut()
    synced_at = await _synced_at(db)
    out = LeadDriveOut(enabled=True, ready=synced_at is not None, synced_at=synced_at)
    if synced_at is None:
        return out
    out.stale = datetime.now(timezone.utc) - synced_at > STALE_AFTER
    tree = await FolderTree.load(db)

    if lead.drive_folder_id is None:
        # Участник папку не привязывает — чужие названия ему не показываем.
        if can_link:
            scored = [
                (company_name_score(lead.company_name, f.name), f) for f in tree.client_folders()
            ]
            best = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1].name))
            linked = await _linked_leads(db, lead)
            out.suggestions = [
                tree.out(f.id, linked.get(f.id, 0)) for _, f in best[:SUGGESTIONS_LIMIT]
            ]
        return out

    if lead.drive_folder_id not in tree.by_id:
        out.missing = True
        return out

    out.folder = tree.out(lead.drive_folder_id)
    out.shared_leads = (await _linked_leads(db, lead)).get(lead.drive_folder_id, 0)
    inside = (
        DriveItem.parent_id.in_(tree.subtree(lead.drive_folder_id)),
        DriveItem.kind != FOLDER,
    )
    latest = await db.scalar(select(DriveItem).where(*inside).order_by(*_newest_first()).limit(1))
    out.latest = (await _files_out(db, [latest]))[0] if latest else None
    kinds = set((await db.scalars(select(DriveItem.kind).where(*inside).distinct())).all())
    out.groups = [g for g, members in GROUPS.items() if kinds.intersection(members)]
    return out


async def _open_folder(
    db: AsyncSession, lead: Lead, folder_id: str | None
) -> tuple[FolderTree, list[str], str]:
    """Дерево, все папки клиента и открытая из них (по умолчанию — верхняя)."""
    if not drive_enabled() or lead.drive_folder_id is None:
        raise FolderNotFound
    tree = await FolderTree.load(db)
    if lead.drive_folder_id not in tree.by_id:
        raise FolderNotFound
    inside = tree.subtree(lead.drive_folder_id)
    current = folder_id or lead.drive_folder_id
    # Идентификатор подпапки приходит от клиента: без этой проверки по нему
    # открылась бы папка любого другого клиента.
    if current not in inside:
        raise FolderNotFound
    return tree, inside, current


async def upload_file(
    db: AsyncSession,
    lead: Lead,
    *,
    actor: User,
    folder_id: str | None,
    name: str,
    content: bytes,
    content_type: str,
) -> DriveFileOut:
    """Положить новый файл в папку клиента и сразу показать его в списке."""
    _, _, current = await _open_folder(db, lead, folder_id)
    # Пока Google принимает файл, соединение с базой не держим.
    await db.commit()
    created = await create_file(
        folder_id=current,
        name=unicodedata.normalize("NFC", name),
        content=content,
        content_type=content_type,
    )
    now = datetime.now(timezone.utc)
    # Обновление списка могло успеть раньше нас и уже записать этот файл.
    row = await db.merge(DriveItem(**item_row(created, current, now)))
    db.add(DriveUpload(file_id=row.id, user_id=actor.id, uploaded_at=now))
    await db.commit()
    return (await _files_out(db, [row]))[0]


async def list_files(
    db: AsyncSession,
    lead: Lead,
    *,
    folder_id: str | None = None,
    q: str = "",
    group: str | None = None,
) -> DriveListingOut:
    """Содержимое папки лида или её подпапки. С поиском или фильтром —
    файлы из всей папки клиента, на любой глубине."""
    tree, inside, current = await _open_folder(db, lead, folder_id)
    depth = len(tree.chain(lead.drive_folder_id))
    needle = _plain(q)
    searching = bool(needle or group)
    where = [
        DriveItem.kind != FOLDER,
        DriveItem.parent_id.in_(inside) if searching else DriveItem.parent_id == current,
    ]
    if needle:
        name = func.replace(func.lower(DriveItem.name), "ё", "е")
        where.append(name.contains(needle, autoescape=True))
    if group:
        where.append(DriveItem.kind.in_(GROUPS[group]))

    total = await db.scalar(select(func.count()).select_from(DriveItem).where(*where)) or 0
    rows = (
        await db.scalars(
            select(DriveItem).where(*where).order_by(*_newest_first()).limit(FILES_LIMIT)
        )
    ).all()

    if searching:
        # Фильтр по типу относится к файлам; папки ищем только по названию.
        folders = [
            i for i in inside[1:] if not group and needle in _plain(tree.by_id[i].name)
        ]
        paths = [[f.name for f in tree.chain(r.parent_id)[depth - 1:]] for r in rows]
        files = await _files_out(db, rows, paths)
        current = lead.drive_folder_id
    else:
        folders = [f.id for f in tree.children.get(current, [])]
        files = await _files_out(db, rows)

    return DriveListingOut(
        breadcrumbs=[DriveCrumb(id=f.id, name=f.name) for f in tree.chain(current)[depth - 1:]],
        url=tree.by_id[current].url,
        folders=[tree.out(i) for i in folders],
        files=files,
        total=total,
    )


async def pick_folder(
    db: AsyncSession, lead: Lead, *, parent_id: str | None = None, q: str = ""
) -> DrivePickOut:
    """Выбор папки вручную: содержимое папки или поиск по всем названиям."""
    if not drive_enabled():
        raise FolderNotFound
    tree = await FolderTree.load(db)
    current = parent_id or tree.root_id
    if current not in tree.by_id:
        raise FolderNotFound
    needle = _plain(q)
    if needle:
        current = tree.root_id
        found = [
            f for f in tree.by_id.values() if f.id != tree.root_id and needle in _plain(f.name)
        ]
        # Папки клиентов лежат выше своих подпапок — их и показываем первыми.
        found.sort(key=lambda f: (len(tree.chain(f.id)), _plain(f.name)))
    else:
        found = tree.children.get(current, [])
    linked = await _linked_leads(db, lead)
    return DrivePickOut(
        breadcrumbs=[DriveCrumb(id=f.id, name=f.name) for f in tree.chain(current)],
        folders=[
            DrivePickFolderOut(
                **tree.out(f.id, linked.get(f.id, 0)).model_dump(),
                linkable=tree.linkable(f),
                has_folders=f.id in tree.children,
            )
            for f in found[:PICK_LIMIT]
        ],
    )


def _log(db: AsyncSession, *, lead: Lead, actor: User, text: str) -> None:
    from app.activity.models import Activity, ActivityType

    db.add(
        Activity(
            lead_id=lead.id,
            user_id=actor.id,
            type=ActivityType.system.value,
            body=text,
            payload_json={"source": "drive", "folder_id": lead.drive_folder_id},
        )
    )


async def link_folder(db: AsyncSession, lead: Lead, *, actor: User, folder_id: str) -> None:
    if not drive_enabled():
        raise FolderNotFound
    tree = await FolderTree.load(db)
    folder = tree.by_id.get(folder_id)
    if folder is None:
        raise FolderNotFound
    if not tree.linkable(folder):
        raise FolderNotLinkable
    if lead.drive_folder_id == folder_id:
        return
    lead.drive_folder_id = folder_id
    lead.drive_linked_at = datetime.now(timezone.utc)
    lead.drive_linked_by = actor.id
    _log(db, lead=lead, actor=actor, text=f"Привязана папка на Google Диске: «{folder.name}»")


async def unlink_folder(db: AsyncSession, lead: Lead, *, actor: User) -> None:
    """Снять связь. Папка и файлы на Диске остаются как были."""
    if lead.drive_folder_id is None:
        return
    name = await folder_name(db, lead.drive_folder_id)
    _log(db, lead=lead, actor=actor, text=f"Отвязана папка на Google Диске{name}")
    lead.drive_folder_id = None
    lead.drive_linked_at = None
    lead.drive_linked_by = None


async def folder_name(db: AsyncSession, folder_id: str) -> str:
    """Хвост строки для ленты — двоеточие и название в кавычках. Пусто, если
    папки на Диске уже нет."""
    name = await db.scalar(select(DriveItem.name).where(DriveItem.id == folder_id))
    return f": «{name}»" if name else ""


async def folder_matches(db: AsyncSession, workspace_id: UUID) -> DriveMatchesOut:
    """Папки клиентов и похожие на них лиды — для привязки за один заход."""
    from app.pipelines.models import Stage

    if not drive_enabled():
        return DriveMatchesOut()
    tree = await FolderTree.load(db)
    if tree.root_id not in tree.by_id:
        return DriveMatchesOut(enabled=True)

    rows = (
        await db.execute(
            select(
                Lead.id, Lead.company_name, Lead.city, Lead.drive_folder_id,
                User.name.label("owner_name"), Stage.name.label("stage_name"),
            )
            .outerjoin(User, User.id == Lead.assigned_to)
            .outerjoin(Stage, Stage.id == Lead.stage_id)
            .where(
                Lead.workspace_id == workspace_id,
                Lead.archived_at.is_(None),
                Lead.deleted_at.is_(None),
            )
            .order_by(Lead.company_name, Lead.created_at)
        )
    ).all()

    def brief(row) -> DriveLeadBrief:
        return DriveLeadBrief(
            id=row.id, company_name=row.company_name, city=row.city,
            owner_name=row.owner_name, stage_name=row.stage_name,
        )

    linked: dict[str, list[DriveLeadBrief]] = {}
    for row in rows:
        if row.drive_folder_id:
            linked.setdefault(row.drive_folder_id, []).append(brief(row))
    free = [row for row in rows if not row.drive_folder_id]

    folders = tree.client_folders()
    known = {f.id for f in folders}
    # Привязанные вложенные папки («Вектор / Проект») тоже должны быть видны.
    folders += [tree.by_id[i] for i in linked if i in tree.by_id and i not in known]

    items = []
    for folder in folders:
        scored = [(company_name_score(folder.name, row.company_name), row) for row in free]
        scored = sorted((s for s in scored if s[0] > 0), key=lambda s: -s[0])
        items.append(
            DriveFolderMatchOut(
                folder=tree.out(folder.id),
                linked=linked.get(folder.id, []),
                candidates=[brief(row) for _, row in scored],
            )
        )
    items.sort(key=lambda i: (i.folder.path[1:-1] != [], [_plain(p) for p in i.folder.path]))
    return DriveMatchesOut(enabled=True, ready=True, items=items)
