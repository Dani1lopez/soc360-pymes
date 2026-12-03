from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from jwt import InvalidTokenError
from redis.exceptions import RedisError

from app.core.client_ip import resolve_client_ip
from app.core.config import settings
from app.core.cookie_origin import require_trusted_cookie_origin
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.metrics import METRIC_OUTAGES, METRIC_PARTIAL_RATE_LIMIT
from app.core.outage import (
    _FLOW_ID_AUTH_CHANGE_PASSWORD_RATE_PRECHECK,
    _FLOW_ID_AUTH_CHANGE_PASSWORD_RATE_RECORD,
    _FLOW_ID_AUTH_LOGIN_RATE_PRECHECK,
    _FLOW_ID_AUTH_LOGIN_RATE_RECORD,
    _FLOW_ID_AUTH_LOGOUT_RATE_PRECHECK,
    _FLOW_ID_AUTH_LOGOUT_RATE_RECORD,
    _FLOW_ID_AUTH_REFRESH_RATE_PRECHECK,
    _FLOW_ID_AUTH_REFRESH_RATE_RECORD,
)
from app.core.rate_limit import RateLimiter, UserRateLimiter
from app.core.security import decode_access_token
from app.dependencies import DBDep, RedisDep, CurrentUserDep
from app.modules.audit.service import (
    AuditActor,
    hash_audit_value,
    record_audit_event_on_auth_session,
)
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    DemoStatusResponse,
    LoginRequest,
    TokenResponse,
)
from app.modules.auth import service

logger = get_logger(__name__)


def _record_partial_rate_limit(flow_id: str) -> None:
    METRIC_PARTIAL_RATE_LIMIT.labels(flow=flow_id).inc()


def _record_outage(flow_id: str) -> None:
    METRIC_OUTAGES.labels(flow=flow_id).inc()


REFRESH_COOKIE_NAME = "refresh_token"

router = APIRouter(prefix="/auth", tags=["auth"])


def _get_client_ip(request: Request) -> str:
    """Return the client IP, honouring X-Forwarded-For only from trusted proxies.

    A peer outside ``TRUSTED_PROXIES`` (or a spoofed header) can never pick the
    rate-limit bucket: the socket peer is used instead.
    """
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers.get("x-forwarded-for"))


def _too_many_attempts(retry_after: int | None) -> HTTPException:
    """Build the standard throttle response (429 + Retry-After)."""
    headers = None
    if retry_after is not None:
        headers = {"Retry-After": str(max(1, int(retry_after)))}
    return HTTPException(
        status_code=429,
        detail="Demasiados intentos. Intenta más tarde.",
        headers=headers,
    )


async def _get_rate_limiter(redis: RedisDep) -> RateLimiter:
    """Dependency: return a RateLimiter instance."""
    return RateLimiter(redis)


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.ENVIRONMENT != "development",
        samesite="strict",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
    )


