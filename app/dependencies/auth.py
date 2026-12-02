"""Authentication dependencies: OAuth2 scheme, current user, role guards."""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db, set_tenant_context
from app.core.exceptions import ServiceUnavailableError
from app.core.logging import get_logger
from app.core.metrics import METRIC_OUTAGES
from app.core.outage import _FLOW_ID_AUTH_CURRENT_USER_DEP
from app.core.rate_limit import UserRateLimiter
from app.core.redis import check_redis_healthy, get_redis
from app.core.security import (
    decode_access_token,
    get_required_role_level,
    has_minimum_role,
    is_token_revoked,
)
from app.dependencies.acting_tenant import (
    ACTING_TENANT_HEADER,
    clear_acting_context,
    resolve_acting_tenant,
)
from app.modules.tenants.models import Tenant
from app.modules.users.models import User

logger = get_logger(__name__)


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _get_request(request: Request) -> Request:
    return request


async def _enforce_user_rate_limit(
    user_id: UUID,
    bucket: str,
    limit: int,
    window_seconds: int,
    redis: Redis,
) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    rl_status = await UserRateLimiter(redis).check_and_increment(
        str(user_id),
        bucket,
        limit,
        window_seconds,
    )
    if not rl_status.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests",
            headers={"Retry-After": str(rl_status.retry_after)},
        )


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    request: Request | None = Depends(_get_request),
) -> User:
    try:
        payload = decode_access_token(token)
    except InvalidTokenError:
        logger.warning("auth_failed", reason="invalid_token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")

    if not user_id:
        logger.warning("auth_failed", reason="missing_sub")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        logger.warning("auth_failed", reason="invalid_user_id", user_id=user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    jti = payload.get("jti")
    if not await check_redis_healthy(redis):
        METRIC_OUTAGES.labels(flow=_FLOW_ID_AUTH_CURRENT_USER_DEP).inc()
        logger.error("redis_unhealthy", reason="auth_dependency")
        raise ServiceUnavailableError()
    if not jti or await is_token_revoked(jti, redis):
        logger.warning("auth_failed", reason="revoked_token", jti=jti)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token revocado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Temporarily elevate to superadmin so RLS allows the user lookup.
    # set_tenant_context will re-set the correct tenant context below.
    # Single roundtrip combines both set_config calls.
    await db.execute(
        text(
            "SELECT "
            "set_config('app.is_superadmin', 'true', true), "
            "set_config('app.current_tenant', '', true)"
        )
    )
    result = await db.execute(
        select(User, Tenant)
        .outerjoin(Tenant, User.tenant_id == Tenant.id)
        .where(User.id == user_uuid)
    )
    row = result.one_or_none()

    if not row or not row.User.is_active:
        logger.warning("auth_failed", reason="user_inactive", user_id=str(user_uuid))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no encontrado o inactivo",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = row.User
    credential_version = payload.get("credential_version", 0)
    if (
        type(credential_version) is not int
        or credential_version < 0
        or credential_version != user.credential_version
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token revocado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_superadmin:
        if not row.Tenant or not row.Tenant.is_active:
            logger.warning(
                "auth_failed", reason="tenant_inactive", tenant_id=str(user.tenant_id)
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tenant inactivo o no encontrado",
                headers={"WWW-Authenticate": "Bearer"},
            )
    if user.is_superadmin:
        await set_tenant_context(db, user.tenant_id, True)
    elif user.tenant_id is None:
        logger.warning(
            "auth_failed", reason="missing_tenant_id", user_id=str(user_uuid)
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no encontrado o inactivo",
            headers={"WWW-Authenticate": "Bearer"},
        )
    else:
        await set_tenant_context(db, user.tenant_id, False)

    user.current_jti = jti
    clear_acting_context()
    acting_header = (
        request.headers.get(ACTING_TENANT_HEADER)
        if isinstance(request, Request)
        else None
    )
    if acting_header:
        await resolve_acting_tenant(
            raw_header=acting_header,
            user=user,
            db=db,
            redis=redis,
            request=request,
        )
    if isinstance(request, Request) and request.method.upper() in _MUTATING_METHODS:
        await _enforce_user_rate_limit(
            user.id,
            "mutation",
            settings.RATE_LIMIT_USER_MUTATION_REQUESTS,
            settings.RATE_LIMIT_USER_MUTATION_WINDOW_SECONDS,
            redis,
        )
    return user


async def enforce_enrichment_rate_limit(
    current_user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
) -> None:
    """Enforce the stricter per-user rate limit on enrichment dispatches."""
    await _enforce_user_rate_limit(
        current_user.id,
        "enrichment",
        settings.RATE_LIMIT_ENRICHMENT_REQUESTS,
        settings.RATE_LIMIT_ENRICHMENT_WINDOW_SECONDS,
        redis,
    )


def require_role(minimum_role: str):
    """Crea una dependencia y lanza ValueError si el rol mínimo no existe."""
    get_required_role_level(minimum_role)

    async def _check(
        current_user: User = Depends(get_current_user),
    ) -> User:
        if not has_minimum_role(current_user.role, minimum_role):
            logger.warning(
                "auth_failed",
                reason="insufficient_role",
                user_id=str(current_user.id),
                actual=current_user.role,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Permisos insuficientes"
            )
        return current_user

    return _check


def require_any_role(*roles: str):
    """Authorize any user whose role matches one of ``roles`` exactly.

    This guard is RBAC-FLAVOR 2 (allowlist exact match) per design.md
    D-006: it does NOT consult any hierarchical role relationship. It is
    the right primitive when an endpoint needs to admit a fixed set of
    roles (e.g. ``admin`` + ``superadmin`` for write endpoints, the four
    canonical reader roles for read endpoints).

    ``superadmin`` is NOT implicitly included — callers MUST pass it
    explicitly when they want to admit superadmins. The four canonical
    roles are ``viewer``, ``analyst``, ``admin`` and ``superadmin``
    (see ``app.modules.users.models.User``).
    """

    async def _check(
        current_user: User = Depends(get_current_user),
    ) -> User:
        if current_user.role not in roles:
            logger.warning(
                "auth_failed",
                reason="role_not_in_allowlist",
                user_id=str(current_user.id),
                actual=current_user.role,
                allowlist=list(roles),
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permisos insuficientes",
            )
        return current_user

    return _check


async def require_superadmin(
    current_user: User = Depends(get_current_user),
) -> User:
    """Permite el acceso solo a usuarios con is_superadmin=True"""
    if not current_user.is_superadmin:
        logger.warning(
            "auth_failed",
            reason="not_superadmin",
            user_id=str(current_user.id),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Se requieren permisos de superadmin",
        )
    return current_user
