"""Lead ORM model — B2B enterprise model (ADR-016)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import Enum

import sqlalchemy as sa
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.common.email import email_domain_criterion as domain_criterion
from app.common.email import normalize_email
from app.common.models import Base, TimestampedMixin, UUIDPrimaryKeyMixin
from app.common.phone import to_e164


class DealType(str, Enum):
    enterprise_direct = "enterprise_direct"
    qsr = "qsr"
    distributor_partner = "distributor_partner"
    raw_materials = "raw_materials"
    private_small = "private_small"
    service_repeat = "service_repeat"


class CommercialModel(str, Enum):
    sale = "sale"
    rental = "rental"


class DealBrand(str, Enum):
    aeromilk = "AeroMilk"
    drinkx = "DrinkX"


class Priority(str, Enum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"


class AssignmentStatus(str, Enum):
    pool = "pool"
    assigned = "assigned"
    transferred = "transferred"


# Что на самом деле может стоять в колонке `leads.assignment_status`.
# Enum выше — историческое объявление «для ясности OpenAPI»: `transferred`
# в него записан, но никогда никем не пишется (перевод карточки между
# менеджерами оставляет статус `assigned`), а `deleted`, которым интерфейс
# отклоняет авто-созданную карточку, в нём отсутствует. Валидатором служит
# этот кортеж: он один и тот же для выборки (`app/leads/selection.py`) и для
# записи (`LeadUpdate` в `app/leads/schemas.py`), чтобы значения не
# расходились.
ASSIGNMENT_STATUSES: tuple[str, ...] = ("pool", "assigned", "deleted")


class Lead(Base, UUIDPrimaryKeyMixin, TimestampedMixin):
    __tablename__ = "leads"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True
    )
    pipeline_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="SET NULL"), nullable=True
    )
    stage_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stages.id", ondelete="SET NULL"), nullable=True
    )
    # Singled-out «основной ЛПР» — UI badges this contact on the pipeline
    # card so the manager sees the decision-maker without opening the
    # lead. Migration 0029 adds the column (FK SET NULL on contact
    # delete). No ORM relationship — the resolver in the list-query
    # repository does a LEFT JOIN to fetch just the contact name.
    primary_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("contacts.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Basic
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    segment: Mapped[str | None] = mapped_column(String(60), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Страна и полный адрес — отдельно от города, чтобы в «Город» не писали
    # адрес целиком (в фильтрах каждый адрес становился «городом»).
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    # Normalized email + corporate-domain key (Odoo dedup pattern). Auto-filled
    # from `email` via the validator below; used to detect duplicate leads.
    email_normalized: Mapped[str | None] = mapped_column(String(254), nullable=True, index=True)
    email_domain_criterion: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)

    @validates("email")
    def _sync_email_keys(self, _key: str, value: str | None) -> str | None:
        """Keep email_normalized + email_domain_criterion in sync with `email`."""
        norm = normalize_email(value)
        self.email_normalized = norm
        self.email_domain_criterion = domain_criterion(norm)
        return value

    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # E.164-normalized phone (Odoo phone_validation pattern). Auto-filled from
    # `phone` on every write via the validator below; used as a dedup /
    # cross-channel match key. `phone` keeps the original user formatting.
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    website: Mapped[str | None] = mapped_column(String(512), nullable=True)

    @validates("phone")
    def _sync_phone_e164(self, _key: str, value: str | None) -> str | None:
        """Keep `phone_e164` in lock-step with every write to `phone`."""
        self.phone_e164 = to_e164(value)
        return value
    inn: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # UTM attribution dimensions (Odoo utm pattern) — resolved from form params
    # via app.utm.services.resolve_utm. Migration 0044 owns the physical FKs.
    # String ForeignKey targets keep the domain modules decoupled while making
    # Base.metadata accurately describe the schema for Alembic comparison.
    utm_source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utm_sources.id", ondelete="SET NULL"), nullable=True
    )
    utm_medium_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utm_mediums.id", ondelete="SET NULL"), nullable=True
    )
    utm_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utm_campaigns.id", ondelete="SET NULL"), nullable=True
    )
    # «Откуда появился лид» — FK into the admin-curated lead_sources dictionary
    # (Sprint CEO G1). The legacy free-text `source` above stays for form-slug
    # parsing + backfill. Migration 0051 owns the physical FK + index.
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("lead_sources.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    # B2B (ADR-004, ADR-016)
    deal_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    priority: Mapped[str | None] = mapped_column(String(2), nullable=True)
    score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fit_score: Mapped[float | None] = mapped_column(Numeric(4, 2), nullable=True)

    # Lead Card v2 sprint — deal-value strip (migration 0030).
    # Manager fills these manually; no AI write path.
    # `commercial_model` defines how to interpret deal_amount:
    # sale = one-off sale total, rental = monthly rental fee.
    commercial_model: Mapped[str | None] = mapped_column(String(20), nullable=True)
    deal_amount: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    # В каком месяце клиент может подписать/купить; всегда 1-е число месяца.
    expected_close_month: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Позиции поставки: [{"equipment": "S400", "quantity": 2}, ...] —
    # источник правды. deal_quantity / deal_equipment ниже — сводка
    # (сумма штук и оборудование через запятую), её пишет только
    # app.leads.deal_items.set_deal_items (migration 0070).
    deal_items: Mapped[list] = mapped_column(
        JSON,
        default=list,
        nullable=False,
        server_default=sa.text("'[]'::jsonb"),
    )
    deal_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deal_equipment: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Бренд (AeroMilk / DrinkX) отдельно от модели аппарата в deal_equipment:
    # по нему руководство считает, сколько лидов на каком направлении.
    deal_brand: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Per-criterion score breakdown (migration 0030). Keys match
    # `scoring_criteria.criterion_key` for the workspace; values are
    # ints 0..max_value (max_value=5 by seed). `leads.score` integer
    # is recomputed from this dict whenever the manager edits via
    # PATCH /leads/{id}/score-details.
    score_details_json: Mapped[dict] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
        server_default=sa.text("'{}'::jsonb"),
    )

    # Lead Pool (ADR-015)
    # assigned_to / transferred_from are FKs to users but have no ORM relationship —
    # loading the user is done in the service layer via a JOIN to avoid coupling the
    # leads domain to the auth domain (package-per-domain, ADR-009).
    assignment_status: Mapped[str] = mapped_column(String(20), default="pool", nullable=False)
    # Sprint 3.7 G1 — AI auto-create safety net. TRUE on leads created
    # by the auto_create_lead_from_email Celery task. Manager confirms
    # (sets FALSE) or soft-deletes the lead from /leads-pool.
    needs_review: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=sa.false(),
        default=False,
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transferred_from: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    transferred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Rotting (ADR-010)
    next_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_rotting_stage: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_rotting_next_step: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Pilot (ADR-011)
    pilot_contract_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Lifecycle
    blocker: Mapped[str | None] = mapped_column(String(500), nullable=True)
    next_step: Mapped[str | None] = mapped_column(String(500), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Soft-delete (Trash / restore, plan 009). Distinct from `archived_at`
    # above, which is the enrichment-pool filter / merge-dedup concept.
    # A lead with deleted_at set is in Trash: hidden from every active-lead
    # list/pool/board query, not editable, and recoverable via restore
    # until an admin/head permanently destroys it.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Set when this lead was merged into another (dedup): the surviving lead's id.
    # archived_at is set too. Self-referential FK (SET NULL) — soft, reversible.
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True
    )
    won_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lost_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lost_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ai_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Папка клиента на Google Диске. Одна папка может стоять у нескольких
    # лидов. Без внешнего ключа — см. app/drive/models.py. Пишет только
    # app.drive.services и слияние дублей.
    drive_folder_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    drive_linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    drive_linked_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Messenger identifiers (Sprint 3.4). Used to match inbound Telegram /
    # MAX webhooks back to an existing Lead before falling back to phone.
    tg_chat_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    max_user_id: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Lead AI Agent memory (Sprint 3.1 Phase B). Stored as JSONB at the
    # DB level — migration 0022 creates the column with `postgresql.JSONB`.
    # SQLAlchemy's plain `JSON` here maps to the same JSONB on Postgres
    # and stays compatible with the test-suite's sqlalchemy stub which
    # only exposes `JSON` / `UUID` from `sqlalchemy.dialects.postgresql`
    # (importing `JSONB` at module level breaks `test_audit.py`,
    # `test_email_sender.py`, `test_automation_*.py` collection — those
    # files predate this column). Schema of the dict is enforced by
    # Pydantic models in `app/lead_agent/schemas.py` — at the Python
    # level this is opaque.
    agent_state: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        server_default=sa.text("'{}'::jsonb"),
        default=dict,
    )

    # Disambiguate FKs: after migration 0029 there are TWO foreign-key
    # paths between leads ⇄ contacts (the original Contact.lead_id and
    # the new Lead.primary_contact_id). `foreign_keys` pins this
    # relationship to the Contact-side column so SQLAlchemy can build
    # the join clause.
    @property
    def priority_label(self) -> str | None:
        """Human-readable Russian label derived from the raw priority
        letter. Read by `LeadOut`/`LeadListItemOut` via
        `from_attributes=True`; the LeadCard header pill renders this
        instead of "B"/"C"/"D"."""
        from app.leads.scoring import priority_label

        return priority_label(self.priority)

    contacts: Mapped[list["Contact"]] = relationship(  # type: ignore[name-defined]
        back_populates="lead",
        cascade="all, delete-orphan",
        foreign_keys="Contact.lead_id",
    )
    activities: Mapped[list["Activity"]] = relationship(  # type: ignore[name-defined]
        back_populates="lead", cascade="all, delete-orphan"
    )
    followups: Mapped[list["Followup"]] = relationship(  # type: ignore[name-defined]
        back_populates="lead", cascade="all, delete-orphan", order_by="Followup.position"
    )

    __table_args__ = (
        sa.Index("idx_leads_company_id", "company_id"),
        sa.Index("ix_leads_workspace_stage", "workspace_id", "stage_id"),
        sa.Index("ix_leads_workspace_assignment", "workspace_id", "assignment_status"),
        sa.Index("ix_leads_rotting", "is_rotting_stage", "is_rotting_next_step"),
        sa.Index("ix_leads_workspace_tg_chat_id", "workspace_id", "tg_chat_id"),
        sa.Index("ix_leads_workspace_max_user_id", "workspace_id", "max_user_id"),
        sa.Index("ix_leads_workspace_assigned_to", "workspace_id", "assigned_to"),
        sa.Index("ix_leads_workspace_needs_review", "workspace_id", "needs_review"),
        sa.Index("ix_leads_workspace_deleted_at", "workspace_id", "deleted_at"),
        # Same CHECKs the migrations create (0056, 0060), so a schema built
        # from the models (test fixtures) rejects the same values as prod.
        sa.CheckConstraint(
            "commercial_model IS NULL OR commercial_model IN ('sale', 'rental')",
            name="ck_leads_commercial_model",
        ),
        sa.CheckConstraint(
            "deal_brand IS NULL OR deal_brand IN ('AeroMilk', 'DrinkX')",
            name="ck_leads_deal_brand",
        ),
    )


class LeadStageHistory(Base, UUIDPrimaryKeyMixin):
    """Append-only audit of stage transitions (migration 0029).

    One open row per lead at any time (`exited_at IS NULL`). The
    `stage_change.move_stage` post-action closes the open row on
    transition and inserts a fresh open row for the destination
    stage. Complements `activities` of `type='stage_change'` — that
    log keeps per-event payload (gate violations, source, automation
    id); this table is for «how long has this lead been in stage X»
    queries that shouldn't have to scan Activity payload_json.
    """

    __tablename__ = "lead_stage_history"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
    )
    stage_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stages.id", ondelete="CASCADE"),
        nullable=False,
    )
    entered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )
    exited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    duration_sec: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    __table_args__ = (
        sa.Index("ix_lead_stage_history_lead_entered", "lead_id", "entered_at"),
    )


class LeadParticipant(Base, UUIDPrimaryKeyMixin):
    """Участник лида — второй менеджер рядом с ответственным (migration 0066).

    Ответственный у лида один (`leads.assigned_to`), участников сколько
    угодно. Участник видит карточку, пишет комментарии, звонит и ведёт свои
    задачи, но этап, поля, передачу и закрытие меняет только ответственный
    (см. `app/leads/access.py`). Все цифры по менеджерам считаются по
    ответственному — участники их не удваивают.
    """

    __tablename__ = "lead_participants"

    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    added_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )

    __table_args__ = (
        sa.UniqueConstraint("lead_id", "user_id", name="uq_lead_participants_lead_user"),
        sa.Index("ix_lead_participants_user", "user_id"),
    )


class LeadDuplicateDismissal(Base, UUIDPrimaryKeyMixin):
    """«Это разные клиенты» — пара лидов, которую человек отметил как не
    дубль (migration 0074). Подсветка дублей такую пару больше не показывает.

    Пара хранится упорядоченно (`lead_low_id < lead_high_id`), чтобы одна и
    та же пара не легла двумя строками. Слияние эти строки не переносит:
    отметка касается именно двух этих лидов.
    """

    __tablename__ = "lead_duplicate_dismissals"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    lead_low_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    lead_high_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    dismissed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )

    __table_args__ = (
        sa.UniqueConstraint(
            "lead_low_id", "lead_high_id", name="uq_lead_duplicate_dismissals_pair"
        ),
        sa.Index("ix_lead_duplicate_dismissals_workspace", "workspace_id"),
    )