async def _record_login_failed_audit(
    db: DBDep,
    *,
    email: str,
    ip: str,
    status_code: int,
    reason: str | None = None,
) -> None:
    metadata: dict[str, object] = {
        "email_hash": hash_audit_value(email, purpose="email"),
        "status_code": status_code,
    }
    if reason is not None:
        metadata["reason"] = reason
    try:
        await record_audit_event_on_auth_session(
            db,
            action="auth.login_failed",
            target_type="auth",
            target_id=None,
            actor=AuditActor(actor_type="system"),
            metadata=metadata,
            tenant_id=None,
            ip=ip,
        )
    except Exception:
        logger.warning("login_failed_audit_error", reason=reason, ip=ip)


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DBDep,
    redis: RedisDep,
    rate_limiter: RateLimiter = Depends(_get_rate_limiter),
) -> TokenResponse:
    ip = _get_client_ip(request)

    # Check rate limit before attempting login
    # Returns 401 (not 429) to maintain enumeration resistance —
    # attacker can't distinguish between wrong password, unknown user, and rate limit.
    # Fail-closed: if Redis is down, raise generic 401 and do NOT proceed to service.login.
    if settings.RATE_LIMIT_ENABLED:
        try:
            status = await rate_limiter.check(ip, body.email)
            if status.is_locked:
                logger.warning("login_rate_limited", ip=ip, email=body.email[:3] + "***")
                await _record_login_failed_audit(
                    db,
                    email=body.email,
                    ip=ip,
                    status_code=401,
                    reason="rate_limited",
                )
                raise HTTPException(
                    status_code=401,
                    detail="Credenciales incorrectas",
                )
        except HTTPException:
            raise
        except RedisError:
            _record_outage(_FLOW_ID_AUTH_LOGIN_RATE_PRECHECK)
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)
            await _record_login_failed_audit(
                db,
                email=body.email,
                ip=ip,
                status_code=401,
                reason="rate_limit_unavailable",
            )
            raise HTTPException(
                status_code=401,
                detail="Credenciales incorrectas",
            )
        except Exception:
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)

    try:
        user_agent = request.headers.get("user-agent")
        token_response, refresh_token = await service.login(
            email=body.email,
            password=body.password,
            request_ip=ip,
            user_agent=user_agent,
            db=db,
            redis=redis,
        )
    except AppError as exc:
        if exc.status_code >= 500:
            raise
        # Record failure on auth error (wrong password, user not found, etc.)
        if settings.RATE_LIMIT_ENABLED:
            try:
                if getattr(exc, "record_email", True):
                    await rate_limiter.record_failure(ip, body.email)
                else:
                    await rate_limiter.record_failure(
                        ip, body.email, record_email=False
                    )
            except Exception:
                _record_partial_rate_limit(_FLOW_ID_AUTH_LOGIN_RATE_RECORD)
                logger.warning("rate_limit_record_failed", reason="redis_error", ip=ip)
        await _record_login_failed_audit(
            db,
            email=body.email,
            ip=ip,
            status_code=exc.status_code,
        )
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    # Success — reset failure counters
    if settings.RATE_LIMIT_ENABLED:
        try:
            await rate_limiter.record_success(ip, body.email)
        except Exception:
            _record_partial_rate_limit(_FLOW_ID_AUTH_LOGIN_RATE_RECORD)
            logger.warning("rate_limit_reset_failed", reason="redis_error", ip=ip)

    try:
        payload = decode_access_token(token_response.access_token)
    except InvalidTokenError:
        payload = {}
    login_uid = UUID(payload["sub"]) if payload.get("sub") else None
    login_tid = UUID(payload["tenant_id"]) if payload.get("tenant_id") else None
    await record_audit_event_on_auth_session(
        db,
        action="auth.login_succeeded",
        target_type="user",
        target_id=login_uid,
        actor=AuditActor(actor_type="user", user_id=login_uid, tenant_id=login_tid),
        metadata={"method": "password"},
        tenant_id=login_tid,
        ip=ip,
    )
    _set_refresh_cookie(response, refresh_token)
    return token_response


@router.get("/demo-status", response_model=DemoStatusResponse)
async def demo_status() -> DemoStatusResponse:
    """Return whether the public read-only demo login button is enabled."""
    return DemoStatusResponse(enabled=settings.PUBLIC_DEMO_ENABLED)


