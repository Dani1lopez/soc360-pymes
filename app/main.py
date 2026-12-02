from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import prometheus_client
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CollectorRegistry, multiprocess
from redis.asyncio import Redis
from sqlalchemy import text

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine, set_tenant_context
from app.core.exceptions import (
    RedisOutageError,
    ServiceUnavailableError,
    TemporaryUnavailableError,
)
from app.core.llm import get_llm_provider

# Imported at module level: ``create_app`` and ``shutdown`` use it below, and an
# inline import inside a hot path is exactly what R-15.1.2 forbids. The module is
# light (a base HTTP provider), so nothing heavy is pulled into boot.
from app.core.llm.providers import _BaseHTTPProvider
from app.core.logging import get_logger, setup_logging

# ``_current_bytes``/``_previous_bytes`` are primed inside ``create_app`` (see
# below); importing them here is safe and already implied: this module imports
# ``app.core.metrics_auth`` members at module level just below.
from app.core.metrics_auth import (
    _current_bytes,
    _previous_bytes,
    _extract_header,
    _unauthorized_response,
    verify_metrics_token,
)
from app.core.middleware import HTTPSRedirectMiddleware, SecurityHeadersMiddleware
from app.core.redis import close_pool, get_redis_client, ping_redis_with_retry
from app.event_bus import EventBus, EventConsumer, drain_dlq_tasks
from app.modules.assets.ownership.router import router as asset_ownership_router
from app.modules.assets.router import router as assets_router
from app.modules.audit.router import router as audit_router
from app.modules.evidence.router import router as evidence_router
from app.modules.evidence.service import EvidenceService
from app.modules.transparency.router import router as transparency_router
from app.modules.auth.router import router as auth_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.delegations.router import router as delegations_router
from app.modules.email_posture.router import router as email_posture_router
from app.modules.enrichment.router import router as enrichment_router
from app.modules.reports.router import router as reports_router
from app.modules.scans.router import router as scans_router
from app.modules.sharing.router import router as sharing_router
from app.modules.notifications.router import router as notifications_router
from app.modules.incidents.router import router as incidents_router
from app.modules.collective_defense.router import router as collective_defense_router
from app.modules.controls.router import router as controls_router
from app.modules.questionnaires.router import router as questionnaires_router
from app.modules.remediation.router import router as remediation_router
from app.modules.tenants.router import router as tenants_router
from app.modules.users.router import router as users_router
from app.modules.vulnerabilities.router import router as vulnerabilities_router

setup_logging()
logger = get_logger(__name__)

APP_VERSION = "0.1.0"

# Maximum milliseconds XREADGROUP blocks waiting for new messages (issue #133).
# Replaces the old asyncio.sleep(1) busy-poll.
_XREADGROUP_BLOCK_MS: int = 5000

# Backoff after an unexpected error in the consumer loop.
# Intentionally short — just enough to avoid a tight spin if Redis is flaky.
_ERROR_BACKOFF_SECONDS: float = 0.1


