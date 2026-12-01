"""Approval tests for security dependency migration (issues #174, #179).

These tests capture current behavior of JWT token creation/decoding and
password hashing/verification. After migrating python-jose → PyJWT and
passlib → direct bcrypt, these tests MUST still pass — they assert the
externally observable contract, not the internal library used.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import jwt
import pytest
from jwt import InvalidTokenError

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
    validate_password_length,
)
from app.core.config import settings


# ---------------------------------------------------------------------------
# JWT approval tests (contract: HS256 tokens, same claims, same errors)
# ---------------------------------------------------------------------------


class TestJWTApproval:
    """Capture the current JWT contract before migrating python-jose → PyJWT."""

    def test_create_and_decode_roundtrip(self):
        """A token created by create_access_token MUST be decodable."""
        user_id = str(uuid.uuid4())
        tenant_id = str(uuid.uuid4())

        token, jti = create_access_token(
            user_id=user_id,
            tenant_id=tenant_id,
            role="admin",
            is_superadmin=False,
        )

        assert isinstance(token, str)
        assert len(token) > 0
        assert isinstance(jti, str)

        payload = decode_access_token(token)

        assert payload["sub"] == user_id
        assert payload["jti"] == jti
        assert payload["typ"] == "access"
        assert payload["aud"] == settings.JWT_AUDIENCE
        assert payload["tenant_id"] == tenant_id
        assert payload["role"] == "admin"
        assert payload["is_superadmin"] is False
        assert "iat" in payload
        assert "exp" in payload

    def test_create_and_decode_superadmin(self):
        """Superadmin tokens must have tenant_id=None."""
        user_id = str(uuid.uuid4())

        token, jti = create_access_token(
            user_id=user_id,
            tenant_id=None,
            role="superadmin",
            is_superadmin=True,
        )

        payload = decode_access_token(token)

        assert payload["sub"] == user_id
        assert payload["tenant_id"] is None
        assert payload["is_superadmin"] is True
        assert payload["role"] == "superadmin"

    def test_token_expiry_is_honored(self):
        """Expired tokens MUST raise ExpiredSignatureError on decode."""
        import jwt

        user_id = str(uuid.uuid4())
        tenant_id = str(uuid.uuid4())

        token, _ = create_access_token(
            user_id=user_id,
            tenant_id=tenant_id,
            role="viewer",
            is_superadmin=False,
            expires_delta=timedelta(seconds=-1),  # already expired
        )

        with pytest.raises(jwt.ExpiredSignatureError):
            decode_access_token(token)

    def test_token_with_custom_expiry(self):
        """A token with a custom expiry delta must have the right exp claim."""
        user_id = str(uuid.uuid4())
        tenant_id = str(uuid.uuid4())

        token, _ = create_access_token(
            user_id=user_id,
            tenant_id=tenant_id,
            role="viewer",
            is_superadmin=False,
            expires_delta=timedelta(hours=1),
        )

        payload = decode_access_token(token)

        # exp should be roughly ~3600 seconds from now
        import time as _time

        now_ts = int(_time.time())
        assert payload["exp"] - now_ts > 3500  # at least ~58 min
        assert payload["exp"] - now_ts < 3700  # at most ~62 min

    def test_tampered_token_raises(self):
        """A single-byte flip in the JWT signature MUST raise InvalidSignatureError."""
        import base64

        import jwt

        user_id = str(uuid.uuid4())

        token, _ = create_access_token(
            user_id=user_id,
            tenant_id=str(uuid.uuid4()),
            role="viewer",
            is_superadmin=False,
        )

        parts = token.split(".")
        sig_padded = parts[2] + "=" * (-len(parts[2]) % 4)
        sig_bytes = bytearray(base64.urlsafe_b64decode(sig_padded))
        sig_bytes[0] ^= 0x01
        tampered_sig = base64.urlsafe_b64encode(bytes(sig_bytes)).rstrip(b"=").decode()
        tampered = f"{parts[0]}.{parts[1]}.{tampered_sig}"

        with pytest.raises(jwt.InvalidSignatureError):
            decode_access_token(tampered)

    @pytest.mark.parametrize(
        ("key", "algorithm", "expected_error"),
        [
            pytest.param("", "none", jwt.InvalidAlgorithmError, id="alg-none"),
            pytest.param(
                "another-signing-key-of-sufficient-length-0123456789",
                settings.JWT_ALGORITHM,
                jwt.InvalidSignatureError,
                id="another-key",
            ),
        ],
    )
    def test_rejects_token_not_signed_with_the_server_key(
        self, key, algorithm, expected_error
    ):
        """An unsigned token or one signed with another key MUST be rejected."""
        token, _ = create_access_token(
            user_id=str(uuid.uuid4()),
            tenant_id=str(uuid.uuid4()),
            role="viewer",
            is_superadmin=False,
        )
        forged = jwt.encode(decode_access_token(token), key, algorithm=algorithm)

        with pytest.raises(expected_error):
            decode_access_token(forged)

    def test_token_with_different_roles(self):
        """All valid roles produce decodable tokens."""
        for role in ("viewer", "analyst", "admin", "superadmin"):
            user_id = str(uuid.uuid4())
            tenant_id = str(uuid.uuid4()) if role != "superadmin" else None
            is_sa = role == "superadmin"

            token, _ = create_access_token(
                user_id=user_id,
                tenant_id=tenant_id,
                role=role,
                is_superadmin=is_sa,
            )

            payload = decode_access_token(token)
            assert payload["role"] == role

    @pytest.mark.parametrize(
        "malformed_token",
        [
            pytest.param("not.a.valid.jwt", id="invalid-string"),
            pytest.param("", id="empty-string"),
            pytest.param("abc.def", id="malformed-two-segments"),
        ],
    )
    def test_decode_malformed_token_raises(self, malformed_token):
        """Invalid, empty, or malformed tokens MUST raise InvalidTokenError."""
        import jwt

        with pytest.raises(jwt.InvalidTokenError):
            decode_access_token(malformed_token)

    def test_various_algorithms_work(self):
        """Ensure the algorithm from settings is honored.

        Note: this tests whatever algorithm is configured (default: HS256).
        The token must be decodable with the same algorithm.
        """
        user_id = str(uuid.uuid4())
        token, _ = create_access_token(
            user_id=user_id,
            tenant_id=str(uuid.uuid4()),
            role="viewer",
            is_superadmin=False,
        )
        payload = decode_access_token(token)
        assert payload["sub"] == user_id

    @pytest.mark.parametrize(
        "mutate",
        [
            pytest.param(lambda payload: payload.pop("typ"), id="missing-typ"),
            pytest.param(
                lambda payload: payload.__setitem__("typ", "refresh"), id="wrong-typ"
            ),
            pytest.param(lambda payload: payload.pop("aud"), id="missing-aud"),
            pytest.param(
                lambda payload: payload.__setitem__("aud", "other-service"),
                id="wrong-aud",
            ),
        ],
    )
    def test_rejects_forged_typ_or_aud_claim(self, mutate):
        """Tokens with a missing or wrong typ/aud claim MUST raise InvalidTokenError."""
        token, _ = create_access_token(
            user_id=str(uuid.uuid4()),
            tenant_id=str(uuid.uuid4()),
            role="viewer",
            is_superadmin=False,
        )
        payload = decode_access_token(token)
        mutate(payload)
        forged = jwt.encode(
            payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM
        )

        with pytest.raises(InvalidTokenError):
            decode_access_token(forged)


class TestPasswordHashingApproval:
    """Capture the current password hashing contract before migrating passlib → direct bcrypt."""

    def test_hash_returns_string(self):
        """hash_password MUST return a string."""
        result = hash_password("my_secret_password")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_hash_is_deterministic_for_same_salt(self):
        """Each call to hash_password MUST produce a different hash (different salts)."""
        h1 = hash_password("same_password")
        h2 = hash_password("same_password")
        assert h1 != h2  # different salts

    def test_verify_empty_password_returns_false(self):
        """verify_password with empty password MUST return False."""
        hashed = hash_password("some_password")
        assert verify_password("", hashed) is False

    def test_verify_case_sensitive(self):
        """Bcrypt is case-sensitive."""
        hashed = hash_password("MyPassword")
        assert verify_password("mypassword", hashed) is False
        assert verify_password("MyPassword", hashed) is True

    def test_unicode_password(self):
        """Unicode passwords (beyond ASCII) MUST work."""
        password = "café_mañana_テスト_пароль"
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True
        assert verify_password("wrong", hashed) is False

    def test_long_unicode_truncation(self):
        """37 'ñ' chars = 74 bytes → truncated to 72 bytes (36 chars)."""
        password = "ñ" * 37
        truncated = "ñ" * 36
        hashed = hash_password(password)

        assert verify_password(truncated, hashed) is True
        assert verify_password(password, hashed) is True


# ---------------------------------------------------------------------------
# Validation boundary defense
# ---------------------------------------------------------------------------


class TestPasswordLengthValidationApproval:
    """Service-level validation must still work post-migration."""

    def test_unicode_at_72_bytes_passes(self):
        """36 'ñ' chars = 72 bytes."""
        validate_password_length("ñ" * 36)

    def test_unicode_over_72_raises(self):
        """37 'ñ' chars = 74 bytes."""
        from app.core.exceptions import UserError

        with pytest.raises(UserError):
            validate_password_length("ñ" * 37)
