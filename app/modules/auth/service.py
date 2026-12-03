from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, update, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.core.metrics import (
    METRIC_COORDINATION_FAILURE,
    METRIC_RETRY,
)
from app.core.outage import (
    _FLOW_ID_AUTH_CHANGE_PASSWORD_REVOKE,
    _FLOW_ID_AUTH_LOGIN_EVENT_PUBLISH,
    _FLOW_ID_AUTH_POST_CREDENTIAL_SESSION_LOCK,
)
from app.core.security import (
    create_access_token,
    get_active_jtis,
    hash_password,
    hash_password_async,
    verify_password_async,
    validate_password_length,
    revoke_access_token,
    revoke_captured_user_access_tokens,
    track_jti,
    untrack_jti,
    revoke_all_user_access_tokens,
)
from app.modules.auth.models import RefreshToken
from app.modules.users.models import User
from app.modules.tenants.models import Tenant
from app.modules.auth.schemas import TokenResponse
from sqlalchemy.exc import DBAPIError

from app.core.database import set_tenant_context
from app.core.exceptions import AuthError, RedisOutageError, ServiceUnavailableError
from app.core.pii import hash_email, mask_ip, sanitize_user_agent
from app.core.redis import check_redis_healthy
from app.event_schemas import AuthLoginEvent, AuthSuperadminLoginEvent

MAX_ACTIVE_SESSIONS = 5
REFRESH_TOKEN_EXPIRE_DAYS = 7
_DUMMY_PASSWORD_HASH = hash_password("constant-time-dummy-password")

logger = get_logger(__name__)

if TYPE_CHECKING:
    from app.event_bus import EventBus


async def get_event_bus() -> "EventBus":
    """Thin alias so tests can patch app.modules.auth.service.get_event_bus."""
    from app.dependencies import get_event_bus as _get
    return await _get()



async def _get_active_user(email: str, db: AsyncSession) -> tuple[User, Tenant | None]:
    """Carga el usuario por email (con Tenant en un solo SELECT) y verifica que esta activo.

    Returns (user, tenant). Tenant is None for superadmins.
    """
    stmt = (
        select(User, Tenant)
        .outerjoin(Tenant, User.tenant_id == Tenant.id)
        .where(User.email == email)
    )
    row = await db.execute(stmt)
    result = row.one_or_none()
    if not result:
        raise AuthError(
            status_code=401,
            detail="Credenciales incorrectas",
        )
    user, tenant = result
    if not user.is_active:
        raise AuthError(
            status_code=401,
            detail="Credenciales incorrectas",
        )
    return user, tenant


async def _get_active_user_by_id(user_id: UUID, db: AsyncSession) -> tuple[User, Tenant | None]:
    """Carga usuario por id (con Tenant en un solo SELECT) y verifica que esta activo.

    Returns (user, tenant). Tenant is None for superadmins.
    """
    stmt = (
        select(User, Tenant)
        .outerjoin(Tenant, User.tenant_id == Tenant.id)
        .where(User.id == user_id)
    )
    row = await db.execute(stmt)
    result = row.one_or_none()
    if not result:
        raise AuthError(
            status_code=401,
            detail="Usuario inactivo.",
        )
    user, tenant = result
    if not user.is_active:
        raise AuthError(
            status_code=401,
            detail="Usuario inactivo.",
        )
    return user, tenant


async def _check_tenant_active(user: User, tenant: Tenant | None) -> None:
    """Verifica que el tenant del usuario esta activo.

    Uses the pre-loaded tenant from the JOIN in _get_active_user /
    _get_active_user_by_id — no extra SELECT needed.
    """
    if user.is_superadmin:
        return

    if not tenant or not tenant.is_active:
        raise AuthError(
            status_code=401,
            detail="Credenciales incorrectas",
        )