async def _consumer_loop(
    *,
    redis_client: Redis,
    consumer: EventConsumer,
    stop_event: asyncio.Event,
) -> None:
    """Background loop that processes events until stop_event is set.

    Recovery + blocking read pattern (issue #133):
      1. Each iteration first drains pending (unacked) messages via
         ``read_pending()`` so messages stranded by a previous crash are
         not lost.
      2. When no pending messages remain, ``read_new(block=_XREADGROUP_BLOCK_MS)``
         blocks for up to 5 s waiting for new messages — eliminating the
         old 1 s busy-poll.

    Closes the Redis client exactly once on exit (normal, exception, or
    cancellation).  Re-raises asyncio.CancelledError so the asyncio task
    machinery handles it correctly.
    """
    try:
        while not stop_event.is_set():
            try:
                # Step 1 — recover any pending (unacked) messages first.
                # read_pending() is non-blocking; when there are no pending
                # entries the XPENDING call returns an empty list quickly.
                pending = await consumer.read_pending()
                if pending:
                    messages = pending
                else:
                    # Step 2 — no pending work; block for new messages.
                    messages = await consumer.read_new(block=_XREADGROUP_BLOCK_MS)

                for msg in messages:
                    msg_id = msg["message_id"]
                    acknowledgement_eligible = await EventBus._dispatch_event(
                        "auth.login",
                        msg.get("data", {}),
                        redis_client,
                        message_id=msg_id,
                    )
                    if acknowledgement_eligible:
                        await consumer.ack(msg["message_id"])
            except asyncio.CancelledError:
                logger.info("event_consumer_loop_cancelled")
                raise
            except Exception:
                # Log unexpected errors and back off briefly; do not busy-loop.
                logger.exception("event_consumer_loop_error")
                await asyncio.sleep(_ERROR_BACKOFF_SECONDS)
    finally:
        # Always close the redis client, even on cancellation or exception.
        await redis_client.aclose()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Inicialización de servicios al arrancar
    logger.info("soc360.startup", environment=settings.ENVIRONMENT)

    # Guard: MockLLMProvider must never run in production (issue #139).
    # If LLM_PROVIDER=mock accidentally lands in prod, the system would
    # "work" but return fake vulnerability analysis — undetectable without
    # this explicit check.
    if settings.ENVIRONMENT == "production" and settings.LLM_PROVIDER == "mock":
        raise RuntimeError(
            "MockLLMProvider is not allowed in production. "
            "Set LLM_PROVIDER to a real provider (groq, openai, anthropic, etc.)."
        )

    # Guard: evidence signing key must be valid and registered at startup (F04 / #69).
    # In production this fails closed when unconfigured; in any environment a
    # partially or invalidly configured key fails closed immediately.
    has_evidence_key_config = bool(
        settings.EVIDENCE_SIGNING_KEY_ID
        or settings.EVIDENCE_SIGNING_PRIVATE_KEY
        or settings.EVIDENCE_SIGNING_KEY_FILE
    )
    if settings.ENVIRONMENT == "production" or has_evidence_key_config:
        evidence_service = EvidenceService.from_settings()
        async with AsyncSessionLocal() as db_session:
            await set_tenant_context(db_session, None, is_superadmin=True)
            await evidence_service.ensure_key_registered(db_session)
            await db_session.commit()
        logger.info(
            "soc360.evidence_signing_key_ready",
            key_id=evidence_service.key_id,
        )
    else:
        logger.warning(
            "soc360.evidence_signing_key_unconfigured",
            environment=settings.ENVIRONMENT,
        )

    # Log the active LLM provider at startup for operational visibility.
    active_provider = get_llm_provider()
    logger.warning(
        "soc360.llm_provider_active",
        provider=type(active_provider).__name__,
        provider_name=settings.LLM_PROVIDER,
    )

    # Verificar Redis — retry on transient blips (issue #128)
    if not await ping_redis_with_retry(
        max_attempts=settings.REDIS_STARTUP_MAX_ATTEMPTS,
        backoff_base_seconds=settings.REDIS_STARTUP_BACKOFF_BASE_SECONDS,
    ):
        raise RuntimeError(
            f"No se pudo conectar a Redis tras {settings.REDIS_STARTUP_MAX_ATTEMPTS} intentos"
        )
    logger.info("soc360.redis_connected")

    # Start event consumer background task
    redis_client = await get_redis_client()
    consumer = EventConsumer(
        redis_client=redis_client,
        event_type="auth.login",
        consumer_name="soc360-lifespan",
        group_name=settings.EVENT_CONSUMER_GROUP,
    )
    stop_event = asyncio.Event()

    task = asyncio.create_task(
        _consumer_loop(
            redis_client=redis_client,
            consumer=consumer,
            stop_event=stop_event,
        ),
        name="event-consumer",
    )

    yield

    # Liberación de recursos al apagar
    stop_event.set()
    try:
        await asyncio.wait_for(task, timeout=5.0)
    except TimeoutError:
        task.cancel()
    # Drain any in-flight DLQ write tasks before closing the Redis pool
    # (issue #126). A bounded timeout prevents a slow write from blocking
    # shutdown forever.
    await drain_dlq_tasks(timeout=2.0)
    await close_pool()
    # Close the LLM provider's HTTP connection pool (issue #194).
    provider = get_llm_provider()
    if isinstance(provider, _BaseHTTPProvider):
        await provider.close()
    logger.info("soc360.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="SOC as a Service para pequeñas y medianas empresas",
        version=APP_VERSION,
        docs_url="/api/docs" if settings.ENVIRONMENT != "production" else None,
        redoc_url="/api/redoc" if settings.ENVIRONMENT != "production" else None,
        openapi_url="/api/openapi.json"
        if settings.ENVIRONMENT != "production"
        else None,
        lifespan=lifespan,
    )

    # Guardia: credentials + wildcard es inseguro
    if "*" in settings.CORS_ORIGINS:
        raise ValueError(
            "CORS_ORIGINS no puede contener '*' cuando allow_credentials=True"
        )

    # Filtrado de dominios permitidos
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Acting-Tenant"],
    )
    app.add_middleware(HTTPSRedirectMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    # PR4 #260 — RedisOutageError global handler (registered before any AppError handler
    # so a future catch-all cannot shadow the 503 translation).

    async def redis_outage_handler(
        request: Request, exc: RedisOutageError
    ) -> JSONResponse:
        """Translate ``RedisOutageError`` (subclasses) to a sanitized 503 + ``Retry-After``.

        Body is ``{"detail": "service temporarily unavailable"}`` — never the
        underlying exception class name, message, or stack frame. PR5 lock-controller
        work MUST NOT catch ``TemporaryUnavailableError`` here (it is a coordination
        signal, not a transport failure).
        """
        return JSONResponse(
            status_code=503,
            content={"detail": "service temporarily unavailable"},
            headers={"Retry-After": str(settings.REDIS_OUTAGE_RETRY_AFTER_SECONDS)},
        )

    app.add_exception_handler(RedisOutageError, redis_outage_handler)  # type: ignore[arg-type]  # narrow subclass matches Starlette's wider Exception signature

    async def service_unavailable_handler(
        request: Request, exc: ServiceUnavailableError
    ) -> JSONResponse:
        """Translate health-check failures to a sanitized 503 response."""
        return JSONResponse(
            status_code=503,
            content={"detail": "service temporarily unavailable"},
            headers={"Retry-After": str(settings.REDIS_OUTAGE_RETRY_AFTER_SECONDS)},
        )

    app.add_exception_handler(ServiceUnavailableError, service_unavailable_handler)  # type: ignore[arg-type]

    async def lock_handler(
        request: Request, exc: TemporaryUnavailableError
    ) -> JSONResponse:
        """Translate lock coordination failures to a sanitized 503 response."""
        return JSONResponse(
            status_code=503,
            content={"detail": "service temporarily unavailable"},
            headers={"Retry-After": str(settings.LOCK_DEFAULT_RETRY_AFTER_SECONDS)},
        )

    app.add_exception_handler(TemporaryUnavailableError, lock_handler)  # type: ignore[arg-type]

    # Routers
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(tenants_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(assets_router, prefix="/api/v1")
    app.include_router(asset_ownership_router, prefix="/api/v1")
    app.include_router(scans_router, prefix="/api/v1")
    app.include_router(vulnerabilities_router, prefix="/api/v1")
    app.include_router(reports_router, prefix="/api/v1")
    app.include_router(dashboard_router, prefix="/api/v1")
    app.include_router(email_posture_router, prefix="/api/v1")
    app.include_router(enrichment_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")
    app.include_router(evidence_router, prefix="/api/v1")
    app.include_router(transparency_router, prefix="/api/v1")
    app.include_router(sharing_router, prefix="/api/v1")
    app.include_router(notifications_router, prefix="/api/v1")
    app.include_router(incidents_router, prefix="/api/v1")
    app.include_router(collective_defense_router, prefix="/api/v1")
    app.include_router(remediation_router, prefix="/api/v1")
    app.include_router(delegations_router, prefix="/api/v1")
    app.include_router(controls_router, prefix="/api/v1")
    app.include_router(questionnaires_router, prefix="/api/v1")

    # PR4 #260 — inline ``/metrics`` route (matches /health pattern).
    # Auth runs BEFORE any Prometheus rendering so unauthenticated scrapers cannot
    # trigger multiproc collection work.

    @app.get(
        "/metrics",
        include_in_schema=False,
        tags=["system"],
        summary="Prometheus scrape endpoint (token-authenticated).",
    )
    async def metrics_endpoint(request: Request) -> Response:
        presented = _extract_header(request)
        if not presented or not verify_metrics_token(presented):
            return _unauthorized_response()

        # Per-request registry + collector avoids cross-request state bleed.
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        payload = prometheus_client.generate_latest(registry)
        return Response(content=payload, media_type="text/plain; version=0.0.4")

    # Eagerly prime the cached byte stores so encoding failure (or empty prod token)
    # surfaces at app boot rather than on the first scrape. The stores themselves
    # are imported at module level; only the priming stays here.
    _current_bytes.cache_clear()
    _previous_bytes.cache_clear()
    _current_bytes()
    _previous_bytes()

    # Endpoint para verificar que el servidor está vivo
    @app.get("/health", tags=["system"])
    async def health():
        return {"status": "ok", "version": APP_VERSION}

    # ─── Database health — index invalidity probe ────────────────────────
    # Inline (not a router) so it lives next to its sibling /health route.
    # Requires the same metrics-token auth as /metrics; no tenant scoping:
    # PostgreSQL indexes are schema-global, not per-tenant. Uses the bare
    # `engine` from app.core.database with the
    # AUTOCOMMIT isolation level so SQLAlchemy 2.x does NOT auto-begin a
    # transaction (spec db-index-health-check REQ-5).
    @app.get(
        "/health/db/indexes",
        tags=["system"],
        summary="List invalid public-schema indexes (k8s probe target).",
    )
    async def db_index_health(request: Request):
        presented = _extract_header(request)
        if not presented or not verify_metrics_token(presented):
            return _unauthorized_response()

        sql = text(
            "SELECT c.relname AS indexname "
            "FROM pg_index i "
            "JOIN pg_class c ON c.oid = i.indexrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND NOT i.indisvalid"
        )
        try:
            autocommit_engine = engine.execution_options(isolation_level="AUTOCOMMIT")
            async with autocommit_engine.connect() as conn:
                rows = (await conn.execute(sql)).fetchall()
        except Exception as exc:
            logger.warning("db_index_health.connection_failed", error=str(exc))
            return JSONResponse(
                status_code=503,
                content={
                    "status": "degraded",
                    "invalid": [],
                    "error": "db_unreachable",
                },
            )
        invalid = [r[0] for r in rows]
        if invalid:
            return JSONResponse(
                status_code=503,
                content={"status": "degraded", "invalid": invalid},
            )
        return {"status": "ok", "invalid": []}

    return app


app = create_app()
