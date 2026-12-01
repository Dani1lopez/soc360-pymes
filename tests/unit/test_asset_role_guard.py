"""Role guard used by asset routes and its dependencies re-export."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest


class TestRequireAnyRole:
    """RED tests for app.dependencies.auth.require_any_role factory guard."""

    @pytest.mark.asyncio
    async def test_require_any_role_allows_user_in_allowlist(self) -> None:
        """User with a role in the allowlist MUST pass through unmodified."""
        from app.dependencies.auth import require_any_role

        guard = require_any_role("admin", "superadmin")
        user = MagicMock()
        user.role = "admin"
        result = await guard(current_user=user)
        assert result is user

    @pytest.mark.asyncio
    async def test_require_any_role_rejects_user_not_in_allowlist(self) -> None:
        """User with a role absent from the allowlist MUST 403."""
        from fastapi import HTTPException

        from app.dependencies.auth import require_any_role

        guard = require_any_role("admin", "superadmin")
        user = MagicMock()
        user.role = "analyst"
        with pytest.raises(HTTPException) as exc_info:
            await guard(current_user=user)
        assert exc_info.value.status_code == 403


def test_require_any_role_is_re_exported_from_dependencies_package() -> None:
    """require_any_role MUST be importable from app.dependencies directly."""
    import app.dependencies as deps_pkg
    from app.dependencies import require_any_role  # noqa: F401

    assert hasattr(deps_pkg, "require_any_role")


# ---------------------------------------------------------------------------
# T10.1 — Full validator matrix (RED → GREEN)
# ---------------------------------------------------------------------------
# The previous slice shipped a subset of validators (ip, subnet,
# cloud_resource). This slice completes the matrix: domain, hostname,
# web_app. The contract for each type is taken verbatim from
# design.md D-004 and spec.md ("Tipos de asset soportados").