# PostgreSQL advisory lock SQL — serializes session-cap checks per user.
# Uses pg_advisory_xact_lock so the lock is held for the transaction duration
# and released automatically on commit or rollback.
_ADVISORY_LOCK_SQL = text(
    "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:user_id AS text), 0))"
)

# Set a transaction-local lock_timeout so pg_advisory_xact_lock cannot block
# indefinitely. set_config(..., true) makes it LOCAL (transaction-scoped),
# mirroring the pattern used by set_tenant_context.
_LOCK_TIMEOUT_SQL = text(
    "SELECT set_config('lock_timeout', :timeout_ms, true)"
)

# 2-second timeout for advisory lock acquisition.
_ADVISORY_LOCK_TIMEOUT_MS = "2000"

# SQLSTATE code for lock_not_available (raised when lock_timeout expires).
_LOCK_TIMEOUT_SQLSTATE = "55P03"


def _is_lock_timeout_error(exc: DBAPIError) -> bool:
    """Detect whether *exc* is a lock-timeout error (SQLSTATE 55P03).

    SQLAlchemy wraps the underlying DBAPI exception.  For most dialects
    a lock timeout surfaces as ``OperationalError`` (a ``DBAPIError``
    subclass), but with asyncpg the driver maps
    ``asyncpg.LockNotAvailableError`` through the generic DBAPI ``Error``
    which SQLAlchemy wraps as a plain ``DBAPIError`` — **not**
    ``OperationalError``.  We therefore accept the full ``DBAPIError``
    hierarchy and inspect ``orig`` for the SQLSTATE.

    Detection layers (dialect-agnostic):

    * **asyncpg** — ``orig`` is an ``asyncpg.LockNotAvailableError`` with
      ``.sqlstate == '55P03'``.
    * **psycopg (3) / psycopg2** — ``orig`` carries ``.pgcode == '55P03'``.
    * Other dialects may expose ``.code`` or only the SQLSTATE in the
      string representation of ``orig``.
    """
    orig = exc.orig
    if orig is not None:
        # 1. Direct isinstance against asyncpg (most precise when available).
        try:
            import asyncpg

            if isinstance(orig, asyncpg.LockNotAvailableError):
                return True
        except ImportError:
            pass

        # 2. SQLSTATE / pgcode attributes on the DBAPI exception.
        for attr in ("sqlstate", "pgcode", "code"):
            if getattr(orig, attr, None) == _LOCK_TIMEOUT_SQLSTATE:
                return True

        # 3. String fallback on orig — some drivers embed the SQLSTATE.
        if _LOCK_TIMEOUT_SQLSTATE in str(orig):
            return True

    return False


async def _acquire_session_cap_lock(user_id: UUID, db: AsyncSession) -> None:
    """Acquire a transaction-scoped advisory lock for session-cap serialization.

    Must be called inside an active transaction (db.in_transaction() == True).
    Sets a 2-second lock_timeout before acquiring the lock so that contention
    raises a controlled error instead of blocking indefinitely.

    Raises ServiceUnavailableError if the lock cannot be acquired within the
    timeout (PostgreSQL raises lock_not_available / SQLSTATE 55P03).
    """
    if not db.in_transaction():
        raise RuntimeError(
            "_acquire_session_cap_lock requires an active transaction"
        )
    # Set transaction-local lock_timeout so the advisory lock cannot hang.
    await db.execute(_LOCK_TIMEOUT_SQL, {"timeout_ms": _ADVISORY_LOCK_TIMEOUT_MS})
    try:
        await db.execute(_ADVISORY_LOCK_SQL, {"user_id": str(user_id)})
    except DBAPIError as exc:
        if _is_lock_timeout_error(exc):
            METRIC_COORDINATION_FAILURE.labels(
                flow=_FLOW_ID_AUTH_POST_CREDENTIAL_SESSION_LOCK
            ).inc()
            logger.warning(
                "session_cap_lock_timeout",
                user_id=str(user_id),
                timeout_ms=_ADVISORY_LOCK_TIMEOUT_MS,
            )
            raise ServiceUnavailableError(
                detail="Servicio temporalmente ocupado, intenta de nuevo."
            ) from exc
        # Not a lock timeout — re-raise the original DBAPIError unchanged.
        raise


