"""Tests for event_schemas.py (T2.1) — Pydantic models for auth.login event."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError


class TestBaseEvent:
    """Validate BaseEvent Pydantic model."""

    @pytest.mark.parametrize("missing", ["event_id", "event_type", "tenant_id"])
    def test_base_event_requires_field(self, missing: str):
        """BaseEvent MUST require event_id, event_type and tenant_id."""
        from app.event_schemas import BaseEvent

        fields = {
            "event_id": uuid.uuid4(),
            "event_type": "auth.login",
            "tenant_id": uuid.uuid4(),
            "timestamp": datetime.now(timezone.utc),
        }
        del fields[missing]
        with pytest.raises(ValidationError) as exc_info:
            BaseEvent(**fields)
        errors = exc_info.value.errors()
        assert any(e["loc"] == (missing,) for e in errors)


class TestAuthLoginEvent:
    """Validate AuthLoginEvent Pydantic model."""

    @pytest.mark.parametrize(
        ("field", "user_id", "email_hash"),
        [
            pytest.param("user_id", "", "a" * 32, id="user-id-empty"),
            pytest.param("email_hash", "user-123", "", id="email-hash-empty"),
            pytest.param(
                "email_hash", "user-123", "", id="email-hash-must-be-non-empty"
            ),
        ],
    )
    def test_auth_login_event_rejects_empty_identity_field(
        self, field: str, user_id: str, email_hash: str
    ):
        """AuthLoginEvent MUST reject an empty user_id or email_hash."""
        from app.event_schemas import AuthLoginEvent

        with pytest.raises(ValidationError) as exc_info:
            AuthLoginEvent(
                user_id=user_id,
                email_hash=email_hash,
                ip_prefix="192.168.1.0/24",
                user_agent="Mozilla/5.0",
            )
        errors = exc_info.value.errors()
        assert any(e["loc"] == (field,) for e in errors)


class TestAuthLoginEventSerialization:
    """Validate serialization/deserialization of AuthLoginEvent."""

    def test_model_validate_round_trip(self):
        """model_validate() MUST reconstruct an identical event."""
        from app.event_schemas import AuthLoginEvent

        original = AuthLoginEvent(
            event_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            user_id="user-123",
            email_hash="a" * 32,
            ip_prefix="192.168.1.0/24",
            user_agent="Mozilla/5.0",
        )
        data = original.model_dump()
        restored = AuthLoginEvent.model_validate(data)
        assert restored.user_id == original.user_id
        assert restored.email_hash == original.email_hash
        assert restored.ip_prefix == original.ip_prefix
        assert restored.user_agent == original.user_agent
        assert restored.event_id == original.event_id


class TestTenantlessEvent:
    """Validate TenantlessEvent Pydantic model."""

    def test_tenantless_event_accepts_no_tenant_id(self):
        """TenantlessEvent MUST accept tenant_id=None."""
        from app.event_schemas import TenantlessEvent

        event = TenantlessEvent(
            event_id=uuid.uuid4(),
            event_type="system.auth.login",
        )
        assert event.tenant_id is None

    def test_tenantless_event_tenant_id_defaults_to_none(self):
        """TenantlessEvent tenant_id MUST default to None when not provided."""
        from app.event_schemas import TenantlessEvent

        event = TenantlessEvent(
            event_id=uuid.uuid4(),
            event_type="system.event",
        )
        assert event.tenant_id is None

    def test_tenantless_event_strips_whitespace(self):
        """TenantlessEvent MUST strip whitespace from string fields."""
        from app.event_schemas import TenantlessEvent

        event = TenantlessEvent(
            event_id=uuid.uuid4(),
            event_type="  system.auth.login  ",
        )
        assert event.event_type == "system.auth.login"


class TestAuthSuperadminLoginEvent:
    """Validate AuthSuperadminLoginEvent Pydantic model."""

    def test_superadmin_login_event_defaults(self):
        """AuthSuperadminLoginEvent MUST have correct defaults."""
        from app.event_schemas import AuthSuperadminLoginEvent

        event = AuthSuperadminLoginEvent(
            event_id=uuid.uuid4(),
            user_id="sa-user",
            email_hash="d" * 32,
        )
        assert event.event_type == "system.auth.login"
        assert event.is_superadmin is True
        assert event.tenant_id is None


class TestAuthSuperadminLoginEventSerialization:
    """Validate serialization of AuthSuperadminLoginEvent."""

    def test_model_validate_round_trip(self):
        """model_validate() MUST reconstruct an identical superadmin event."""
        from app.event_schemas import AuthSuperadminLoginEvent

        original = AuthSuperadminLoginEvent(
            event_id=uuid.uuid4(),
            user_id="sa-user-2",
            email_hash="h" * 32,
            ip_prefix="192.168.1.0/24",
            user_agent="RoundTrip/1.0",
        )
        data = original.model_dump()
        restored = AuthSuperadminLoginEvent.model_validate(data)
        assert restored.user_id == original.user_id
        assert restored.email_hash == original.email_hash
        assert restored.ip_prefix == original.ip_prefix
        assert restored.user_agent == original.user_agent
        assert restored.event_id == original.event_id
        assert restored.tenant_id is None
        assert restored.is_superadmin is True
        assert restored.event_type == "system.auth.login"
