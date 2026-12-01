"""Asset request/response Pydantic schemas."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest


class TestAssetSchemas:
    """RED tests for app/modules/assets/schemas.py (T3)."""

    def test_asset_response_has_exactly_six_fields(self) -> None:
        from app.modules.assets.schemas import AssetResponse

        fields = set(AssetResponse.model_fields.keys())
        assert fields == {
            "id",
            "type",
            "value",
            "tenant_id",
            "created_at",
            "updated_at",
        }, f"AssetResponse MUST expose exactly six public fields, got {fields!r}"

    def test_asset_response_extra_forbid_rejects_unknown_field(self) -> None:
        from pydantic import ValidationError

        from app.modules.assets.schemas import AssetResponse

        tenant_id = uuid.uuid4()
        with pytest.raises(ValidationError):
            AssetResponse(
                id=uuid.uuid4(),
                type="ip",
                value="1.2.3.4",
                tenant_id=tenant_id,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
                status="active",  # NOT whitelisted
            )

    def test_asset_response_renames_orm_asset_type_to_public_type(self) -> None:
        """AssetResponse.from_orm_instance MUST map asset_type -> 'type'."""
        from app.modules.assets.models import Asset
        from app.modules.assets.schemas import AssetResponse

        orm = Asset(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            value="192.0.2.1",
            asset_type="ip",
        )
        # Bypass DB defaults for the test
        orm.created_at = datetime.now(timezone.utc)
        orm.updated_at = datetime.now(timezone.utc)

        response = AssetResponse.from_orm_instance(orm)
        dumped = response.model_dump(mode="json")
        assert dumped["type"] == "ip"
        assert dumped["value"] == "192.0.2.1"
        assert "asset_type" not in dumped
        assert "status" not in dumped
        assert "asset_metadata" not in dumped
        assert "created_by_user_id" not in dumped
        assert "raw_input" not in dumped

    def test_asset_create_base_rejects_extra_fields(self) -> None:
        from pydantic import ValidationError

        from app.modules.assets.schemas import AssetCreateBase

        with pytest.raises(ValidationError):
            AssetCreateBase(
                tenant_id=uuid.uuid4(),
                value="x",
                bogus_field="reject me",
            )

    def test_asset_create_strips_surrounding_whitespace_from_value(self) -> None:
        from app.modules.assets.schemas import AssetUpdate, IpAssetCreate

        asset = IpAssetCreate(tenant_id=uuid.uuid4(), value="  host  ")
        assert asset.value == "host"

        update = AssetUpdate.model_validate({"value": "  host  "})
        assert update.value == "host"

    def test_asset_create_rejects_a_whitespace_only_value(self) -> None:
        from pydantic import ValidationError

        from app.modules.assets.schemas import AssetUpdate, IpAssetCreate

        with pytest.raises(ValidationError):
            IpAssetCreate(tenant_id=uuid.uuid4(), value="   ")

        with pytest.raises(ValidationError):
            AssetUpdate.model_validate({"value": "   "})

    def test_asset_update_uses_partial_pattern(self) -> None:
        from pydantic import ValidationError

        from app.modules.assets.schemas import AssetUpdate

        # Both fields optional, extra rejected.
        u = AssetUpdate()
        assert u.type is None and u.value is None

        u2 = AssetUpdate(type="ip", value="192.0.2.5")
        assert u2.type == "ip"
        assert u2.value == "192.0.2.5"

        with pytest.raises(ValidationError):
            AssetUpdate(unknown_field="nope")

    def test_asset_create_request_is_discriminated_union(self) -> None:
        """Discriminated union MUST reject payloads whose ``type`` doesn't match
        the chosen schema branch."""
        from pydantic import ValidationError

        from app.modules.assets.schemas import AssetCreateRequest, IpAssetCreate

        # Building via the concrete type works.
        ok = IpAssetCreate(
            tenant_id=uuid.uuid4(),
            value="192.0.2.7",
            type="ip",
        )
        assert ok.type == "ip"

        # Wrong discriminator literal must fail.
        with pytest.raises(ValidationError):
            IpAssetCreate(
                tenant_id=uuid.uuid4(),
                value="192.0.2.7",
                type="hostname",  # not "ip"
            )

        # AssetType Literal exists with exactly six values.
        import typing

        from app.modules.assets.schemas import AssetType

        asset_type_values = typing.get_args(AssetType)
        for expected in (
            "ip",
            "domain",
            "hostname",
            "web_app",
            "subnet",
            "cloud_resource",
        ):
            assert (
                expected in asset_type_values
            ), f"AssetType MUST contain {expected!r}; got {asset_type_values!r}"
        assert len(asset_type_values) == 6

        # Ensure AssetCreateRequest is iterable over the six branches.
        # AssetCreateRequest is ``Annotated[Union[...], Field(...)]`` whose
        # outer __args__ has length 1 (the Union). Use typing.get_args to
        # peel off Annotated + Union layers and recover the six branches.
        import typing as _typing

        outer = _typing.get_args(AssetCreateRequest)
        assert len(outer) >= 1
        union = outer[0]
        branches = _typing.get_args(union)
        assert len(branches) == 6, (
            f"AssetCreateRequest MUST have 6 discriminated branches, "
            f"got {len(branches)}: {branches!r}"
        )


# ---------------------------------------------------------------------------
# T10.3 — Service unit tests (AsyncMock for AsyncSession and EventBus)
