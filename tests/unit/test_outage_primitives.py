"""Unit tests for PR2 outage primitives — DB-free, Redis-free.

Covers the typed foundation: RedisOutageError hierarchy, TemporaryUnavailableError,
26-FlowId catalog, FlowPolicy, RetryableOp enum,
and the pure classify_redis_error helper.
"""

from __future__ import annotations

import asyncio

import pytest
from redis.exceptions import ResponseError as RedisResponseErrorLib

from app.core.exceptions import (
    PartialFailureError,
    RedisOutageError,
    RedisResponseError,
    RedisTimeoutError,
    RedisUnreachableError,
    TemporaryUnavailableError,
)
from app.core.outage import (
    ALL_FLOW_IDS,
    FlowPolicy,
    RetryableOp,
    classify_redis_error,
)


# ---------------------------------------------------------------------------
# RedisOutageError hierarchy
# ---------------------------------------------------------------------------


class TestRedisOutageErrorHierarchy:
    """Verify the RedisOutageError base class and its four subclasses."""

    # ── base class ──────────────────────────────────────────────────────

    # ── subclasses — inheritance ────────────────────────────────────────

    @pytest.mark.parametrize(
        "exc_class",
        [
            RedisUnreachableError,
            RedisTimeoutError,
            RedisResponseError,
            PartialFailureError,
        ],
    )
    def test_subclass_is_redis_outage_error(self, exc_class: type) -> None:
        """Each RedisOutageError subclass MUST inherit from RedisOutageError."""
        assert issubclass(
            exc_class, RedisOutageError
        ), f"{exc_class.__name__} does not subclass RedisOutageError"

    # ── subclasses — instantiation ──────────────────────────────────────

    # ── subclasses — default status code ────────────────────────────────

    @pytest.mark.parametrize(
        "exc_class",
        [
            RedisUnreachableError,
            RedisTimeoutError,
            RedisResponseError,
            PartialFailureError,
        ],
    )
    def test_subclass_default_status_503(self, exc_class: type) -> None:
        """Every RedisOutageError subclass MUST default to status_code=503."""
        instance = exc_class()
        assert (
            instance.status_code == 503
        ), f"{exc_class.__name__}.status_code expected 503, got {instance.status_code}"

    # ── subclasses — custom detail ──────────────────────────────────────

    # ── str representation ──────────────────────────────────────────────

    # ── chaining / cause ────────────────────────────────────────────────

# ---------------------------------------------------------------------------
# TemporaryUnavailableError
# ---------------------------------------------------------------------------


class TestTemporaryUnavailableError:
    """TemporaryUnavailableError is NOT a RedisOutageError — design rev 9."""

    def test_not_redis_outage_error(self) -> None:
        """MUST NOT subclass RedisOutageError (separate coordination domain)."""
        assert not issubclass(TemporaryUnavailableError, RedisOutageError)

    def test_default_status_503(self) -> None:
        """MUST default to status_code=503."""
        exc = TemporaryUnavailableError()
        assert exc.status_code == 503

# ---------------------------------------------------------------------------
# AsyncWaiter Protocol
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 26-FlowId catalog
# ---------------------------------------------------------------------------

EXPECTED_FLOW_IDS = frozenset(
    [
        "auth_login_rate_precheck",
        "auth_refresh_rate_precheck",
        "auth_logout_rate_precheck",
        "auth_change_password_rate_precheck",
        "auth_login_rate_record",
        "auth_refresh_rate_record",
        "auth_logout_rate_record",
        "auth_change_password_rate_record",
        "auth_login_service",
        "auth_refresh_service",
        "auth_logout_service",
        "auth_change_password_service",
        "auth_current_user_dep",
        "auth_login_event_publish",
        "auth_change_password_revoke",
        "users_update_user_revoke",
        "users_deactivate_user_revoke",
        "tenants_update_tenant_revoke",
        "tenants_deactivate_tenant_revoke",
        "auth_post_credential_session_lock",
        "auth_post_credential_user_deactivate_lock",
        "auth_tenant_deactivate_lock",
        "scan_start_lock",
        "scan_update_lock",
        "scan_complete_lock",
        "scan_cancel_lock",
    ]
)