@router.post(
    "/demo-login",
    response_model=TokenResponse,
    # The response sets the refresh cookie: a sibling subdomain must not be able
    # to swap a signed-in user's session for the demo one (same check as refresh).
    dependencies=[Depends(require_trusted_cookie_origin)],
    responses={
        403: {"description": "Origen no permitido o la cuenta demo no es un viewer"},
        404: {"description": "Demo deshabilitada o cuenta demo inexistente"},
        429: {"description": "Demasiados accesos demo desde esta IP"},
    },
)
async def demo_login(
    request: Request,
    response: Response,
    db: DBDep,
    redis: RedisDep,
) -> TokenResponse:
    """Sign in as the configured read-only demo viewer without exposing credentials."""
    if not settings.PUBLIC_DEMO_ENABLED:
        raise HTTPException(status_code=404, detail="Acceso demo deshabilitado")

    ip = _get_client_ip(request)
    # A success-only endpoint has no failures to count, so the login lockout
    # (RateLimiter.check) would never trip here. Count every call instead, per
    # IP: each one creates a refresh token, a tracked jti and an audit row.
    # Fail-open on Redis errors like refresh; service.demo_login still refuses
    # to issue a session while Redis is unhealthy.
    if settings.RATE_LIMIT_ENABLED:
        try:
            rl = await UserRateLimiter(redis).check_and_increment(
                f"ip:{ip}",
                "demo_login",
                settings.PUBLIC_DEMO_LOGIN_REQUESTS,
                settings.PUBLIC_DEMO_LOGIN_WINDOW_SECONDS,
            )
        except RedisError:
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)
        else:
            if not rl.allowed:
                logger.warning("demo_login_rate_limited", ip=ip)
                raise _too_many_attempts(rl.retry_after)

    try:
        token_response, refresh_token = await service.demo_login(
            email=settings.PUBLIC_DEMO_EMAIL,
            db=db,
            redis=redis,
            request_ip=ip,
            user_agent=request.headers.get("user-agent"),
        )
    except AppError as exc:
        if exc.status_code >= 500:
            raise
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    try:
        payload = decode_access_token(token_response.access_token)
    except InvalidTokenError:
        payload = {}
    login_uid = UUID(payload["sub"]) if payload.get("sub") else None
    login_tid = UUID(payload["tenant_id"]) if payload.get("tenant_id") else None
    await record_audit_event_on_auth_session(
        db,
        action="auth.login_succeeded",
        target_type="user",
        target_id=login_uid,
        actor=AuditActor(actor_type="user", user_id=login_uid, tenant_id=login_tid),
        metadata={"method": "demo"},
        tenant_id=login_tid,
        ip=ip,
    )
    _set_refresh_cookie(response, refresh_token)
    return token_response


@router.post(
    "/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(require_trusted_cookie_origin)],
)
async def refresh(
    request: Request,
    response: Response,
    db: DBDep,
    redis: RedisDep,
    rate_limiter: RateLimiter = Depends(_get_rate_limiter),
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
) -> TokenResponse:
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh token ausente")

    ip = _get_client_ip(request)

    # Check rate limit by IP only (no email available in refresh requests)
    # Fail-open: if Redis is down, skip rate limiting.
    if settings.RATE_LIMIT_ENABLED:
        try:
            status = await rate_limiter.check(ip, f"refresh:{ip}")
            if status.is_locked:
                logger.warning("refresh_rate_limited", ip=ip)
                raise _too_many_attempts(status.retry_after)
        except HTTPException:
            raise
        except RedisError:
            _record_outage(_FLOW_ID_AUTH_REFRESH_RATE_PRECHECK)
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)
        except Exception:
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)

    # Extraer JTI viejo del access token si existe (no es requerido)
    old_jti = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        try:
            token = auth_header[7:]
            payload = decode_access_token(token)
            old_jti = payload.get("jti")
        except InvalidTokenError as exc:
            logger.warning("refresh_old_token_decode_failed", reason=exc.__class__.__name__, ip=ip)

    try:
        token_response, new_refresh = await service.refresh_tokens(
            refresh_token=refresh_token,
            old_jti=old_jti,
            db=db,
            redis=redis,
            request_ip=ip,
        )
    except AppError as exc:
        if exc.status_code >= 500:
            raise
        # Record failure on refresh error
        if settings.RATE_LIMIT_ENABLED:
            try:
                await rate_limiter.record_failure(ip, f"refresh:{ip}")
            except Exception:
                _record_partial_rate_limit(_FLOW_ID_AUTH_REFRESH_RATE_RECORD)
                logger.warning("rate_limit_record_failed", reason="redis_error", ip=ip)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    # Success — reset failure counters
    if settings.RATE_LIMIT_ENABLED:
        try:
            await rate_limiter.record_success(ip, f"refresh:{ip}")
        except Exception:
            _record_partial_rate_limit(_FLOW_ID_AUTH_REFRESH_RATE_RECORD)
            logger.warning("rate_limit_reset_failed", reason="redis_error", ip=ip)

    _set_refresh_cookie(response, new_refresh)
    return token_response


