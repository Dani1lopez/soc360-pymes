"""Single-use invitation token generation and atomic redemption (F06)."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.sharing.models import RelationshipInvitation

INVITATION_TTL = timedelta(days=7)
_TOKEN_BYTES = 16  # 128 bits of CSPRNG entropy


class InvitationError(ValueError):
    """Raised when an invitation token is invalid, expired, used, or self-redeemed."""


def generate_invitation_token() -> tuple[str, str]:
    """Return ``(raw_token, sha256_hex)`` using 128-bit CSPRNG entropy."""
    raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
    return raw_token, hash_invitation_token(raw_token)


def hash_invitation_token(raw_token: str) -> str:
    """Return lowercase SHA-256 hex digest of a raw invitation token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


async def create_invitation_record(
    db: AsyncSession,
    *,
    created_by_tenant_id: UUID,
    direction: str,
) -> tuple[RelationshipInvitation, str]:
    """Persist a new single-use invitation and return ``(record, raw_token)``."""
    raw_token, token_hash = generate_invitation_token()
    now = datetime.now(UTC)
    invitation = RelationshipInvitation(
        created_by_tenant_id=created_by_tenant_id,
        direction=direction,
        token_hash=token_hash,
        expires_at=now + INVITATION_TTL,
    )
    db.add(invitation)
    await db.flush()
    return invitation, raw_token


async def redeem_invitation_token(
    db: AsyncSession,
    *,
    raw_token: str,
    accepting_tenant_id: UUID,
) -> tuple[UUID, UUID, str]:
    """Atomically redeem a single-use invitation token in a controlled context.

    Temporarily scopes the active session to superadmin ONLY to match
    ``token_hash`` (since the accepting tenant cannot know ``created_by_tenant_id``
    beforehand under RLS), and always restores ``accepting_tenant_id`` context
    in ``finally`` before returning.
    Returns ``(invitation_id, created_by_tenant_id, direction)``.
    """
    token_hash = hash_invitation_token(raw_token)
    now = datetime.now(UTC)

    await set_tenant_context(db, None, is_superadmin=True)
    try:
        existing = (
            await db.execute(
                select(RelationshipInvitation).where(
                    RelationshipInvitation.token_hash == token_hash
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            raise InvitationError("Invalid or expired invitation")
        if existing.created_by_tenant_id == accepting_tenant_id:
            raise InvitationError("Cannot accept your own invitation")

        stmt = (
            update(RelationshipInvitation)
            .where(
                and_(
                    RelationshipInvitation.id == existing.id,
                    RelationshipInvitation.used_at.is_(None),
                    RelationshipInvitation.expires_at > now,
                )
            )
            .values(used_at=now, used_by_tenant_id=accepting_tenant_id)
            .returning(
                RelationshipInvitation.id,
                RelationshipInvitation.created_by_tenant_id,
                RelationshipInvitation.direction,
            )
        )
        row = (await db.execute(stmt)).first()
        if row is None:
            raise InvitationError("Invalid or expired invitation")
        return row.id, row.created_by_tenant_id, row.direction
    finally:
        await set_tenant_context(db, accepting_tenant_id, is_superadmin=False)
