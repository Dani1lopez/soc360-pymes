"""Scan event payloads and request/response Pydantic schemas."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.event_schemas import (
    BaseEvent,
    ScanCreatedEvent,
    ScanDeletedEvent,
    ScanUpdatedEvent,
)
from app.modules.scans.models import Scan


class TestScanEventSchemas:
    """The three Scans CRUD events, on the shared BaseEvent envelope."""

    @staticmethod
    def _envelope() -> dict[str, object]:
        return {"event_id": uuid.uuid4(), "tenant_id": uuid.uuid4()}

    def test_scan_events_inherit_the_base_envelope(self) -> None:
        for event_cls in (ScanCreatedEvent, ScanUpdatedEvent, ScanDeletedEvent):
            assert issubclass(event_cls, BaseEvent)

    def test_scan_created_event_carries_the_definition_payload(self) -> None:
        event = ScanCreatedEvent(
            **self._envelope(),
            scan_id=uuid.uuid4(),
            asset_id=uuid.uuid4(),
            name="weekly",
            type="discovery",
            status="pending",
            config={"host_discovery": True},
            created_at=datetime.now(UTC),
        )

        assert event.event_type == "scan.created"
        assert event.type == "discovery"
        assert event.status == "pending"
        assert event.config == {"host_discovery": True}

    def test_scan_updated_event_carries_changed_fields(self) -> None:
        event = ScanUpdatedEvent(
            **self._envelope(),
            scan_id=uuid.uuid4(),
            changed_fields=["name", "config"],
        )

        assert event.event_type == "scan.updated"
        assert event.changed_fields == ["name", "config"]

    def test_scan_deleted_event_carries_scan_id(self) -> None:
        scan_id = uuid.uuid4()

        event = ScanDeletedEvent(**self._envelope(), scan_id=scan_id)

        assert event.event_type == "scan.deleted"
        assert event.scan_id == scan_id

    def test_scan_created_event_rejects_an_unknown_scan_type(self) -> None:
        with pytest.raises(ValidationError):
            ScanCreatedEvent(
                **self._envelope(),
                scan_id=uuid.uuid4(),
                asset_id=uuid.uuid4(),
                name="weekly",
                type="not-a-scan-type",
                status="pending",
                config=None,
                created_at=datetime.now(UTC),
            )


class TestScanSchemas:
    """The public Scans API contract: discriminated create, partial update, whitelist."""

    @staticmethod
    def _body() -> dict[str, object]:
        return {
            "tenant_id": uuid.uuid4(),
            "asset_id": uuid.uuid4(),
            "name": "weekly",
        }

    @pytest.mark.parametrize(
        ("scan_type", "config"),
        [
            ("discovery", {"host_discovery": True}),
            ("vulnerability", {"checks": ["baseline"]}),
            ("web", {"paths": ["/"]}),
            ("full", {"host_discovery": True, "checks": ["baseline"], "paths": ["/"]}),
        ],
    )
    def test_scan_create_accepts_each_of_the_four_types(
        self, scan_type: str, config: dict[str, object]
    ) -> None:
        from pydantic import TypeAdapter

        from app.modules.scans.schemas import ScanCreateRequest

        request = TypeAdapter(ScanCreateRequest).validate_python(
            {**self._body(), "type": scan_type, "config": config}
        )

        assert request.type == scan_type

    def test_scan_create_rejects_an_unknown_type(self) -> None:
        from pydantic import TypeAdapter, ValidationError

        from app.modules.scans.schemas import ScanCreateRequest

        with pytest.raises(ValidationError):
            TypeAdapter(ScanCreateRequest).validate_python(
                {**self._body(), "type": "not-a-scan-type", "config": {}}
            )

    def test_scan_create_body_rejects_unknown_keys(self) -> None:
        from pydantic import TypeAdapter, ValidationError

        from app.modules.scans.schemas import ScanCreateRequest

        with pytest.raises(ValidationError):
            TypeAdapter(ScanCreateRequest).validate_python(
                {
                    **self._body(),
                    "type": "discovery",
                    "config": {"host_discovery": True},
                    "status": "pending",
                }
            )

    def test_scan_update_rejects_identity_and_lifecycle_fields(self) -> None:
        from pydantic import ValidationError

        from app.modules.scans.schemas import ScanUpdate

        for forbidden in (
            "tenant_id",
            "asset_id",
            "status",
            "started_at",
            "completed_at",
        ):
            with pytest.raises(ValidationError):
                ScanUpdate.model_validate({forbidden: "anything"})

    def test_scan_update_accepts_a_partial_body(self) -> None:
        from app.modules.scans.schemas import ScanUpdate

        update = ScanUpdate.model_validate({"name": "renamed"})

        assert update.name == "renamed"
        assert update.type is None
        assert update.config is None

    def test_scan_create_strips_surrounding_whitespace_from_name(self) -> None:
        from pydantic import TypeAdapter

        from app.modules.scans.schemas import ScanCreateRequest

        request = TypeAdapter(ScanCreateRequest).validate_python(
            {
                **self._body(),
                "name": "  demo  ",
                "type": "vulnerability",
                "config": {"checks": ["baseline"]},
            }
        )

        assert request.name == "demo"

    def test_scan_create_rejects_a_whitespace_only_name(self) -> None:
        from pydantic import TypeAdapter, ValidationError

        from app.modules.scans.schemas import ScanCreateRequest

        with pytest.raises(ValidationError):
            TypeAdapter(ScanCreateRequest).validate_python(
                {
                    **self._body(),
                    "name": "   ",
                    "type": "vulnerability",
                    "config": {"checks": ["baseline"]},
                }
            )

    def test_vulnerability_create_strips_check_entries_and_service_rejects_empty(
        self,
    ) -> None:
        """H5: whitespace-only checks entries are stripped at the boundary;
        the service (not the schema) still owns the emptiness rejection."""
        from pydantic import TypeAdapter

        from app.modules.scans.schemas import ScanCreateRequest
        from app.modules.scans.service import _validate_scan_config

        request = TypeAdapter(ScanCreateRequest).validate_python(
            {
                **self._body(),
                "type": "vulnerability",
                "config": {"checks": ["  "]},
            }
        )

        assert request.config.checks == [""]

        with pytest.raises(ValueError) as excinfo:
            _validate_scan_config("vulnerability", request.config.model_dump())

        assert str(excinfo.value) == (
            "config.checks must be a non-empty list of non-empty strings "
            "for scan_type 'vulnerability'"
        )

    def test_scan_response_exposes_exactly_the_twelve_public_fields(self) -> None:
        from app.modules.scans.schemas import ScanResponse

        assert set(ScanResponse.model_fields) == {
            "id",
            "tenant_id",
            "asset_id",
            "name",
            "type",
            "status",
            "config",
            "started_at",
            "completed_at",
            "failure_reason",
            "created_at",
            "updated_at",
        }

    def test_scan_response_exposes_the_failure_reason_of_a_failed_scan(self) -> None:
        from app.modules.scans.schemas import ScanResponse

        orm = Scan(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            asset_id=uuid.uuid4(),
            name="nightly",
            scan_type="vulnerability",
            status="failed",
            config={"checks": ["ftp-vsftpd-backdoor"]},
            failure_reason="target_not_allowed",
        )
        orm.created_at = datetime.now(UTC)
        orm.updated_at = datetime.now(UTC)

        assert (
            ScanResponse.from_orm_instance(orm).failure_reason == "target_not_allowed"
        )

    def test_scan_response_renames_orm_scan_type_to_public_type(self) -> None:
        from app.modules.scans.schemas import ScanResponse

        orm = Scan(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            asset_id=uuid.uuid4(),
            name="weekly",
            scan_type="discovery",
            status="pending",
            config={"host_discovery": True},
        )
        # Bypass DB defaults for the test: these are populated on INSERT.
        orm.created_at = datetime.now(UTC)
        orm.updated_at = datetime.now(UTC)

        response = ScanResponse.from_orm_instance(orm)
        dumped = response.model_dump(mode="json")

        assert dumped["type"] == "discovery"
        assert dumped["status"] == "pending"
        assert "scan_type" not in dumped
