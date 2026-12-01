from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from sqlalchemy.ext.asyncio import AsyncSession
from uuid import uuid4


class TestTenantSchemas:
    """Test tenant schema validation."""

    def test_tenant_create_validates_slug(self):
        """Test TenantCreate validates slug format."""
        from app.modules.tenants.schemas import TenantCreate

        # Invalid characters
        with pytest.raises(ValueError, match="minusculas"):
            TenantCreate(name="Test", slug="Invalid_Slug!")

        # Too short
        with pytest.raises(ValueError, match="3 y 100"):
            TenantCreate(name="Test", slug="ab")

        # Valid slug
        valid = TenantCreate(name="Test", slug="valid-slug-123")
        assert valid.slug == "valid-slug-123"

    def test_tenant_create_validates_name_not_blank(self):
        """Test TenantCreate validates name is not blank."""
        from app.modules.tenants.schemas import TenantCreate

        with pytest.raises(ValueError, match="vacio"):
            TenantCreate(name="   ", slug="valid-slug")

        valid = TenantCreate(name="  Valid Name  ", slug="valid-slug")
        assert valid.name == "Valid Name"

    def test_tenant_create_validates_max_assets(self):
        """Test TenantCreate validates max_assets is positive."""
        from app.modules.tenants.schemas import TenantCreate

        with pytest.raises(ValueError, match="al menos 1"):
            TenantCreate(name="Test", slug="test", max_assets=0)

        with pytest.raises(ValueError, match="al menos 1"):
            TenantCreate(name="Test", slug="test", max_assets=-1)

        valid = TenantCreate(name="Test", slug="test", max_assets=10)
        assert valid.max_assets == 10

    def test_tenant_update_validates_max_assets(self):
        """Test TenantUpdate validates max_assets if provided."""
        from app.modules.tenants.schemas import TenantUpdate

        with pytest.raises(ValueError, match="al menos 1"):
            TenantUpdate(max_assets=0)

        # None is valid (field not being updated)
        valid = TenantUpdate(max_assets=None)
        assert valid.max_assets is None

        # Valid positive value
        valid = TenantUpdate(max_assets=50)
        assert valid.max_assets == 50

    def test_tenant_update_validates_name_not_blank(self):
        """TenantUpdate rejects a blank name and strips a valid one."""
        from app.modules.tenants.schemas import TenantUpdate

        with pytest.raises(ValueError, match="vacio"):
            TenantUpdate(name="   ")

        assert TenantUpdate(name="  Valid Name  ").name == "Valid Name"

    def test_tenant_settings_defaults(self):
        """Test TenantSettings has correct defaults."""
        from app.modules.tenants.schemas import TenantSettings, ScanLimits

        settings = TenantSettings()
        assert settings.timezone == "Europe/Madrid"
        assert settings.severity_threshold == "medium"
        assert settings.scan_schedule == "0 2 * * *"
        assert isinstance(settings.scan_limits, ScanLimits)
        assert settings.scan_limits.daily_max == 5
        assert settings.scan_limits.concurrent_max == 1