async def _create_refresh_token(
    user_id: UUID,
    db: AsyncSession,
    created_from_ip: str | None = None,
    *,
    rotated_from: RefreshToken | None = None,
    max_sessions: int = MAX_ACTIVE_SESSIONS,
) -> str:
    """Genera un refresh token seguro, lo hashea y guarda en BD.

    ``rotated_from`` linkea el token nuevo con el que reemplaza: el nuevo hereda
    la familia de reuse detection y el anterior registra la rotacion de forma
    explicita (``rotated_to_id``), para que la deteccion de reuso no tenga que
    adivinar por que se revoco una fila.
    """
    await _acquire_session_cap_lock(user_id, db)
    active_count = await db.scalar(
        select(func.count()).select_from(RefreshToken)
        .where(RefreshToken.user_id == user_id)
        .where(RefreshToken.revoked_at.is_(None))
        .where(RefreshToken.expires_at > datetime.now(timezone.utc))
    ) or 0
    
    if active_count >= max_sessions:
        oldest = await db.scalar(
            select(RefreshToken)
            .where(RefreshToken.user_id == user_id)
            .where(RefreshToken.revoked_at.is_(None))
            .order_by(RefreshToken.created_at.asc())
            .limit(1)
        )
        if oldest:
            oldest.revoked_at = datetime.now(timezone.utc)
    
    raw_token = secrets.token_urlsafe(64)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    record = RefreshToken(
        id=uuid4(),
        user_id=user_id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
        created_from_ip=created_from_ip,
        family_id=rotated_from.family_id if rotated_from is not None else uuid4(),
    )

    db.add(record)
    if rotated_from is not None:
        # Flush the successor before linking it: the FK is a plain column with
        # no ORM relationship, so the unit of work would otherwise emit the
        # UPDATE of ``rotated_from`` before the INSERT of ``record`` and
        # violate ``fk_refresh_tokens_rotated_to_id``.
        await db.flush()
        rotated_from.rotated_to_id = record.id
    
    return raw_token


async def _find_rotated_refresh_token(
    token_hash: str,
    db: AsyncSession,
) -> RefreshToken | None:
    """Busca una fila ya rotada para *token_hash* (posible reuso).

    Se llama tras adquirir el advisory lock por usuario, por lo que observa
    la rotacion anterior ya confirmada. Solo matchea filas con marca explicita
    de rotacion; logout y otras revocaciones no constituyen reuso. Un
    predecesor ya expirado tampoco es reuso (S3): su expiracion se evalua con
    la misma condicion que la busqueda activa, antes de revocar nada.
    """
    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .where(RefreshToken.revoked_at.is_not(None))
        .where(RefreshToken.rotated_to_id.is_not(None))
        .where(RefreshToken.expires_at > datetime.now(timezone.utc))
        .with_for_update()
    )
    return await db.scalar(stmt)


