"""Копия сведений о файлах с Google Диска.

Главный экземпляр — на Диске. Здесь только названия, размеры, даты и ссылки,
чтобы карточка лида открывалась без ожидания Google. Содержимое файлов в CRM
не хранится. Таблицу целиком обновляет `app.drive.sync`, руками не правим.
"""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base


class DriveItem(Base):
    __tablename__ = "drive_items"

    # Идентификатор файла в Google. Папка лида (`leads.drive_folder_id`)
    # ссылается на него без внешнего ключа: если папка пропадёт с Диска,
    # строка здесь исчезнет, а привязка у лида должна остаться видимой.
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Тип для значка и фильтра — см. app/drive/kinds.py; у папок «folder».
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    modified_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    # Когда строку последний раз подтвердил Диск.
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (sa.Index("ix_drive_items_parent_id", "parent_id"),)


class DriveUpload(Base):
    """Кто загрузил файл из CRM. Для Google автор — служебная учётка, а
    `drive_items` переписывается при каждом обновлении, поэтому отдельно."""

    __tablename__ = "drive_uploads"

    file_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
