"""Unit tests for the audit service validation and HMAC helpers (F01 T3)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import get_args
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from app.modules.audit.models import AUDIT_ACTOR_TYPES, AuditActorType
from app.modules.audit.schemas import AuditEventResponse
from app.modules.audit.service import (
    MAX_METADATA_BYTES,
    AuditActor,
    hash_audit_value,
    hash_ip,
    record_audit_event,
)


def test_hash_ip_returns_hmac_hex_never_raw_ip() -> None:
    raw_ip = "203.0.113.42"
    digest = hash_ip(raw_ip)
    assert digest is not None
    assert len(digest) == 64
    assert raw_ip not in digest
    assert digest == hash_ip("203.0.113.42")
    assert digest != hash_ip("203.0.113.43")
    assert hash_ip(None) is None
    assert hash_ip("   ") is None


def test_hash_audit_value_normalizes_and_hashes() -> None:
    h1 = hash_audit_value("User@Example.COM ", purpose="email")
    h2 = hash_audit_value("user@example.com", purpose="email")
    assert h1 == h2
    assert len(h1) == 64
    assert "example.com" not in h1


async def test_record_audit_event_rejects_metadata_over_4kb() -> None:
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()

    oversized = {"blob": "x" * (MAX_METADATA_BYTES + 1)}
    actor = AuditActor(actor_type="user", user_id=UUID("11111111-1111-1111-1111-111111111111"))

    with pytest.raises(ValueError, match="4096"):
        await record_audit_event(
            session,
            action="scan.created",
            target_type="scan",
            target_id="scan-1",
            actor=actor,
            metadata=oversized,
            tenant_id=UUID("11111111-1111-1111-1111-111111111111"),
        )
    session.add.assert_not_called()


@pytest.mark.parametrize("bad_action", ["invalid", "NoDot", "UPPER.case", "a.b.c", ""])
async def test_record_audit_event_rejects_invalid_action_format(bad_action: str) -> None:
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    actor = AuditActor(actor_type="system")

    with pytest.raises(ValueError, match="domain.verb"):
        await record_audit_event(
            session,
            action=bad_action,
            target_type="auth",
            target_id=None,
            actor=actor,
            metadata={},
        )
    session.add.assert_not_called()


@pytest.mark.parametrize("forbidden_key", ["password", "token", "access_token", "iban", "email"])
async def test_record_audit_event_rejects_sensitive_plaintext_keys(
    forbidden_key: str,
) -> None:
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    actor = AuditActor(actor_type="system")

    with pytest.raises(ValueError, match="forbidden"):
        await record_audit_event(
            session,
            action="auth.login_failed",
            target_type="auth",
            target_id=None,
            actor=actor,
            metadata={forbidden_key: "secret-value"},
        )
    session.add.assert_not_called()


async def test_record_audit_event_stores_only_hashed_ip() -> None:
    session = MagicMock()
    added: list[object] = []
    session.add = MagicMock(side_effect=added.append)
    session.flush = AsyncMock()

    actor = AuditActor(actor_type="user", user_id=UUID("11111111-1111-1111-1111-111111111111"))
    event = await record_audit_event(
        session,
        action="auth.login_succeeded",
        target_type="user",
        target_id="11111111-1111-1111-1111-111111111111",
        actor=actor,
        metadata={"method": "password"},
        tenant_id=UUID("11111111-1111-1111-1111-111111111111"),
        ip="198.51.100.7",
    )

    assert len(added) == 1
    assert event.ip_hash == hash_ip("198.51.100.7")
    assert event.ip_hash is not None
    assert "198.51.100.7" not in event.ip_hash
    session.flush.assert_awaited_once()


def test_audit_actor_type_literal_matches_model_tuple() -> None:
    assert get_args(AuditActorType) == AUDIT_ACTOR_TYPES


@pytest.mark.parametrize("actor_type", AUDIT_ACTOR_TYPES)
def test_audit_event_response_validates_every_actor_type(actor_type: str) -> None:
    payload = {
        "id": uuid4(),
        "tenant_id": uuid4(),
        "actor_user_id": uuid4() if actor_type in ("user", "provider") else None,
        "actor_type": actor_type,
        "action": "scan.created",
        "target_type": "scan",
        "target_id": "scan-1",
        "event_metadata": {},
        "ip_hash": None,
        "created_at": datetime.now(timezone.utc),
    }
    parsed = AuditEventResponse.model_validate(payload)
    assert parsed.actor_type == actor_type