async def _revoke_reused_token_family(
    record: RefreshToken,
    db: AsyncSession,
    redis: Redis,
) -> None:
    """Revoca la familia del token reusado y los access tokens del usuario.

    La respuesta de este camino es un 401, asi que la transaccion del request
    se revertiria: el ``commit`` deja la revocacion persistida antes de
    rechazar. La denylist de access tokens es best-effort: si Redis falla, el
    refresh de la familia ya quedo revocado y el cliente igual recibe 401.

    Los JTIs previos se capturan MIENTRAS el advisory lock por usuario sigue
    retenido (antes del commit que lo libera): un login o rotacion concurrente
    posterior al commit trackea su propio JTI con la version de credenciales
    nueva, y NO debe ser denegado ni des-trackeado por esta limpieza. Por eso
    nunca se borra el set entero ``active_jtis`` en el replay.
    """
    logger.warning(
        "refresh_token_reuse_detected",
        user_id=str(record.user_id),
        family_id=str(record.family_id),
    )
    user_id = str(record.user_id)
    try:
        prior_jtis = await get_active_jtis(user_id, redis)
    except (RedisError, RedisOutageError) as exc:
        prior_jtis = []
        logger.warning(
            "refresh_reuse_jti_snapshot_failed",
            user_id=user_id,
            reason=exc.__class__.__name__,
        )
    await db.execute(
        update(User)
        .where(User.id == record.user_id)
        .values(credential_version=User.credential_version + 1)
    )
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == record.family_id)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()

    try:
        await revoke_captured_user_access_tokens(
            user_id=user_id,
            jtis=prior_jtis,
            redis=redis,
            ttl_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        )
    except (RedisError, RedisOutageError) as exc:
        logger.warning(
            "refresh_reuse_access_token_revoke_failed",
            user_id=user_id,
            reason=exc.__class__.__name__,
        )


async def _revoke_all_user_tokens(
    user_id: UUID,
    db: AsyncSession,
) -> None:
    """Revoca todos los refresh tokens activos del usuario en una sola query"""
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )


async def _revoke_all_user_tokens_for_tenant(
    tenant_id: UUID,
    db: AsyncSession,
) -> None:
    """Revoca todos los refresh tokens activos de un tenant en una sola query"""
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id.in_(
            select(User.id).where(User.tenant_id == tenant_id)
        ))
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )


def _session_cap_for(user: User) -> int:
    """Active refresh tokens a user may hold before the oldest is revoked.

    The public demo viewer is shared by every visitor, so it gets its own cap:
    with the default one the sixth visitor would revoke the first one's session.
    Refresh rotation uses the same cap; otherwise each rotation would evict
    another visitor once the account holds more than the default.
    """
    if (
        settings.PUBLIC_DEMO_ENABLED
        and not user.is_superadmin
        and user.role == "viewer"
        and user.email.strip().lower() == settings.PUBLIC_DEMO_EMAIL
    ):
        return settings.PUBLIC_DEMO_MAX_SESSIONS
    return MAX_ACTIVE_SESSIONS


async def _issue_session_for_user(
    *,
    user: User,
    db: AsyncSession,
    redis: Redis,
    request_ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[TokenResponse, str]:
    """Issue access + refresh tokens, enforce session cap, and publish login event."""
    await _acquire_session_cap_lock(user.id, db)
    await db.refresh(user)
    user.last_login_at = datetime.now(timezone.utc)

    access_token, jti = create_access_token(
        user_id=str(user.id),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
        role=user.role,
        is_superadmin=user.is_superadmin,
        credential_version=user.credential_version,
    )
    await track_jti(str(user.id), jti, redis)
    refresh_token = await _create_refresh_token(
        user.id,
        db,
        created_from_ip=request_ip,
        max_sessions=_session_cap_for(user),
    )

    # Sanitize User-Agent before publishing (REQ-140-R08)
    safe_user_agent = sanitize_user_agent(user_agent)

    # Publish login event (non-blocking on failure)
    try:
        event_bus = await get_event_bus()
        event: AuthSuperadminLoginEvent | AuthLoginEvent
        if user.is_superadmin:
            event = AuthSuperadminLoginEvent(
                event_id=uuid4(),
                user_id=str(user.id),
                email_hash=hash_email(user.email),
                ip_prefix=mask_ip(request_ip),
                user_agent=safe_user_agent,
            )
        else:
            event = AuthLoginEvent(
                event_id=uuid4(),
                tenant_id=user.tenant_id,
                user_id=str(user.id),
                email_hash=hash_email(user.email),
                ip_prefix=mask_ip(request_ip),
                user_agent=safe_user_agent,
            )
        try:
            await event_bus.publish(event, flow=_FLOW_ID_AUTH_LOGIN_EVENT_PUBLISH)
        except RedisOutageError:
            METRIC_RETRY.labels(flow=_FLOW_ID_AUTH_LOGIN_EVENT_PUBLISH).inc()
            await event_bus.publish(event, flow=_FLOW_ID_AUTH_LOGIN_EVENT_PUBLISH)
    except RedisOutageError:
        logger.warning("event_publish_failed", event_type="auth.login", reason="redis_error")
    except RedisError:
        logger.warning("event_publish_failed", event_type="auth.login", reason="redis_error")
    except Exception:
        logger.critical("event_publish_programming_error", event_type="auth.login")

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    ), refresh_token