class TestFlowIdCatalog:
    """Exactly 26 active FlowId constants MUST exist."""

    def test_catalog_matches_spec_set(self) -> None:
        """ALL_FLOW_IDS MUST contain exactly the 26 active identifiers."""
        actual = frozenset(ALL_FLOW_IDS)
        assert actual == EXPECTED_FLOW_IDS, (
            f"Missing: {sorted(EXPECTED_FLOW_IDS - actual)}\n"
            f"Extra:   {sorted(actual - EXPECTED_FLOW_IDS)}"
        )

# ---------------------------------------------------------------------------
# FlowPolicy
# ---------------------------------------------------------------------------


class TestFlowPolicy:
    """FlowPolicy maps each of the 26 FlowIds to a policy behaviour."""

    def test_policy_map_keys_match_flow_ids(self) -> None:
        """FlowPolicy keys MUST be exactly the 26 FlowId constants."""
        policy_keys = frozenset(FlowPolicy.keys())
        assert policy_keys == EXPECTED_FLOW_IDS, (
            f"Policy keys mismatch.\n"
            f"Missing: {sorted(EXPECTED_FLOW_IDS - policy_keys)}\n"
            f"Extra:   {sorted(policy_keys - EXPECTED_FLOW_IDS)}"
        )

# ---------------------------------------------------------------------------
# RetryableOp enum
# ---------------------------------------------------------------------------

RETRYABLE_OP_EXPECTED = frozenset(
    [
        "PING",
        "IS_TOKEN_REVOKED",
        "GET_ACTIVE_JTIS",
        "REVOKE_ACCESS_TOKEN",
        "TRACK_JTI",
        "UNTRACK_JTI",
    ]
)


class TestRetryableOp:
    """RetryableOp enum MUST expose exactly six members — design rev 9."""

    def test_member_names_match_spec(self) -> None:
        """RetryableOp member names MUST match the authorised set."""
        actual = frozenset(m.name for m in RetryableOp)
        assert actual == RETRYABLE_OP_EXPECTED, (
            f"RetryableOp members mismatch.\n"
            f"Missing: {sorted(RETRYABLE_OP_EXPECTED - actual)}\n"
            f"Extra:   {sorted(actual - RETRYABLE_OP_EXPECTED)}"
        )

    def test_no_invalid_retryable_ops(self) -> None:
        """INCR, XADD, pipeline, and loop MUST NOT be retryable."""
        forbidden = {"INCR", "XADD", "PIPELINE", "LOOP"}
        actual_names = {m.name for m in RetryableOp}
        assert actual_names.isdisjoint(
            forbidden
        ), f"Forbidden RetryableOp members found: {actual_names & forbidden}"

# ---------------------------------------------------------------------------
# classify_redis_error — pure function
# ---------------------------------------------------------------------------


class TestClassifyRedisError:
    """Pure classify_redis_error maps transport exceptions to typed outcomes."""

    # ── ConnectionError ─────────────────────────────────────────────────

    def test_connection_error_maps_to_unreachable(self) -> None:
        """ConnectionError MUST produce RedisUnreachableError."""
        original = ConnectionError("Connection refused")
        result = classify_redis_error(original)
        assert isinstance(result, RedisUnreachableError)
        assert result.__cause__ is original

    # ── TimeoutError ────────────────────────────────────────────────────

    def test_asyncio_timeout_error_maps_to_timeout(self) -> None:
        """asyncio.TimeoutError MUST produce RedisTimeoutError."""
        original = asyncio.TimeoutError("operation timed out")
        result = classify_redis_error(original)
        assert isinstance(result, RedisTimeoutError)
        assert result.__cause__ is original

    # ── ResponseError ───────────────────────────────────────────────────

    def test_redis_response_error_maps_to_response_error(self) -> None:
        """redis.exceptions.ResponseError MUST produce RedisResponseError."""
        original = RedisResponseErrorLib("ERR unknown command")
        result = classify_redis_error(original)
        assert isinstance(result, RedisResponseError)
        assert result.__cause__ is original

    # ── unknown / fallback ──────────────────────────────────────────────

    def test_unknown_exception_defaults_to_unreachable(self) -> None:
        """Any unrecognised exception MUST default to RedisUnreachableError."""
        original = RuntimeError("unexpected failure")
        result = classify_redis_error(original)
        assert isinstance(result, RedisUnreachableError)
        assert result.__cause__ is original

    # ── purity — no side effects ────────────────────────────────────────
