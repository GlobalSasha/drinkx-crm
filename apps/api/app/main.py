"""FastAPI app factory."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings

# Реестр моделей: наполняет Base.metadata всеми доменными моделями ДО того,
# как роутеры соберут mapper'ы. Прод-энтрипоинт — `uvicorn app.main:app`
# (Dockerfile CMD), и без этого импорта строковые ForeignKey из
# app/leads/models.py на utm_sources/utm_mediums/utm_campaigns остаются без
# таблиц-целей в metadata (app.main их модуль не импортирует) — первый
# POST /leads падает на flush с NoReferencedTableError. Тот же приём уже
# применён в app/scheduled/celery_app.py.
import app.models_registry  # noqa: F401, E402


class PublicFormsCORSMiddleware(BaseHTTPMiddleware):
    """Wildcard-CORS for `/api/public/*` (Sprint 2.2 WebForms).

    The global CORSMiddleware below is restricted to `cors_origins` so
    /api/leads etc. don't accidentally accept calls from arbitrary
    domains. Public form submissions, by design, must accept any origin
    — that's the whole point of an embeddable form. This middleware
    runs ahead of the global one and short-circuits OPTIONS preflight
    + adds permissive CORS headers on the response, ONLY for paths
    starting with `/api/public/`.

    Bearer-Authorization isn't a CORS credential per spec, so wildcard
    origin + no credentials is the right shape here. Cookies are not
    used for these endpoints.
    """

    async def dispatch(self, request: Request, call_next):
        is_public = request.url.path.startswith("/api/public/")
        if is_public and request.method == "OPTIONS":
            return Response(
                status_code=200,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type",
                    "Access-Control-Max-Age": "86400",
                },
            )
        response = await call_next(request)
        if is_public:
            response.headers["Access-Control-Allow-Origin"] = "*"
        return response

log = structlog.get_logger()


def create_app() -> FastAPI:
    s = get_settings()
    from app.observability import configure_logging
    configure_logging(s)
    from app.scheduled.celery_app import configure_api_publisher
    configure_api_publisher()

    # Build the MCP sub-app once so we can (a) mount it and (b) drive its
    # lifespan from the FastAPI lifespan below. Starlette does NOT propagate
    # lifespan to sub-apps mounted via ``app.mount(...)``, so without this the
    # StreamableHTTPSessionManager's ``run()`` never starts and the first /mcp
    # request raises ``RuntimeError("Task group is not initialized")``.
    from app.external.mcp_server import build_mcp_app
    mcp_app = build_mcp_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        log.info("api.startup", env=s.app_env)
        # Plan 024: warn once at startup when outbound webhooks would be signed
        # with an empty HMAC key (signature provides no authenticity then).
        if not (s.automation_http_signing_secret or "").strip():
            log.warning(
                "config.automation_http_signing_secret.empty",
                detail=(
                    "AUTOMATION_HTTP_SIGNING_SECRET is empty — outbound "
                    "http_request webhook signatures are NOT authenticated. "
                    "Set it in production .env."
                ),
            )
        # Sentry init (only if DSN set) — keep cheap on startup
        from app.observability import init_sentry_if_dsn
        init_sentry_if_dsn(s)
        # Enter the mounted MCP app's lifespan so the streamable-HTTP session
        # manager's ``run()`` executes for the whole app lifetime.
        async with mcp_app.router.lifespan_context(_app):
            yield
        log.info("api.shutdown")

    app = FastAPI(
        title="DrinkX CRM API",
        version="0.1.0",
        lifespan=lifespan,
        # nginx отдаёт API наружу, поэтому в production схема и страницы
        # /docs и /redoc выключены: без openapi_url FastAPI не создаёт все три.
        openapi_url=None if s.app_env == "production" else "/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Added LAST so it runs FIRST in the middleware stack (Starlette
    # executes outermost-to-innermost on request, innermost-to-outermost
    # on response). This lets us short-circuit /api/public/* preflight
    # before the restrictive global CORSMiddleware sees it.
    app.add_middleware(PublicFormsCORSMiddleware)

    # DRINKX_GIT_SHA is baked into the image at build time (apps/api/Dockerfile,
    # GIT_SHA build arg). Reporting it here lets the deploy workflow confirm over
    # HTTPS that the release it just shipped is the one answering, instead of
    # treating any HTTP 200 as a successful deploy.
    build_sha = os.getenv("DRINKX_GIT_SHA", "unknown")

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "sha": build_sha}

    @app.get("/version", tags=["meta"])
    async def version() -> dict[str, str]:
        return {"version": "0.1.0", "env": s.app_env, "sha": build_sha}

    # Domain routers — see AUTOPILOT.md
    from app.auth.routers import router as auth_router
    app.include_router(auth_router)

    from app.leads.routers import router as leads_router
    app.include_router(leads_router)

    from app.contacts.routers import router as contacts_router
    app.include_router(contacts_router)

    from app.activity.routers import router as activity_router
    from app.activity.routers import feed_router as activity_feed_router
    from app.activity.routers import me_router as activity_me_router
    from app.activity.routers import lead_tasks_router as activity_lead_tasks_router
    from app.activity.routers import tasks_router as activity_tasks_router
    from app.activity.files_router import router as activity_files_router
    app.include_router(activity_router)
    app.include_router(activity_feed_router)
    app.include_router(activity_me_router)
    app.include_router(activity_tasks_router)
    app.include_router(activity_lead_tasks_router)
    app.include_router(activity_files_router)

    from app.followups.routers import (
        me_router as followups_me_router,
        router as followups_router,
    )
    app.include_router(followups_router)
    app.include_router(followups_me_router)

    from app.pipelines.routers import router as pipelines_router
    app.include_router(pipelines_router)

    from app.lead_sources.routers import router as lead_sources_router
    app.include_router(lead_sources_router)

    from app.enrichment.routers import router as enrichment_router
    app.include_router(enrichment_router)

    from app.daily_plan.routers import router as daily_plan_router
    app.include_router(daily_plan_router)

    from app.notifications.routers import router as notifications_router
    app.include_router(notifications_router)

    from app.reminders.routers import router as reminders_router
    app.include_router(reminders_router)

    from app.quote.routers import router as products_router
    from app.quote.routers import quotes_router
    app.include_router(products_router)
    app.include_router(quotes_router)

    from app.notes.routers import router as notes_router
    app.include_router(notes_router)

    from app.drive.routers import lead_router as lead_drive_router
    from app.drive.routers import router as drive_router
    app.include_router(lead_drive_router)
    app.include_router(drive_router)

    from app.projects.routers import lead_router as lead_projects_router
    from app.projects.routers import router as projects_router
    app.include_router(lead_projects_router)
    app.include_router(projects_router)

    from app.audit.routers import router as audit_router
    app.include_router(audit_router)

    from app.logs.routers import router as logs_router
    app.include_router(logs_router)

    from app.llm_usage.routers import router as llm_costs_router
    app.include_router(llm_costs_router)

    from app.inbox.routers import (
        lead_inbox_router,
        router as inbox_router,
    )
    app.include_router(inbox_router)
    app.include_router(lead_inbox_router)

    from app.inbox.webhooks import webhooks_router
    app.include_router(webhooks_router)

    from app.import_export.routers import (
        export_router as import_export_export_router,
        router as import_export_router,
    )
    app.include_router(import_export_router)
    app.include_router(import_export_export_router)

    from app.forms.routers import router as forms_router
    app.include_router(forms_router)

    from app.forms.public_routers import public_router as forms_public_router
    app.include_router(forms_public_router)

    from app.users.routers import router as users_router
    app.include_router(users_router)

    from app.settings.routers import router as settings_router
    app.include_router(settings_router)

    from app.custom_attributes.routers import router as custom_attributes_router
    app.include_router(custom_attributes_router)

    from app.template.routers import router as templates_router
    app.include_router(templates_router)

    from app.automation_builder.routers import router as automations_router
    app.include_router(automations_router)

    from app.lead_agent.routers import router as lead_agent_router
    app.include_router(lead_agent_router)

    from app.companies.routers import router as companies_router
    app.include_router(companies_router)

    from app.search.routers import router as search_router
    app.include_router(search_router)

    from app.team.routers import router as team_router
    app.include_router(team_router)

    from app.company.routers import router as company_router
    app.include_router(company_router)

    from app.presence.routers import router as presence_router
    app.include_router(presence_router)

    from app.base_update.routers import router as base_update_router
    app.include_router(base_update_router)

    from app.external.routers import router as external_router
    app.include_router(external_router)

    from app.insights.routers import company_router as voice_router
    from app.insights.routers import worker_router as insights_worker_router
    app.include_router(voice_router)
    app.include_router(insights_worker_router)

    app.mount("/mcp", mcp_app)

    return app


app = create_app()
