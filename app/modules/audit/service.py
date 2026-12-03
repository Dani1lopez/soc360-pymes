from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import (
    _TENANT_CONTEXT_KEY,
    get_session_with_tenant,
    set_tenant_context,
)
from app.modules.audit.models import AUDIT_ACTOR_TYPES, AuditEvent

MAX_METADATA_BYTES = 4096
_ACTION_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
_FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "password",
        "passwd",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "api_key",
        "iban",
        "email",
    }
)


@dataclass(frozen=True, slots=True)
class AuditActor:
    actor_type: Literal["user", "system", "share_grantee", "provider"]
    user_id: UUID | None = None
    tenant_id: UUID | None = None


def _hmac_key(purpose: str) -> bytes:
    return f"soc360:audit:{purpose}:{settings.SECRET_KEY}".encode("utf-8")


def hash_ip(ip: str | None) -> str | None:
    """Return HMAC-SHA256 hex digest of an IP address, or None if absent."""
    if ip is None:
        return None
    normalized = ip.strip()
    if not normalized:
        return None
    return hmac.new(
        _hmac_key("ip"), normalized.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def hash_audit_value(value: str, *, purpose: str = "email") -> str:
    """Return HMAC-SHA256 hex digest of a normalized identifier (e.g. email)."""
    normalized = value.strip().lower()
    return hmac.new(
        _hmac_key(purpose), normalized.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _check_forbidden_keys(obj: Any) -> None:
    if isinstance(obj, dict):
        for key, val in obj.items():
            if str(key).lower() in _FORBIDDEN_METADATA_KEYS:
                raise ValueError(
                    f"Metadata key {key!r} is forbidden in audit_events (use hashed values only)"
                )
            _check_forbidden_keys(val)
    elif isinstance(obj, list):
        for item in obj:
            _check_forbidden_keys(item)


def validate_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    if metadata is None:
        return {}
    if not isinstance(metadata, dict):
        raise ValueError("Audit metadata must be a dictionary")
    _check_forbidden_keys(metadata)
    encoded = json.dumps(metadata, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    if len(encoded) > MAX_METADATA_BYTES:
        raise ValueError(
            f"Audit metadata exceeds maximum size of {MAX_METADATA_BYTES} bytes "
            f"(got {len(encoded)} bytes)"
        )
    return metadata


def validate_action(action: str) -> str:
    if not action or len(action) > 100 or not _ACTION_RE.match(action):
        raise ValueError(
            f"Audit action must follow 'domain.verb' lowercase format, got {action!r}"
        )
    return action


async def record_audit_event(
    session: AsyncSession,
    *,
    action: str,
    target_type: str,
    target_id: str | UUID | None,
    actor: AuditActor,
    metadata: dict[str, Any] | None = None,
    tenant_id: UUID | None = None,
    ip: str | None = None,
    flush: bool = True,
) -> AuditEvent:
    """Append an audit event inside the caller's active session/transaction.

    Does NOT commit: if the caller rolls back, the audit event rolls back too.
    """
    if actor.actor_type not in AUDIT_ACTOR_TYPES:
        raise ValueError(f"Unsupported actor_type: {actor.actor_type!r}")
    from app.dependencies.acting_tenant import get_current_acting_context

    acting_ctx = get_current_acting_context()
    effective_actor_type = actor.actor_type
    merged_metadata = dict(metadata) if metadata is not None else {}
    if acting_ctx is not None and actor.actor_type == "user":
        effective_actor_type = "provider"
        merged_metadata.setdefault(
            "provider_tenant_id", str(acting_ctx.provider_tenant_id)
        )
        merged_metadata.setdefault("delegation_id", str(acting_ctx.delegation_id))

    validated_action = validate_action(action)
    validated_metadata = validate_metadata(merged_metadata)
    if not target_type or len(target_type) > 64:
        raise ValueError("target_type must be a non-empty string up to 64 chars")

    resolved_tenant_id = tenant_id if tenant_id is not None else actor.tenant_id
    resolved_target_id = str(target_id) if target_id is not None else None

    event = AuditEvent(
        tenant_id=resolved_tenant_id,
        actor_user_id=actor.user_id,
        actor_type=effective_actor_type,
        action=validated_action,
        target_type=target_type,
        target_id=resolved_target_id,
        event_metadata=validated_metadata,
        ip_hash=hash_ip(ip),
    )
    session.add(event)
    if flush:
        await session.flush()
    return event


async def record_audit_event_isolated(
    *,
    action: str,
    target_type: str,
    target_id: str | UUID | None,
    actor: AuditActor,
    metadata: dict[str, Any] | None = None,
    tenant_id: UUID | None = None,
    ip: str | None = None,
) -> AuditEvent:
    """Persist an audit event in its own committed transaction.

    Use ONLY for failed actions (e.g. failed login) where the caller's main
    request raises an error and must not roll back the security audit record.
    """
    resolved_tenant_id = tenant_id if tenant_id is not None else actor.tenant_id
    is_superadmin_ctx = resolved_tenant_id is None
    async with get_session_with_tenant(
        resolved_tenant_id, is_superadmin=is_superadmin_ctx
    ) as isolated_session:
        return await record_audit_event(
            isolated_session,
            action=action,
            target_type=target_type,
            target_id=target_id,
            actor=actor,
            metadata=metadata,
            tenant_id=resolved_tenant_id,
            ip=ip,
        )


async def record_audit_event_on_auth_session(
    db: AsyncSession,
    *,
    action: str,
    target_type: str,
    target_id: str | UUID | None,
    actor: AuditActor,
    metadata: dict[str, Any] | None = None,
    tenant_id: UUID | None = None,
    ip: str | None = None,
) -> AuditEvent | None:
    """Persist an audit event on an auth router DB session in its own commit.

    Auth endpoints use ``get_db()`` (no tenant RLS context) and may raise
    ``HTTPException`` immediately after recording a failed login. Committing
    here guarantees the security event survives the error response while
    staying inside the test harness savepoint. Non-AsyncSession mocks in
    isolated unit tests are skipped safely.
    """
    if not isinstance(db, AsyncSession):
        return None
    resolved_tenant_id = tenant_id if tenant_id is not None else actor.tenant_id
    info = getattr(db, "info", None)
    had_ctx = isinstance(info, dict) and _TENANT_CONTEXT_KEY in info
    prev_ctx = info.get(_TENANT_CONTEXT_KEY) if isinstance(info, dict) else None
    try:
        await set_tenant_context(
            db, resolved_tenant_id, is_superadmin=(resolved_tenant_id is None)
        )
        event = await record_audit_event(
            db,
            action=action,
            target_type=target_type,
            target_id=target_id,
            actor=actor,
            metadata=metadata,
            tenant_id=resolved_tenant_id,
            ip=ip,
        )
        await db.commit()
        return event
    finally:
        if isinstance(info, dict):
            if had_ctx:
                info[_TENANT_CONTEXT_KEY] = prev_ctx
            else:
                info.pop(_TENANT_CONTEXT_KEY, None)


def encode_cursor(created_at: datetime, event_id: UUID) -> str:
    payload = f"{created_at.isoformat()}|{event_id}".encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        ts_str, id_str = raw.split("|", 1)
        return datetime.fromisoformat(ts_str), UUID(id_str)
    except Exception as exc:
        raise ValueError("Invalid pagination cursor") from exc


async def list_audit_events(
    session: AsyncSession,
    *,
    action: str | None = None,
    target_type: str | None = None,
    from_dt: datetime | None = None,
    to_dt: datetime | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[AuditEvent], str | None, bool]:
    """List audit events visible under current RLS context using keyset cursor pagination."""
    stmt = select(AuditEvent)
    if action is not None:
        stmt = stmt.where(AuditEvent.action == action)
    if target_type is not None:
        stmt = stmt.where(AuditEvent.target_type == target_type)
    if from_dt is not None:
        stmt = stmt.where(AuditEvent.created_at >= from_dt)
    if to_dt is not None:
        stmt = stmt.where(AuditEvent.created_at <= to_dt)
    if cursor is not None:
        cursor_ts, cursor_id = decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                AuditEvent.created_at < cursor_ts,
                and_(
                    AuditEvent.created_at == cursor_ts,
                    AuditEvent.id < cursor_id,
                ),
            )
        )

    stmt = stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(
        limit + 1
    )
    rows = list((await session.execute(stmt)).scalars().all())
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = (
        encode_cursor(items[-1].created_at, items[-1].id)
        if has_more and items
        else None
    )
    return items, next_cursor, has_more
