"""Scan configuration validation matrix."""

from __future__ import annotations

import pytest

VALID_SCAN_CONFIGS = [
    ("discovery", {"host_discovery": True}),
    ("vulnerability", {"checks": ["baseline"]}),
    ("web", {"paths": ["/"]}),
    ("full", {"host_discovery": True, "checks": ["baseline"], "paths": ["/"]}),
]

INVALID_SCAN_CONFIGS = [
    ("not-a-scan-type", {}, "unknown scan_type 'not-a-scan-type'"),
    (
        "discovery",
        "not-an-object",
        "config must be an object for scan_type 'discovery'",
    ),
    (
        "discovery",
        {"host_discovery": True, "ports": [80]},
        "config.ports is not allowed for scan_type 'discovery'",
    ),
    ("discovery", {}, "config.host_discovery is required for scan_type 'discovery'"),
    (
        "discovery",
        {"host_discovery": "yes"},
        "config.host_discovery must be a boolean for scan_type 'discovery'",
    ),
    ("vulnerability", {}, "config.checks is required for scan_type 'vulnerability'"),
    (
        "vulnerability",
        {"checks": []},
        "config.checks must be a non-empty list of non-empty strings "
        "for scan_type 'vulnerability'",
    ),
    (
        "vulnerability",
        {"checks": ["baseline", ""]},
        "config.checks must be a non-empty list of non-empty strings "
        "for scan_type 'vulnerability'",
    ),
    ("web", {}, "config.paths is required for scan_type 'web'"),
    (
        "web",
        {"paths": []},
        "config.paths must be a non-empty list of paths beginning with '/' "
        "for scan_type 'web'",
    ),
    (
        "web",
        {"paths": ["/ok", "missing-slash"]},
        "config.paths must be a non-empty list of paths beginning with '/' "
        "for scan_type 'web'",
    ),
    (
        "full",
        {"host_discovery": True, "checks": ["baseline"]},
        "config.paths is required for scan_type 'full'",
    ),
]


class TestValidateScanConfig:
    """The semantic frontier for scan config, shared by POST and PATCH."""

    @pytest.mark.parametrize(("scan_type", "config"), VALID_SCAN_CONFIGS)
    def test_valid_config_is_accepted_and_returned(
        self, scan_type: str, config: dict[str, object]
    ) -> None:
        from app.modules.scans.service import _validate_scan_config

        assert _validate_scan_config(scan_type, config) == config

    @pytest.mark.parametrize(("scan_type", "config", "message"), INVALID_SCAN_CONFIGS)
    def test_invalid_config_raises_the_contract_message(
        self, scan_type: str, config: object, message: str
    ) -> None:
        from app.modules.scans.service import _validate_scan_config

        with pytest.raises(ValueError) as excinfo:
            _validate_scan_config(scan_type, config)

        assert str(excinfo.value) == message

    def test_returned_lists_are_copies_not_the_caller_list(self) -> None:
        from app.modules.scans.service import _validate_scan_config

        original = ["baseline"]
        result = _validate_scan_config("vulnerability", {"checks": original})
        original.append("mutated")

        assert result["checks"] == ["baseline"]

    def test_scan_config_error_is_a_value_error_subclass(self) -> None:
        from app.modules.scans.service import ScanConfigError

        assert issubclass(ScanConfigError, ValueError)


# ---------------------------------------------------------------------------
# PR2 part 2 — service unit tests: mocked session + bus, no database.
# ---------------------------------------------------------------------------
