"""Role helper functions (assignment rules and role lookups)."""

# fmt: off
from __future__ import annotations

import pytest

from app.core.security import (
    can_assign_role,
    has_minimum_role,
)


class TestRoleHelpers:
    """Matrix coverage for role hierarchy helpers."""

    @pytest.mark.parametrize(
        ("user_role", "required_role", "expected"),
        [
            ("viewer", "viewer", True),
            ("viewer", "analyst", False),
            ("viewer", "admin", False),
            ("viewer", "superadmin", False),
            ("analyst", "viewer", True),
            ("analyst", "analyst", True),
            ("analyst", "admin", False),
            ("analyst", "superadmin", False),
            ("admin", "viewer", True),
            ("admin", "analyst", True),
            ("admin", "admin", True),
            ("admin", "superadmin", False),
            ("superadmin", "viewer", True),
            ("superadmin", "analyst", True),
            ("superadmin", "admin", True),
            ("superadmin", "superadmin", True),
        ],
    )
    def test_has_minimum_role_matrix(
        self,
        user_role: str,
        required_role: str,
        expected: bool,
    ):
        assert has_minimum_role(user_role, required_role) is expected

    @pytest.mark.parametrize("user_role", ["viewer", "unknown-user"])
    def test_has_minimum_role_rejects_unknown_required_role(self, user_role: str):
        with pytest.raises(ValueError, match="unknown-required"):
            has_minimum_role(user_role, "unknown-required")

    @pytest.mark.parametrize("required_role", ["viewer", "analyst", "admin", "superadmin"])
    def test_has_minimum_role_denies_unknown_user_role(self, required_role: str):
        assert has_minimum_role("unknown-user", required_role) is False

    @pytest.mark.parametrize(
        ("assigner_role", "target_role", "expected"),
        [
            ("admin", "viewer", True),
            ("admin", "analyst", True),
            ("admin", "admin", False),
            ("viewer", "admin", False),
            ("superadmin", "admin", True),
            ("superadmin", "superadmin", False),
            ("analyst", "viewer", True),
            ("unknown", "viewer", False),
        ],
    )
    def test_can_assign_role_matrix(
        self,
        assigner_role: str,
        target_role: str,
        expected: bool,
    ):
        assert can_assign_role(assigner_role, target_role) is expected
