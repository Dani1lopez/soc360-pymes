"""Tests for app/core/metrics_auth.py + the metrics token config fields (PR4 #260).

Phase 2 covers the primitive auth module directly; Phase 4 covers end-to-end.
Tests follow the documented ``monkeypatch.setattr(settings, "METRICS_TOKEN", ...)``
+ ``_current_bytes.cache_clear()`` contract from design rev 16.
"""

from __future__ import annotations

import pytest
from pydantic import SecretStr
from pydantic import ValidationError
from starlette.datastructures import Headers

from app.core import metrics_auth
from app.core.config import settings


def _make_settings(**overrides):
    """Construct a ``Settings`` instance; ``_env_file=None`` isolates from operator ``.env``."""
    from app.core.config import Settings

    base = dict(
        _env_file=None,
        DATABASE_URL="postgresql+asyncpg://test:test@localhost/test",
        DATABASE_URL_MIGRATION="postgresql+asyncpg://test:test@localhost/test",
        POSTGRES_USER="test",
        POSTGRES_PASSWORD="test",
        POSTGRES_DB="test",
        SECRET_KEY="".join(chr(ord("a") + (i % 26)) for i in range(128)),
        LLM_PROVIDER="ollama",
        ENVIRONMENT="development",
    )
    base.update(overrides)
    return Settings(**base)


def _install_tokens(
    monkeypatch: pytest.MonkeyPatch,
    *,
    current: str | None = None,
    previous: str | None = None,
) -> None:
    """Install tokens on the module-level ``settings`` singleton and clear caches."""
    monkeypatch.setattr(
        settings,
        "METRICS_TOKEN",
        SecretStr(current) if current is not None else None,
    )
    monkeypatch.setattr(
        settings,
        "METRICS_TOKEN_PREVIOUS",
        SecretStr(previous) if previous is not None else None,
    )
    metrics_auth._current_bytes.cache_clear()
    metrics_auth._previous_bytes.cache_clear()


def _mock_request(raw_pairs: list[tuple[bytes, bytes]]) -> object:
    """Minimal request-like object exposing ``.headers.getlist``."""
    return type("MockReq", (), {"headers": Headers(raw=raw_pairs)})()


@pytest.fixture(autouse=True)
def _clear_caches():
    metrics_auth._current_bytes.cache_clear()
    metrics_auth._previous_bytes.cache_clear()
    yield
    metrics_auth._current_bytes.cache_clear()
    metrics_auth._previous_bytes.cache_clear()


class TestModuleExports:
    def test_metrics_token_header_constant(self) -> None:
        assert metrics_auth.METRICS_TOKEN_HEADER == "x-metrics-token"

    def test_metrics_token_max_bytes_constant(self) -> None:
        assert metrics_auth.METRICS_TOKEN_MAX_BYTES == 256


