"""Acting-tenant context resolution and permission enforcement for F11."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import set_tenant_context
from app.core.logging import get_logger
from app.core.rate_limit import UserRateLimiter
from app.modules.delegations.models import ProviderDelegation
from app.modules.tenants.models import Tenant
from app.modules.users.models import User

logger = get_logger(__name__)

ACTING_TENANT_HEADER = "X-Acting-Tenant"
_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_READ_ALLOWED_PREFIXES = (
    "/api/v1/assets",
    "/api/v1/scans",
    "/api/v1/vulnerabilities",
    "/api/v1/dashboard",
    "/api/v1/email-posture",
    "/api/v1/evidence",
    "/api/v1/reports",
    "/api/v1/incidents",
    "/api/v1/notifications",
)
_MUTATION_PERMISSION_BY_PREFIX: tuple[tuple[str, str], ...] = (
    ("/api/v1/assets", "manage_assets"),
    ("/api/v1/scans", "run_scans"),
    ("/api/v1/vulnerabilities", "triage"),
    ("/api/v1/incidents", "triage"),
)


@dataclass(frozen=True, slots=True)
class ActingContext:
    provider_tenant_id: UUID
    client_tenant_id: UUID
    delegation_id: UUID
    permissions: tuple[str, ...]


_acting_context_var: ContextVar[ActingContext | None] = ContextVar(
    "acting_context", default=None
)


def get_current_acting_context() -> ActingContext | None:
    return _acting_context_var.get()


def clear_acting_context() -> None:
    _acting_context_var.set(None)


def _matches_prefix(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(f"{prefix}/")


def _required_permission_for_request(request: Request) -> str:
    path = request.url.path
    if request.method.upper() in _READ_METHODS:
        for prefix in _READ_ALLOWED_PREFIXES:
            if _matches_prefix(path, prefix):
                return "read"
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acción no permitida en contexto delegado",
        )
    for prefix, perm in _MUTATION_PERMISSION_BY_PREFIX:
        if _matches_prefix(path, prefix):
            return perm
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Acción no permitida en contexto delegado",
    )


async def resolve_acting_tenant(
    *,
    raw_header: str,
    user: User,
    db: AsyncSession,
    redis: Redis,
    request: Request | None,
) -> UUID:
    """Validate X-Acting-Tenant delegation, enforce permissions, and switch RLS context."""
    if user.is_superadmin or user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Superadmin no puede actuar mediante delegación",
        )

    if settings.RATE_LIMIT_ENABLED:
        rl = await UserRateLimiter(redis).check_and_increment(
            str(user.id), "acting_tenant", 120, 60
        )
        if not rl.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests",
                headers={"Retry-After": str(rl.retry_after)},
            )

    try:
        target_tenant_id = UUID(raw_header.strip())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delegación no encontrada",
        ) from None

    provider_tenant_id = user.tenant_id
    if target_tenant_id == provider_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delegación no encontrada",
        )

    # Enforce allowlist before elevating DB session to superadmin.
    required_perm: str | None = (
        _required_permission_for_request(request)
        if isinstance(request, Request)
        else None
    )

    now = datetime.now(UTC)
    await db.execute(
        text(
            "SELECT "
            "set_config('app.is_superadmin', 'true', true), "
            "set_config('app.current_tenant', '', true)"
        )
    )
    try:
        delegation = (
            await db.execute(
                select(ProviderDelegation)
                .join(Tenant, Tenant.id == ProviderDelegation.client_tenant_id)
                .where(
                    ProviderDelegation.provider_tenant_id == provider_tenant_id,
                    ProviderDelegation.client_tenant_id == target_tenant_id,
                    ProviderDelegation.status == "active",
                    ProviderDelegation.revoked_at.is_(None),
                    ProviderDelegation.expires_at > now,
                    Tenant.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
    finally:
        await set_tenant_context(db, provider_tenant_id, False)

    if delegation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delegación no encontrada o inactiva",
        )

    if required_perm is not None and required_perm not in delegation.permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permisos insuficientes en la delegación",
        )

    # Cap effective role by delegation permissions and never elevate above user's own role.
    has_write_perm = any(
        p in delegation.permissions for p in ("manage_assets", "run_scans", "triage")
    )
    if isinstance(request, Request) and request.method.upper() in _READ_METHODS:
        effective_role = "viewer"
    elif has_write_perm and user.role == "admin":
        effective_role = "admin"
    elif has_write_perm and user.role == "analyst":
        effective_role = "analyst"
    else:
        effective_role = "viewer"

    # Detach ORM instance before overriding transient tenant/role for this request only.
    if user in db:
        db.expunge(user)
    user.tenant_id = target_tenant_id
    user.role = effective_role

    await set_tenant_context(db, target_tenant_id, False)
    _acting_context_var.set(
        ActingContext(
            provider_tenant_id=provider_tenant_id,
            client_tenant_id=target_tenant_id,
            delegation_id=delegation.id,
            permissions=tuple(delegation.permissions),
        )
    )
    return target_tenant_id
