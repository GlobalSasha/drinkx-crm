from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

FileGroup = Literal["documents", "tables", "presentations", "pdf", "images", "other"]


class DriveCrumb(BaseModel):
    id: str
    name: str


class DriveFolderOut(BaseModel):
    id: str
    name: str
    # Путь от «Партнеры» до самой папки включительно.
    path: list[str]
    url: str
    files_total: int = 0
    # Самое свежее изменение среди файлов внутри.
    modified_at: datetime | None = None
    # У скольких других лидов уже стоит эта папка. Считаем там, где папку
    # выбирают: предупредить надо до привязки.
    linked_leads: int = 0


class DriveFileOut(BaseModel):
    id: str
    name: str
    kind: str
    size: int | None = None
    modified_at: datetime | None = None
    modified_by: str | None = None
    url: str
    # Только в результатах поиска: где файл лежит внутри папки клиента.
    path: list[str] = Field(default_factory=list)


class LeadDriveOut(BaseModel):
    """Состояние папки лида. `enabled=False` — раздел в карточке скрыт."""

    enabled: bool = False
    # Копия ещё ни разу не загрузилась.
    ready: bool = False
    # Копия давно не обновлялась: Диск не отвечает.
    stale: bool = False
    synced_at: datetime | None = None
    folder: DriveFolderOut | None = None
    # Папка была привязана, но на Диске её больше не видно.
    missing: bool = False
    # Сколько ещё лидов с этой же папкой.
    shared_leads: int = 0
    latest: DriveFileOut | None = None
    groups: list[FileGroup] = Field(default_factory=list)
    suggestions: list[DriveFolderOut] = Field(default_factory=list)


class DriveListingOut(BaseModel):
    breadcrumbs: list[DriveCrumb]
    url: str
    folders: list[DriveFolderOut]
    files: list[DriveFileOut]
    # Подходящих файлов всего; `files` — не больше первых 500.
    total: int


class DrivePickFolderOut(DriveFolderOut):
    # Служебную папку можно открыть, но не привязать.
    linkable: bool
    has_folders: bool


class DrivePickOut(BaseModel):
    breadcrumbs: list[DriveCrumb]
    folders: list[DrivePickFolderOut]


class DriveLinkIn(BaseModel):
    folder_id: str = Field(min_length=1, max_length=128)


class DriveLeadBrief(BaseModel):
    id: UUID
    company_name: str
    city: str | None = None
    owner_name: str | None = None
    stage_name: str | None = None


class DriveFolderMatchOut(BaseModel):
    folder: DriveFolderOut
    linked: list[DriveLeadBrief]
    candidates: list[DriveLeadBrief]


class DriveMatchesOut(BaseModel):
    enabled: bool = False
    ready: bool = False
    items: list[DriveFolderMatchOut] = Field(default_factory=list)
