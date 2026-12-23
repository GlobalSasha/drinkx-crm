"""Application config — read from env via Pydantic Settings."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Core
    app_env: str = Field(default="development", description="development|staging|production")
    log_level: str = "INFO"
    # Directory for the rotating JSON log file (read back by GET /admin/logs).
    # Empty = stdout only (dev). Production sets LOG_DIR=/app/logs (a bind mount
    # to /opt/drinkx-crm/logs on the host).
    log_dir: str = ""
    cors_origins: list[str] = ["http://localhost:3000"]

    # Single-workspace model (hotfix/single-workspace, 2026-05-08).
    # The first user to sign in creates the shared workspace under this
    # name; every subsequent user joins it as `manager`. Override via
    # `WORKSPACE_NAME` env var.
    workspace_name: str = "DrinkX"

    # Bootstrap allow-list (audit round 4, plan 020). Comma-separated emails
    # permitted to create the first workspace as admin. In production, if this
    # is empty or the first caller's email is not listed, bootstrap is REFUSED
    # (fail-closed) so a stray sign-in can't seize admin of the shared
    # workspace. In non-production it is ignored (local dev keeps
    # first-caller-wins for convenience).
    bootstrap_admin_emails: str = ""

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://drinkx:drinkx@localhost:5432/drinkx_crm",
        description="async SQLAlchemy URL",
    )

    # Redis (Celery broker + cache)
    redis_url: str = Field(default="redis://localhost:6379/0")

    # Supabase (Auth) — naming matches the modern Supabase dashboard:
    #   PUBLISHABLE_KEY = old "anon key" (safe in browser)
    #   SECRET_KEY      = old "service_role key" (server only)
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_storage_bucket: str = "lead-files"

    # AI providers — see CLAUDE.md and ADR-018
    # Primary: Xiaomi MiMo (OpenAI-compatible). Anthropic / Gemini / DeepSeek as fallbacks.
    mimo_api_key: str = ""
    mimo_base_url: str = "https://api.xiaomimimo.com/v1"
    mimo_model_pro: str = "mimo-v2.6-pro"      # high-value: Sales Coach, scoring, synthesis for fit≥8
    mimo_model_flash: str = "mimo-v2.6-flash"  # bulk/cheap: Research Agent, Daily Plan, pre-filter
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-5"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash-exp"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    openai_api_key: str = ""                 # vision (GPT-4o) + emergency only
    brave_api_key: str = ""
    apify_token: str = ""

    # Default LLM backend + fallback chain (ADR-018)
    crm_ai_backend: str = "mimo"
    llm_fallback_chain: list[str] = ["mimo", "anthropic", "gemini", "deepseek"]

    # Sentry
    sentry_dsn: str = ""

    # AI cost guards
    ai_monthly_budget_usd: float = 200.0
    ai_max_parallel_jobs: int = 5
    ai_max_enrichments_per_lead_per_day: int = 1

    # SMTP — daily email digest (Sprint 1.5).
    # Stub mode is on while smtp_host is empty: rendered email is logged
    # to stdout instead of sent (mirrors ADR-014 stub-mode pattern).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "DrinkX CRM <noreply@crm.drinkx.tech>"
    # Comma-separated emails that get the daily digest. Empty = every
    # active user. Lets the digest roll out to one person first.
    digest_recipients: str = ""
    # Master switch for the 08:30 digest. Off since 09.12.2026: the letter
    # repeated the same AI «plan» every day and showed no real tasks
    # (Кирилл asked to stop it). Turn on once it is built from tasks.
    digest_enabled: bool = False

    # Web Push (phone notifications with the CRM closed). Off while the
    # keys are empty: subscriptions are still stored, nothing is sent.
    # Generate once: `python -m app.notifications.push keys`.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:admin@drinkx.tech"

    # Public-facing URLs — used to build OAuth redirect_uri and to send
    # the user back to the SPA after callback.
    api_base_url: str = "http://localhost:8000"
    frontend_base_url: str = "http://localhost:3000"

    # Google OAuth (Gmail Inbox sync — Sprint 2.0).
    # Reuses the same OAuth client as Supabase Google sign-in if it
    # already exists on the project. The Gmail readonly scope is
    # requested separately via /api/inbox/connect-gmail.
    google_client_id: str = ""
    google_client_secret: str = ""
    gmail_scopes: str = "https://www.googleapis.com/auth/gmail.readonly"
    gmail_history_months: int = 6
    gmail_sync_interval_minutes: int = 5
    gmail_max_body_chars: int = 10000

    # Папки клиентов на Google Диске. Пока хоть одно поле пустое, раздел
    # «Документы» скрыт. Файл ключа — путь ВНУТРИ контейнера.
    drive_root_folder_id: str = ""
    drive_service_account: str = ""
    # projects/<номер>/locations/global/workloadIdentityPools/<пул>/providers/<провайдер>
    drive_wif_provider: str = ""
    drive_signing_key_id: str = ""
    drive_signing_key_file: str = ""

    # Lead-agent (Блейк) AUTOMATIC feed suggestions. When false (default),
    # the scheduled silence scan and the stage-change / inbox refresh
    # triggers become no-ops, so no automatic `ai_suggestion` cards are
    # written to the lead activity feed. Manual «Спросить Блейка»
    # (POST /leads/{id}/feed/ask-blake) is a separate path and stays on.
    # Set env LEAD_AGENT_AUTO_SUGGESTIONS_ENABLED=true to re-enable.
    lead_agent_auto_suggestions_enabled: bool = False

    # Credential encryption at rest (Sprint 2.1 G1).
    # If empty, channel credentials are stored as plaintext and a startup
    # WARNING is logged once. Generate a key with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    fernet_key: str = ""

    # Bulk import (Sprint 2.1).
    # Hard cap on a single uploaded file. 10MB covers ~50k rows of typical
    # CRM exports while keeping the in-memory parse + Postgres diff_json
    # write within sane bounds.
    import_max_upload_mb: int = 10

    # WebForms (Sprint 2.2). Per-IP submit rate limit. 10/min is enough
    # for any human + a small testing buffer; bots get throttled at 11.
    form_rate_limit_per_minute: int = 10

    # Sprint 3.4 — Unified Inbox: messenger + phone channels.
    #
    # Telegram Business Bot. One bot per CRM installation (single-tenant
    # for now). Webhook URL is registered once via
    #   curl https://api.telegram.org/bot${TOKEN}/setWebhook \
    #     -d url=${API_BASE}/api/webhooks/telegram \
    #     -d secret_token=${SECRET}
    # `default_workspace_id` is used when an unmatched inbound message
    # arrives — we need a workspace to anchor it to. Leave empty in
    # single-workspace deployments (we'll fall back to the only row).
    telegram_bot_token: str = ""
    telegram_webhook_secret: str = ""
    default_workspace_id: str = ""

    # Mango Office VPBX (Sprint 3.4 G4).
    # `mango_api_key` is the vpbx_api_key issued in the Mango personal
    # cabinet; `mango_api_salt` is the matching secret used to compute
    # the `sign` field that authenticates BOTH outbound commands and
    # inbound webhook events. Mango's signing formula is
    #   sign = sha256(vpbx_api_key + json + api_salt)
    # where `json` is the literal JSON command body for outbound,
    # or — for inbound webhooks — the serialized event payload.
    # Leave the salt empty in dev; the webhook then accepts unsigned
    # payloads and logs a startup-once warning.
    mango_api_key: str = ""
    mango_api_salt: str = ""
    mango_api_base: str = "https://app.mango-office.ru"

    # STT (Sprint 3.4 G4b — call transcription).
    # `stt_provider` selects the implementation: 'salute' (default,
    # Sber SaluteSpeech), 'yandex' (Yandex SpeechKit, not shipped in
    # the MVP), or 'whisper' (placeholder for future on-prem use).
    # SaluteSpeech uses OAuth2 — `salute_client_id` + `salute_client_secret`
    # are the credential pair from the Sber developer cabinet (the
    # value passed to Basic-auth is base64(client_id:client_secret)).
    stt_provider: str = "salute"
    salute_client_id: str = ""
    salute_client_secret: str = ""
    salute_scope: str = "SALUTE_SPEECH_PERS"

    # Outbound webhooks (plan 017 / ADR-022) — the `http_request`
    # automation action signs every outbound POST body with this secret
    # via HMAC-SHA256 (`X-DrinkX-Signature` header). One shared secret
    # per deployment in this slice — see ADR-022 §2 for why per-endpoint
    # secrets are deferred to phase 2 (event-subscription registry).
    # Empty in dev signs with an empty key (fine for local testing; set
    # a real value in production).
    automation_http_signing_secret: str = ""

    def bootstrap_admin_emails_set(self) -> set[str]:
        """Normalized set of allow-listed bootstrap-admin emails (plan 020)."""
        return {
            e.strip().lower()
            for e in self.bootstrap_admin_emails.split(",")
            if e.strip()
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