class TestExtractHeader:
    """Only a single, ASCII, whitespace-free token within 256 bytes is extracted; everything else is ''."""

    @pytest.mark.parametrize(
        ("raw_pairs", "expected"),
        [
            pytest.param([], "", id="missing-header"),
            pytest.param([(b"x-metrics-token", b"abc")], "abc", id="single-header"),
            # RFC 7230 §3.2.2: duplicates MUST be rejected
            pytest.param(
                [(b"x-metrics-token", b"abc"), (b"x-metrics-token", b"abc")],
                "",
                id="duplicate-identical",
            ),
            pytest.param(
                [(b"x-metrics-token", b"abc"), (b"x-metrics-token", b"def")],
                "",
                id="duplicate-different",
            ),
            pytest.param(
                [(b"x-metrics-token", b"a" * 256)], "a" * 256, id="at-byte-cap"
            ),
            pytest.param([(b"x-metrics-token", b"a" * 257)], "", id="over-byte-cap"),
            # 1 MB whitespace payload MUST be rejected at the byte cap before isspace() work
            pytest.param(
                [(b"x-metrics-token", b" " * (1 << 20))],
                "",
                id="one-megabyte-whitespace",
            ),
            pytest.param(
                [(b"x-metrics-token", " abc".encode("utf-8"))],
                "",
                id="whitespace-leading-space",
            ),
            pytest.param(
                [(b"x-metrics-token", "abc ".encode("utf-8"))],
                "",
                id="whitespace-trailing-space",
            ),
            pytest.param(
                [(b"x-metrics-token", "a b".encode("utf-8"))],
                "",
                id="whitespace-inner-space",
            ),
            pytest.param(
                [(b"x-metrics-token", "\tabc".encode("utf-8"))],
                "",
                id="whitespace-leading-tab",
            ),
            pytest.param(
                [(b"x-metrics-token", "abc\n".encode("utf-8"))],
                "",
                id="whitespace-trailing-newline",
            ),
            pytest.param(
                [(b"x-metrics-token", "a\tb".encode("utf-8"))],
                "",
                id="whitespace-inner-tab",
            ),
            pytest.param(
                [(b"x-metrics-token", "a\rb".encode("utf-8"))],
                "",
                id="whitespace-inner-cr",
            ),
            pytest.param(
                [(b"x-metrics-token", b"abc-def_123")], "abc-def_123", id="ascii-token"
            ),
            # 0xff is not valid UTF-8; latin-1 decode + isascii() rejects it
            pytest.param([(b"x-metrics-token", b"abc\xff")], "", id="raw-0xff"),
            # Overlong UTF-8 (0xc0 0x80) rejected under latin-1 + isascii
            pytest.param(
                [(b"x-metrics-token", b"abc\xc0\x80")], "", id="overlong-utf8"
            ),
        ],
    )
    def test_extract_header(self, raw_pairs, expected) -> None:
        assert metrics_auth._extract_header(_mock_request(raw_pairs)) == expected


