"""Схемы проектов.

Пределы и обязательность проверяет `services`: интерфейс показывает
пользователю только строковый `detail`, а отказ pydantic — это список.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.leads.models import CommercialModel
from app.leads.schemas import DealItem

ProjectStatus = Literal["preparation", "running", "won", "lost"]
PointStatus = Literal["preparing", "problem", "ready", "working", "stopped"]


class EquipmentItem(BaseModel):
    equipment: str | None = None
    quantity: int | None = None


class Criterion(BaseModel):
    name: str | None = None
    target: str | None = None
    fact: str | None = None
    source: str | None = None


class Person(BaseModel):
    name: str | None = None
    role: str | None = None
    phone: str | None = None


class DocumentLink(BaseModel):
    title: str | None = None
    url: str | None = None


# --- запросы ----------------------------------------------------------------


class ProjectCreateIn(BaseModel):
    name: str
    planned_start: date | None = None
    move_to_pilot: bool


class ProjectPatchIn(BaseModel):
    """Меняются только присланные поля; значения по умолчанию не читаются.
    То же у `StepPatchIn` и `PointPatchIn`."""

    name: str = ""
    planned_start: date | None = None
    started_on: date | None = None
    equipment: list[EquipmentItem] = Field(default_factory=list)
    criteria: list[Criterion] = Field(default_factory=list)
    people: list[Person] = Field(default_factory=list)
    documents: list[DocumentLink] = Field(default_factory=list)


class StepPatchIn(BaseModel):
    name: str = ""
    starts_on: date | None = None
    ends_on: date | None = None
    responsible: str | None = None
    done: bool = False


class StepCreateIn(StepPatchIn):
    name: str


class PointPatchIn(BaseModel):
    name: str = ""
    status: PointStatus = "preparing"
    problem: str | None = None
    started_on: date | None = None
    note: str | None = None


class PointCreateIn(PointPatchIn):
    name: str


class LaunchIn(BaseModel):
    started_on: date
    # Какие точки заработали: получат статус «Работает» и дату запуска.
    working_point_ids: list[UUID] = Field(default_factory=list)


class ConvertIn(BaseModel):
    # Пусто — у лида остаются его прежние позиции и сумма.
    deal_items: list[DealItem] = Field(default_factory=list, max_length=20)
    commercial_model: CommercialModel
    # Без него — этап договора.
    stage_id: UUID | None = None
    gate_skipped: bool = False
    skip_reason: str | None = None


class DeclineIn(BaseModel):
    reason: str
    close_lead: bool


# --- ответы -----------------------------------------------------------------


class StepOut(BaseModel):
    id: UUID
    name: str
    starts_on: date | None
    ends_on: date | None
    responsible: str | None
    done: bool
    overdue: bool


class PointOut(BaseModel):
    id: UUID
    name: str
    status: PointStatus
    problem: str | None
    started_on: date | None
    note: str | None


class NextStepOut(BaseModel):
    name: str
    ends_on: date


class ProblemOut(BaseModel):
    point: str
    problem: str


class ProjectBrief(BaseModel):
    id: UUID
    lead_id: UUID
    company_name: str
    manager_id: UUID | None
    manager_name: str | None
    name: str
    status: ProjectStatus
    # Какой идёт день пилота; до запуска — None.
    day: int | None
    planned_start: date | None
    started_on: date | None
    finished_at: datetime | None
    created_at: datetime
    # Просрочки, ближайший срок, проблемы на точках и «Нет сроков» — только
    # у незавершённого проекта.
    overdue_steps: int
    next_step: NextStepOut | None
    problems: list[ProblemOut]
    no_dates: bool
    steps: list[StepOut]


class ProjectOut(ProjectBrief):
    equipment: list[EquipmentItem]
    criteria: list[Criterion]
    people: list[Person]
    documents: list[DocumentLink]
    points: list[PointOut]
    # documents | locations | equipment | start
    missing: list[str]
    lost_reason: str | None
    # Можно менять проект: есть право на лид и проект не завершён.
    can_edit: bool
    # Есть право менять лид, каким бы ни был статус проекта.
    can_manage: bool
    lead_closed: bool


class ProjectListOut(BaseModel):
    items: list[ProjectBrief]


class ProjectMarkOut(BaseModel):
    project_id: UUID
    status: ProjectStatus
    day: int | None
