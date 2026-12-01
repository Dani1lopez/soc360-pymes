"""Password policy on the user-create and change-password schemas."""

# fmt: off
from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.auth.schemas import ChangePasswordRequest
from app.modules.users.schemas import RoleEnum, UserCreate


class TestUserCreatePasswordSchema:
    """Pydantic-level validation of password length and policy (issue #130, L4)."""

    def test_rejects_password_shorter_than_12_characters(self):
        with pytest.raises(ValidationError) as exc:
            UserCreate(
                email="a@b.com",
                password="Aa1bcdefghi",  # 11 characters
                full_name="Test User",
                role=RoleEnum.admin,
                tenant_id=uuid4(),
            )

        assert any(e["loc"] == ("password",) for e in exc.value.errors())

    @pytest.mark.parametrize(
        "password",
        [
            # 71 ASCII chars = 71 bytes UTF-8
            pytest.param("Aa1" + ("b" * 68), id="71-bytes-ok"),
            # 72 ASCII chars = 72 bytes UTF-8 (the boundary)
            pytest.param("Aa1" + ("b" * 69), id="72-bytes-boundary-ok"),
            # "Aa1b" (4 bytes) + 34 "ñ"s (68 bytes) = 72 bytes (boundary)
            pytest.param("Aa1b" + ("ñ" * 34), id="multibyte-72-bytes-boundary-ok"),
        ],
    )
    def test_password_within_72_byte_limit_is_accepted(self, password):
        user = UserCreate(
            email="a@b.com",
            password=password,
            full_name="Test User",
            role=RoleEnum.admin,
            tenant_id=uuid4(),
        )

        assert user.password == password

    def test_73_bytes_raises_validation_error(self):
        # 73 ASCII chars = 73 bytes UTF-8 (just over the limit)
        with pytest.raises(ValidationError) as exc:
            UserCreate(
                email="a@b.com",
                password="Aa1" + ("b" * 70),
                full_name="Test User",
                role=RoleEnum.admin,
                tenant_id=uuid4(),
            )

        assert "password" in str(exc.value).lower() or "72" in str(exc.value)

    @pytest.mark.parametrize(
        ("password", "message"),
        [
            # "Aa1" (3 bytes) + 35 "ñ"s (70 bytes) = 73 bytes (over the limit)
            pytest.param("Aa1" + ("ñ" * 35), None, id="multibyte-73-bytes-over-limit"),
            pytest.param("lowercase1234", "mayuscula", id="missing-uppercase"),
            pytest.param("UPPERCASE1234", "minuscula", id="missing-lowercase"),
        ],
    )
    def test_rejects_invalid_password(self, password, message):
        with pytest.raises(ValidationError, match=message):
            UserCreate(
                email="a@b.com",
                password=password,
                full_name="Test User",
                role=RoleEnum.admin,
                tenant_id=uuid4(),
            )

    def test_rejects_missing_digit(self):
        with pytest.raises(ValidationError, match="numero"):
            UserCreate(
                email="a@b.com",
                password="NoNumbersHere!",
                full_name="Test User",
                role=RoleEnum.admin,
                tenant_id=uuid4(),
            )


class TestChangePasswordRequestPasswordSchema:
    """Pydantic-level validation of changed password byte length."""

    def test_72_bytes_ok(self):
        # Includes uppercase, lowercase, and digit for strength validation.
        password = "Aa1" + ("b" * 69)
        request = ChangePasswordRequest(
            current_password="OldPassword123!",
            new_password=password,
        )

        assert request.new_password == password

    def test_multibyte_over_boundary_raises(self):
        # 3 ASCII bytes + 35 "ñ" chars * 2 bytes = 73 bytes.
        password = "Aa1" + ("ñ" * 35)

        with pytest.raises(ValidationError):
            ChangePasswordRequest(
                current_password="OldPassword123!",
                new_password=password,
            )


class TestPasswordLengthBoundaryDefenseInDepth:
    """Service-level validation of password length (issue #130 backstop)."""

    def test_72_bytes_hash_ok(self):
        from app.core.security import validate_password_length

        validate_password_length("a" * 72)

    def test_73_bytes_service_raises(self):
        from app.core.exceptions import UserError
        from app.core.security import validate_password_length

        with pytest.raises(UserError) as exc:
            validate_password_length("a" * 73)

        assert exc.value.status_code == 400