@router.post(
    "/logout",
    status_code=200,
    dependencies=[Depends(require_trusted_cookie_origin)],
)
async def logout(
    request: Request,
    response: Response,
    db: DBDep,
    redis: RedisDep,
    current_user: CurrentUserDep,
    rate_limiter: RateLimiter = Depends(_get_rate_limiter),
    refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
) -> dict:
    ip = _get_client_ip(request)

    # Check rate limit — fail-open if Redis is down
    if settings.RATE_LIMIT_ENABLED:
        try:
            status = await rate_limiter.check(ip, f"logout:{current_user.id}")
            if status.is_locked:
                logger.warning("logout_rate_limited", ip=ip, user_id=str(current_user.id))
                raise _too_many_attempts(status.retry_after)
        except HTTPException:
            raise
        except RedisError:
            _record_outage(_FLOW_ID_AUTH_LOGOUT_RATE_PRECHECK)
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)
        except Exception:
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)

    try:
        await service.logout(
            jti=current_user.current_jti,  # type: ignore[attr-defined]
            # Si no hay cookie, solo revocamos el access token (jti)
            refresh_token=refresh_token or "",
            user_id=str(current_user.id),
            db=db,
            redis=redis,
        )
    except AppError as exc:
        if exc.status_code >= 500:
            raise
        if settings.RATE_LIMIT_ENABLED:
            try:
                await rate_limiter.record_failure(ip, f"logout:{current_user.id}")
            except Exception:
                _record_partial_rate_limit(_FLOW_ID_AUTH_LOGOUT_RATE_RECORD)
                logger.warning("rate_limit_record_failed", reason="redis_error", ip=ip)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    await record_audit_event_on_auth_session(
        db,
        action="auth.logout",
        target_type="user",
        target_id=current_user.id,
        actor=AuditActor(
            actor_type="user",
            user_id=current_user.id,
            tenant_id=current_user.tenant_id,
        ),
        metadata={},
        tenant_id=current_user.tenant_id,
        ip=ip,
    )
    _clear_refresh_cookie(response)
    return {"detail": "Sesion cerrada correctamente"}


@router.post("/change-password", status_code=200)
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    db: DBDep,
    redis: RedisDep,
    current_user: CurrentUserDep,
    rate_limiter: RateLimiter = Depends(_get_rate_limiter),
) -> dict:
    ip = _get_client_ip(request)

    # Check rate limit — fail-open if Redis is down
    if settings.RATE_LIMIT_ENABLED:
        try:
            status = await rate_limiter.check(ip, f"change-password:{current_user.id}")
            if status.is_locked:
                logger.warning("change_password_rate_limited", ip=ip, user_id=str(current_user.id))
                raise _too_many_attempts(status.retry_after)
        except HTTPException:
            raise
        except RedisError:
            _record_outage(_FLOW_ID_AUTH_CHANGE_PASSWORD_RATE_PRECHECK)
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)
        except Exception:
            logger.warning("rate_limit_check_failed", reason="redis_error", ip=ip)

    try:
        await service.change_password(
            user_id=current_user.id,
            current_password=body.current_password,
            new_password=body.new_password,
            current_jti=current_user.current_jti, # type: ignore[attr-defined]
            db=db,
            redis=redis,
        )
    except AppError as exc:
        if exc.status_code >= 500:
            raise
        if settings.RATE_LIMIT_ENABLED:
            try:
                await rate_limiter.record_failure(ip, f"change-password:{current_user.id}")
            except Exception:
                _record_partial_rate_limit(_FLOW_ID_AUTH_CHANGE_PASSWORD_RATE_RECORD)
                logger.warning("rate_limit_record_failed", reason="redis_error", ip=ip)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    _clear_refresh_cookie(response)
    return {"detail": "Contraseña actualizada. Inicia sesion de nuevo"}