async def login(
    email: str,
    password: str,
    db: AsyncSession,
    redis: Redis,
    request_ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[TokenResponse, str]:
    """Autentica al usuario y delvuelve el access token + refresh token"""
    if not await check_redis_healthy(redis):
        raise ServiceUnavailableError()
    # Bootstrap RLS context: at login time we don't know the tenant yet, so we
    # temporarily elevate to superadmin to allow the email-based user lookup.
    # Mirrors the same pattern in app.dependencies.get_current_user.
    # The SET LOCAL is transaction-scoped and is reset on commit/rollback,
    # so it cannot leak across requests.
    await set_tenant_context(db, tenant_id=None, is_superadmin=True)

    try:
        user, tenant = await _get_active_user(email, db)
        password_hash = user.hashed_password
    except AuthError:
        user = None
        tenant = None
        password_hash = _DUMMY_PASSWORD_HASH

    password_ok = await verify_password_async(password, password_hash)

    if user is None:
        raise AuthError(
            status_code=401,
            detail="Credenciales incorrectas",
            record_email=False,
        )

    if not password_ok:
        raise AuthError(
            status_code=401,
            detail="Credenciales incorrectas",
        )

    await _check_tenant_active(user, tenant)

    return await _issue_session_for_user(
        user=user,
        db=db,
        redis=redis,
        request_ip=request_ip,
        user_agent=user_agent,
    )


async def demo_login(
    *,
    email: str,
    db: AsyncSession,
    redis: Redis,
    request_ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[TokenResponse, str]:
    """Sign in to the configured read-only viewer demo account."""
    if not await check_redis_healthy(redis):
        raise ServiceUnavailableError()

    await set_tenant_context(db, tenant_id=None, is_superadmin=True)

    try:
        user, tenant = await _get_active_user(email.strip().lower(), db)
    except AuthError as exc:
        raise AuthError(
            status_code=404,
            detail="Cuenta de demo no disponible",
        ) from exc

    if user.is_superadmin or user.role != "viewer" or user.tenant_id is None:
        logger.warning(
            "demo_login_rejected_non_viewer",
            user_id=str(user.id),
            role=user.role,
            is_superadmin=user.is_superadmin,
        )
        raise AuthError(
            status_code=403,
            detail="La cuenta de demo debe ser un usuario viewer activo",
        )

    await _check_tenant_active(user, tenant)

    return await _issue_session_for_user(
        user=user,
        db=db,
        redis=redis,
        request_ip=request_ip,
        user_agent=user_agent,
    )


async def refresh_tokens(
    refresh_token: str,
    db: AsyncSession,
    redis: Redis,
    request_ip: str | None = None,
    old_jti: str | None = None,
) -> tuple[TokenResponse, str]:
    """Invalida el anterior y genera uno nuevo"""
    if not await check_redis_healthy(redis):
        raise ServiceUnavailableError()
    # Bootstrap RLS context: refresh tokens are looked up by token_hash, not by
    # tenant, so we temporarily elevate to superadmin to allow the lookup.
    # Mirrors the login() pattern in this module and get_current_user in
    # app.dependencies. The SET LOCAL is transaction-scoped.
    await set_tenant_context(db, tenant_id=None, is_superadmin=True)
    token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()
    async def _rotate_refresh_token() -> tuple[User, str]:
        user_id = await db.scalar(
            select(RefreshToken.user_id).where(RefreshToken.token_hash == token_hash)
        )
        if user_id is not None:
            await _acquire_session_cap_lock(user_id, db)
        stmt = (
            select(RefreshToken)
            .where(RefreshToken.token_hash == token_hash)
            .where(RefreshToken.revoked_at.is_(None))
            .where(RefreshToken.expires_at > datetime.now(timezone.utc))
            .with_for_update()
        )
        record = await db.scalar(stmt)
        if not record:
            # Defensive branch (S2): si el token ya fue rotado, se esta
            # re-presentando. Se revoca la familia y los access tokens activos
            # del usuario antes de rechazar. Un token desconocido o expirado no
            # matchea esta busqueda y no revoca nada (S3).
            reused = await _find_rotated_refresh_token(token_hash, db)
            if reused is not None:
                await _revoke_reused_token_family(reused, db, redis)
            raise AuthError(
                status_code=401,
                detail="Refresh token invalido o expirado",
            )
        if record.revoked_at is not None:
            raise AuthError(
                status_code=401,
                detail="Refresh token invalido o expirado",
            )

        user, tenant = await _get_active_user_by_id(record.user_id, db)
        await _check_tenant_active(user, tenant)

        record.revoked_at = datetime.now(timezone.utc)
        new_refresh_token = await _create_refresh_token(
            user.id,
            db,
            created_from_ip=request_ip,
            rotated_from=record,
            max_sessions=_session_cap_for(user),
        )
        return user, new_refresh_token

    if db.in_transaction():
        user, new_refresh_token = await _rotate_refresh_token()
    else:
        async with db.begin():
            user, new_refresh_token = await _rotate_refresh_token()
    
    access_token, new_jti = create_access_token(
        user_id=str(user.id),
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
        role=user.role,
        is_superadmin=user.is_superadmin,
        credential_version=user.credential_version,
    )
    
    # Revocar el access token viejo si se proporcionó
    if old_jti:
        await revoke_access_token(
            jti=old_jti,
            ttl_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            redis=redis,
        )
        await untrack_jti(str(user.id), old_jti, redis)
    
    await track_jti(str(user.id), new_jti, redis)
    
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    ), new_refresh_token


async def logout(
    jti: str,
    refresh_token: str,
    user_id: str,
    db: AsyncSession,
    redis: Redis,
) -> None:
    """Revoca el acces token y el refresh token"""
    if not await check_redis_healthy(redis):
        raise ServiceUnavailableError()
    await revoke_access_token(
        jti=jti,
        ttl_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        redis=redis,
    )
    await untrack_jti(user_id, jti, redis)
    
    token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()
    record = await db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .where(RefreshToken.revoked_at.is_(None))
    )
    if record:
        record.revoked_at = datetime.now(timezone.utc)


async def change_password(
    user_id: UUID,
    current_password: str,
    new_password: str,
    current_jti: str,
    db: AsyncSession,
    redis: Redis,
) -> None:
    """Change the password and revoke all active sessions.

    Contract: DB rolls back; Redis partial denylist retained; active_jtis kept;
    retry is idempotent and safe.
    """
    if not await check_redis_healthy(redis):
        raise ServiceUnavailableError()
    user, _tenant = await _get_active_user_by_id(user_id, db)
    if not await verify_password_async(current_password, user.hashed_password):
        raise AuthError(
            status_code=400,
            detail="La contraseña actual es incorrecta.",
        )
    
    validate_password_length(new_password)
    user.hashed_password = await hash_password_async(new_password)
    
    await _revoke_all_user_tokens(user_id, db)
    
    await revoke_all_user_access_tokens(
        user_id=str(user_id),
        redis=redis,
        ttl_seconds=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        flow_id=_FLOW_ID_AUTH_CHANGE_PASSWORD_REVOKE,
    )