class TestVerifyMetricsToken:
    """``verify_metrics_token`` MUST use a non-short-circuiting bitwise combinator."""

    @pytest.mark.parametrize(
        ("current", "previous", "presented", "expected"),
        [
            pytest.param(
                "current-token",
                None,
                "",
                False,
                id="empty-presented-never-authenticates",
            ),
            pytest.param(
                "current-token", None, "current-token", True, id="current-matches"
            ),
            pytest.param(
                "current-token", None, "wrong-token", False, id="wrong-token-rejected"
            ),
            pytest.param(
                "current-token",
                None,
                "Current-Token",
                False,
                id="case-mismatch-rejected",
            ),
            pytest.param(
                "new-abc", "old-xyz", "new-abc", True, id="overlap-current-matches"
            ),
            pytest.param(
                "new-abc", "old-xyz", "old-xyz", True, id="overlap-previous-matches"
            ),
            pytest.param(
                None,
                "old-xyz",
                "old-xyz",
                False,
                id="previous-without-current-rejected",
            ),
            pytest.param(
                "new-abc",
                "old-xyz",
                "never-set",
                False,
                id="unrelated-rejected-when-both-set",
            ),
            pytest.param(
                "current-only", None, "current-only", True, id="only-current-matches"
            ),
            pytest.param(
                "current-only",
                None,
                "some-old-value",
                False,
                id="only-current-rejects-other",
            ),
            pytest.param(None, None, "", False, id="no-tokens-empty"),
            pytest.param(None, None, "anything", False, id="no-tokens-anything"),
        ],
    )
    def test_verify_metrics_token_matches_configured_tokens(
        self, monkeypatch: pytest.MonkeyPatch, current, previous, presented, expected
    ) -> None:
        _install_tokens(monkeypatch, current=current, previous=previous)
        assert metrics_auth.verify_metrics_token(presented) is expected

    def test_previous_token_revoked_after_drop(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Spec #3: After ``METRICS_TOKEN_PREVIOUS`` is removed, the old token MUST NOT authenticate.

        During rotation overlap, both ``current`` and ``previous`` authenticate. After
        ``METRICS_TOKEN_PREVIOUS`` is dropped (e.g., set to ``None``), the old token must
        no longer be accepted — proves the rotation retirement semantics.
        """
        # During overlap: both authenticate.
        _install_tokens(monkeypatch, current="new-abc", previous="old-xyz")
        assert metrics_auth.verify_metrics_token("new-abc") is True
        assert metrics_auth.verify_metrics_token("old-xyz") is True

        # After dropoff: only current authenticates.
        _install_tokens(monkeypatch, current="new-abc", previous=None)
        assert metrics_auth.verify_metrics_token("new-abc") is True
        assert metrics_auth.verify_metrics_token("old-xyz") is False


class TestProductionStartupValidator:
    """Spec #1: Production startup MUST fail fast when ``METRICS_TOKEN`` is empty.

    Pins the ``metrics_token_required_in_production`` validator in
    ``app/core/config.py`` so a regression would abort the build.
    """

    @pytest.mark.parametrize(
        "extra",
        [
            pytest.param({}, id="no-token-at-all"),
            pytest.param(
                {"METRICS_TOKEN_PREVIOUS": SecretStr("previous-only")},
                id="only-previous-token",
            ),
        ],
    )
    def test_prod_without_current_metrics_token_aborts_startup(self, extra) -> None:
        """Spec #1: production MUST fail fast without a current METRICS_TOKEN; METRICS_TOKEN_PREVIOUS alone does not satisfy it."""
        with pytest.raises(ValidationError) as exc_info:
            _make_settings(ENVIRONMENT="production", METRICS_TOKEN=None, **extra)
        assert "METRICS_TOKEN" in str(
            exc_info.value
        ), f"ValidationError should mention METRICS_TOKEN, got: {exc_info.value!r}"

    @pytest.mark.parametrize(
        ("environment", "token", "token_expected"),
        [
            pytest.param(
                "production",
                SecretStr("a-real-prod-token"),
                True,
                id="prod-with-current-token",
            ),
            pytest.param("development", None, False, id="nonprod-without-token"),
        ],
    )
    def test_startup_accepts_valid_token_configuration(
        self, environment, token, token_expected
    ) -> None:
        s = _make_settings(ENVIRONMENT=environment, METRICS_TOKEN=token)
        assert s.ENVIRONMENT == environment
        assert (s.METRICS_TOKEN is not None) is token_expected


class TestUnauthorizedResponseByteIdentity:
    def test_status_is_401(self) -> None:
        assert metrics_auth._unauthorized_response().status_code == 401

    def test_body_contains_only_unauthorized_detail(self) -> None:
        from json import loads

        assert loads(metrics_auth._unauthorized_response().body) == {
            "detail": "unauthorized"
        }

    def test_two_calls_are_byte_identical(self) -> None:
        first = metrics_auth._unauthorized_response()
        second = metrics_auth._unauthorized_response()
        assert first.status_code == second.status_code
        assert first.body == second.body


class TestCachedBytes:
    @pytest.mark.parametrize(
        ("current", "previous", "read", "expected"),
        [
            pytest.param(
                "current-abc",
                None,
                lambda: metrics_auth._current_bytes(),
                b"current-abc",
                id="current-encodes",
            ),
            pytest.param(
                "cur",
                "prev",
                lambda: metrics_auth._previous_bytes(),
                b"prev",
                id="previous-encodes",
            ),
            pytest.param(
                None,
                None,
                lambda: metrics_auth._current_bytes(),
                b"",
                id="unset-current-empty",
            ),
            pytest.param(
                None,
                None,
                lambda: metrics_auth._previous_bytes(),
                b"",
                id="unset-previous-empty",
            ),
        ],
    )
    def test_cached_token_bytes(
        self, monkeypatch: pytest.MonkeyPatch, current, previous, read, expected
    ) -> None:
        _install_tokens(monkeypatch, current=current, previous=previous)
        assert read() == expected

    def test_cache_clear_invalidates(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_tokens(monkeypatch, current="first")
        assert metrics_auth._current_bytes() == b"first"
        metrics_auth._current_bytes.cache_clear()
        _install_tokens(monkeypatch, current="second")
        assert metrics_auth._current_bytes() == b"second"