class TestTenantService:
    """Test tenant service functions."""

    def test_generate_slug_normalizes_name(self):
        """Test _generate_slug normalizes various inputs."""
        from app.modules.tenants.service import _generate_slug

        # Basic case
        assert _generate_slug("Test Tenant") == "test-tenant"

        # With accents
        assert _generate_slug("Tëst Ténánt") == "test-tenant"

        # With special chars
        assert _generate_slug("Test @ Company!") == "test-company"

        # Multiple spaces
        assert _generate_slug("Test    Tenant") == "test-tenant"

    def test_generate_slug_invalid_name(self):
        """Test _generate_slug raises error for invalid names."""
        from app.modules.tenants.service import _generate_slug, TenantError

        with pytest.raises(TenantError):
            _generate_slug("!!!@#$%")

    def test_plan_to_max_assets(self):
        """Test plan to max_assets mapping."""
        from app.modules.tenants.service import _plan_to_max_assets, TenantError

        assert _plan_to_max_assets("free") == 10
        assert _plan_to_max_assets("starter") == 25
        assert _plan_to_max_assets("pro") == 100
        assert _plan_to_max_assets("enterprise") == 500

        with pytest.raises(TenantError):
            _plan_to_max_assets("invalid_plan")

    @pytest.mark.asyncio
    async def test_is_slug_taken_true(self):
        """Test _is_slug_taken returns True when slug exists."""
        from app.modules.tenants import service

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 1  # Slug exists
        mock_db.execute.return_value = mock_result

        is_taken = await service._is_slug_taken(mock_db, "existing-slug")

        assert is_taken is True

    @pytest.mark.asyncio
    async def test_is_slug_taken_false(self):
        """Test _is_slug_taken returns False when slug doesn't exist."""
        from app.modules.tenants import service

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 0  # Slug doesn't exist
        mock_db.execute.return_value = mock_result

        is_taken = await service._is_slug_taken(mock_db, "new-slug")

        assert is_taken is False

    @pytest.mark.asyncio
    async def test_get_tenant_by_id_found(self):
        """Test getting existing tenant by ID."""
        from app.modules.tenants import service

        mock_tenant = MagicMock()
        mock_tenant.id = uuid4()
        mock_tenant.name = "Found Tenant"

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        tenant = await service.get_tenant_by_id(tenant_id=mock_tenant.id, db=mock_db)

        assert tenant == mock_tenant
        assert tenant.name == "Found Tenant"

    @pytest.mark.asyncio
    async def test_get_tenant_by_id_not_found(self):
        """Test getting non-existent tenant returns None."""
        from app.modules.tenants import service

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_result

        tenant = await service.get_tenant_by_id(tenant_id=uuid4(), db=mock_db)

        assert tenant is None

    @pytest.mark.asyncio
    async def test_update_tenant_not_found(self):
        """Test updating non-existent tenant fails."""
        from app.modules.tenants import service
        from app.core.exceptions import TenantError

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = mock_result

        from app.modules.tenants.schemas import TenantUpdate

        data = TenantUpdate(name="New Name")

        with pytest.raises(TenantError) as exc_info:
            await service.update_tenant(
                tenant_id=uuid4(), data=data, db=mock_db, redis=AsyncMock()
            )

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_deactivate_tenant_already_inactive(self):
        """Test deactivating already inactive tenant fails."""
        from app.modules.tenants import service
        from app.core.exceptions import TenantError

        mock_tenant = MagicMock()
        mock_tenant.is_active = False

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        with pytest.raises(TenantError) as exc_info:
            await service.deactivate_tenant(
                tenant_id=uuid4(), db=mock_db, redis=AsyncMock()
            )

        assert exc_info.value.status_code == 409

    @pytest.mark.asyncio
    async def test_update_tenant_plan_updates_max_assets(self):
        """Test updating plan auto-updates max_assets."""
        from app.modules.tenants import service

        mock_tenant = MagicMock()
        mock_tenant.id = uuid4()
        mock_tenant.plan = "free"
        mock_tenant.max_assets = 10

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        from app.modules.tenants.schemas import TenantUpdate

        data = TenantUpdate(plan="pro")

        updated = await service.update_tenant(
            tenant_id=mock_tenant.id,
            data=data,
            db=mock_db,
            redis=AsyncMock(),
        )

        assert updated.plan == "pro"
        assert updated.max_assets == 100  # pro plan limit

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("data_kwargs", "taken_slugs", "expected_slug"),
        [
            pytest.param(
                {"name": "Test", "slug": "mi-tenant"},
                set(),
                "mi-tenant",
                id="explicit-slug",
            ),
            pytest.param(
                {"name": "Acme Corp"}, set(), "acme-corp", id="auto-generated-slug"
            ),
            pytest.param(
                {"name": "Acme Corp"},
                {"acme-corp"},
                "acme-corp-2",
                id="slug-collision-suffix",
            ),
        ],
    )
    async def test_create_tenant_resolves_slug(
        self, data_kwargs, taken_slugs, expected_slug
    ):
        """Explicit slugs are kept; otherwise the slug is generated from the name, with a suffix on collision."""
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantCreate

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock()
        mock_db.refresh = AsyncMock()

        async def is_taken(db, slug):
            return slug in taken_slugs

        with patch.object(
            service, "_is_slug_taken", new_callable=AsyncMock
        ) as mock_is_slug:
            mock_is_slug.side_effect = is_taken

            data = TenantCreate(**data_kwargs)
            result = await service.create_tenant(data=data, db=mock_db)

            assert result.slug == expected_slug

    @pytest.mark.asyncio
    async def test_create_tenant_slug_taken(self):
        """Test creating tenant with taken slug raises error."""
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantCreate
        from app.core.exceptions import TenantError

        mock_db = MagicMock(spec=AsyncSession)

        with patch.object(
            service, "_is_slug_taken", new_callable=AsyncMock
        ) as mock_is_slug:
            mock_is_slug.return_value = True

            data = TenantCreate(name="Test", slug="mi-tenant")
            with pytest.raises(TenantError) as exc_info:
                await service.create_tenant(data=data, db=mock_db)

            assert exc_info.value.status_code == 409

    @pytest.mark.asyncio
    async def test_create_tenant_plan_maps_max_assets(self):
        """Test creating tenant maps plan to max_assets."""
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantCreate

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock()
        mock_db.refresh = AsyncMock()

        with patch.object(
            service, "_is_slug_taken", new_callable=AsyncMock
        ) as mock_is_slug:
            mock_is_slug.return_value = False

            data = TenantCreate(name="Pro Tenant", plan="pro")
            result = await service.create_tenant(data=data, db=mock_db)

            assert result.max_assets == 100

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("data_kwargs", "detail_fragment"),
        [
            pytest.param(
                {"max_assets": 999999}, "excede el límite", id="exceeds-plan-limit"
            ),
            # Changing to "starter" (limit 25) but setting max_assets=50
            pytest.param(
                {"plan": "starter", "max_assets": 50},
                "starter",
                id="plan-change-exceeds-new-limit",
            ),
        ],
    )
    async def test_update_tenant_max_assets_over_limit_raises(
        self, data_kwargs, detail_fragment
    ):
        """max_assets above the applicable plan limit raises a 422 naming the limit."""
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantUpdate
        from app.core.exceptions import TenantError

        mock_tenant = MagicMock()
        mock_tenant.id = uuid4()
        mock_tenant.plan = "free"
        mock_tenant.max_assets = 10

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        data = TenantUpdate(**data_kwargs)

        with pytest.raises(TenantError) as exc_info:
            await service.update_tenant(
                tenant_id=mock_tenant.id,
                data=data,
                db=mock_db,
                redis=AsyncMock(),
            )

        assert exc_info.value.status_code == 422
        assert detail_fragment in str(exc_info.value.detail)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("current_plan", "current_max", "data_kwargs", "expected_plan", "expected_max"),
        [
            pytest.param(
                "free", 10, {"max_assets": 5}, None, 5, id="within-plan-limit"
            ),
            pytest.param(
                "starter", 25, {"max_assets": 25}, None, 25, id="at-plan-limit"
            ),
            pytest.param(
                "free",
                10,
                {"plan": "pro", "max_assets": 80},
                "pro",
                80,
                id="plan-change-within-new-limit",
            ),
        ],
    )
    async def test_update_tenant_max_assets_accepted(
        self, current_plan, current_max, data_kwargs, expected_plan, expected_max
    ):
        """max_assets within the (possibly changed) plan limit is accepted."""
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantUpdate

        mock_tenant = MagicMock()
        mock_tenant.id = uuid4()
        mock_tenant.plan = current_plan
        mock_tenant.max_assets = current_max

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_db.flush = AsyncMock()
        mock_db.refresh = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        data = TenantUpdate(**data_kwargs)

        updated = await service.update_tenant(
            tenant_id=mock_tenant.id,
            data=data,
            db=mock_db,
            redis=AsyncMock(),
        )

        if expected_plan is not None:
            assert updated.plan == expected_plan
        assert updated.max_assets == expected_max

    @pytest.mark.asyncio
    async def test_list_tenants_active_only_default(self):
        """Test listing tenants returns active only by default."""
        from app.modules.tenants import service

        mock_t1 = MagicMock()
        mock_t2 = MagicMock()

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_t1, mock_t2]
        mock_db.execute.return_value = mock_result

        tenants = await service.list_tenants(db=mock_db)

        assert len(tenants) == 2

        called_stmt = mock_db.execute.call_args[0][0]
        compiled = " ".join(
            str(called_stmt.compile(compile_kwargs={"literal_binds": True}))
            .lower()
            .split()
        )
        assert " where " in compiled, f"Expected WHERE clause in SQL: {compiled}"
        where_clause = compiled.split(" where ", 1)[1]
        assert "is_active" in where_clause
        assert "true" in where_clause

    @pytest.mark.asyncio
    async def test_list_tenants_pagination(self):
        """Test listing tenants applies pagination and caps limit at 200."""
        from app.modules.tenants import service

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.execute = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute.return_value = mock_result

        await service.list_tenants(db=mock_db, offset=0, limit=2)

        called_stmt = mock_db.execute.call_args[0][0]
        assert called_stmt._offset_clause.value == 0
        assert called_stmt._limit_clause.value == 2

        # Limit above 200 MUST be capped at 200
        await service.list_tenants(db=mock_db, offset=0, limit=10_000)
        capped_stmt = mock_db.execute.call_args[0][0]
        assert capped_stmt._limit_clause.value == 200


class TestTenantResponseSchema:
    """Test TenantResponse schema."""

    def test_tenant_response_from_attributes(self):
        """Test TenantResponse can be created from ORM object."""
        from app.modules.tenants.schemas import TenantResponse, TenantSettings
        from datetime import datetime
        from uuid import UUID

        # Simulate ORM object
        class MockTenant:
            id = UUID("12345678-1234-1234-1234-123456789abc")
            name = "Test Tenant"
            slug = "test-tenant"
            plan = "pro"
            is_active = True
            max_assets = 100
            settings = None  # Should use default
            created_at = datetime.now()
            updated_at = datetime.now()

        response = TenantResponse.model_validate(MockTenant())
        assert response.name == "Test Tenant"
        assert response.slug == "test-tenant"
        assert isinstance(response.settings, TenantSettings)

    def test_tenant_response_settings_default_if_none(self):
        """Test settings_default_if_none validator."""
        from app.modules.tenants.schemas import TenantResponse

        # Test the validator directly
        result = TenantResponse.settings_default_if_none(None)
        assert result == {}

        result = TenantResponse.settings_default_if_none({"key": "value"})
        assert result == {"key": "value"}


class TestUpdateTenantTokenRevocation:
    """Test that update_tenant revokes tokens on deactivation transition."""

    @pytest.mark.asyncio
    async def test_update_tenant_deactivate_revokes_tokens(self):
        """update_tenant con is_active=True→False llama a revocacion de tokens."""
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantUpdate
        from uuid import uuid4

        tenant_id = uuid4()
        mock_tenant = MagicMock()
        mock_tenant.id = tenant_id
        mock_tenant.is_active = True

        user1 = uuid4()
        user2 = uuid4()
        mock_db = MagicMock(spec=AsyncSession)
        mock_db.flush = AsyncMock()
        mock_db.refresh = AsyncMock()
        mock_db.execute = AsyncMock()
        mock_scalar_result = MagicMock()
        mock_scalar_result.all.return_value = [user1, user2]
        mock_db.scalars = AsyncMock(return_value=mock_scalar_result)

        mock_redis = AsyncMock()

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        data = TenantUpdate(is_active=False)

        with (
            patch.object(
                service, "_revoke_all_user_tokens_for_tenant", new_callable=AsyncMock
            ) as mock_revoke_refresh,
            patch(
                "app.modules.tenants.service.revoke_all_user_access_tokens",
                new_callable=AsyncMock,
            ) as mock_revoke_access,
        ):
            await service.update_tenant(
                tenant_id=tenant_id, data=data, db=mock_db, redis=mock_redis
            )

            mock_revoke_refresh.assert_awaited_once_with(tenant_id, mock_db)
            assert mock_revoke_access.await_count == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("initially_active", "data_kwargs"),
        [
            # already inactive, is_active=False again
            pytest.param(False, {"is_active": False}, id="deactivate-already-inactive"),
            # inactive -> active (reactivation)
            pytest.param(False, {"is_active": True}, id="reactivate"),
            # no is_active in the patch at all
            pytest.param(True, {"plan": "pro"}, id="patch-without-is-active"),
        ],
    )
    async def test_update_tenant_without_token_revocation(
        self, initially_active, data_kwargs
    ):
        """update_tenant NO revoca tokens cuando no hay desactivacion efectiva del tenant."""
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantUpdate
        from uuid import uuid4

        tenant_id = uuid4()
        mock_tenant = MagicMock()
        mock_tenant.id = tenant_id
        mock_tenant.is_active = initially_active
        mock_tenant.plan = "free"
        mock_tenant.max_assets = 10

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.flush = AsyncMock()
        mock_db.refresh = AsyncMock()
        mock_db.execute = AsyncMock()
        mock_db.scalars = AsyncMock(return_value=[])

        mock_redis = AsyncMock()

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        data = TenantUpdate(**data_kwargs)

        with (
            patch.object(
                service, "_revoke_all_user_tokens_for_tenant", new_callable=AsyncMock
            ) as mock_revoke_refresh,
            patch(
                "app.modules.tenants.service.revoke_all_user_access_tokens",
                new_callable=AsyncMock,
            ) as mock_revoke_access,
        ):
            await service.update_tenant(
                tenant_id=tenant_id, data=data, db=mock_db, redis=mock_redis
            )

            mock_revoke_refresh.assert_not_awaited()
            mock_revoke_access.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_update_tenant_reactivate_does_not_reenable_manually_deactivated_users(
        self,
    ):
        """update_tenant con reactivación NO reactiva usuarios desactivados manualmente.

        Security fix (issue #132): When a tenant is reactivated, individual user states
        must NOT be affected. Users that were manually deactivated before tenant suspension
        must remain deactivated to preserve security principles (least privilege, audit trail).
        """
        from app.modules.tenants import service
        from app.modules.tenants.schemas import TenantUpdate
        from uuid import uuid4

        tenant_id = uuid4()
        mock_tenant = MagicMock()
        mock_tenant.id = tenant_id
        mock_tenant.is_active = False  # inactivo, se va a reactivar

        mock_db = MagicMock(spec=AsyncSession)
        mock_db.flush = AsyncMock()
        mock_db.refresh = AsyncMock()
        mock_db.execute = AsyncMock()

        mock_redis = AsyncMock()

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_tenant
        mock_db.execute.return_value = mock_result

        data = TenantUpdate(is_active=True)

        await service.update_tenant(
            tenant_id=tenant_id, data=data, db=mock_db, redis=mock_redis
        )

        # Verify that db.execute ran (fetching tenant) and NEVER compiled an UPDATE users
        execute_calls = mock_db.execute.call_args_list
        assert (
            len(execute_calls) >= 1
        ), "Expected at least 1 db.execute call to load tenant"
        compiled_sqls = [
            str(call.args[0].compile()).lower()
            for call in execute_calls
            if call.args and hasattr(call.args[0], "compile")
        ]
        assert not any(
            sql.lstrip().startswith("update users") for sql in compiled_sqls
        ), f"Bulk UPDATE users must not run on tenant reactivation; got: {compiled_sqls}"
