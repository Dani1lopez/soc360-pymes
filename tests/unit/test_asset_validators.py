"""Asset field validators (pure unit tests, no database)."""

from __future__ import annotations

import pytest


class TestAssetValidators:
    """Validator contract for ``_validate_asset_value`` in app/modules/assets/service.py.

    Exact canonical outputs and exact 422 messages are checked per case so that
    every asset type keeps its happy and sad path.
    """

    @pytest.mark.parametrize(
        ("asset_type", "value", "expected"),
        [
            pytest.param("ip", "192.0.2.42", "192.0.2.42", id="ipv4-canonical"),
            pytest.param("ip", "2001:0db8::1", "2001:db8::1", id="ipv6-canonicalized"),
            pytest.param(
                "subnet",
                "192.168.0.5/24",
                "192.168.0.0/24",
                id="subnet-host-bits-dropped",
            ),
            pytest.param(
                "cloud_resource",
                "arn:aws:s3:::my-bucket",
                "arn:aws:s3:::my-bucket",
                id="arn-simple",
            ),
            pytest.param(
                "domain",
                "Example.COM.",
                "example.com",
                id="domain-lowercased-trailing-dot",
            ),
            pytest.param("domain", "EXAMPLE.COM", "example.com", id="domain-uppercase"),
            pytest.param(
                "hostname",
                "App.Example.COM",
                "app.example.com",
                id="hostname-mixed-case",
            ),
            pytest.param(
                "hostname",
                "app.example.com",
                "app.example.com",
                id="hostname-already-lowercase",
            ),
            pytest.param(
                "subnet",
                "192.168.0.0/24",
                "192.168.0.0/24",
                id="subnet-network-address",
            ),
            pytest.param(
                "subnet",
                "192.168.0.5/24",
                "192.168.0.0/24",
                id="subnet-host-bits-dropped-again",
            ),
            pytest.param(
                "cloud_resource",
                "arn:aws:ec2:us-east-1:123456789012:instance/i-abcd1234",
                "arn:aws:ec2:us-east-1:123456789012:instance/i-abcd1234",
                id="arn-full-region-account",
            ),
        ],
    )
    def test_validate_asset_value_canonicalizes(
        self, asset_type: str, value: str, expected: str
    ) -> None:
        from app.modules.assets.service import _validate_asset_value

        assert _validate_asset_value(asset_type, value) == expected

    @pytest.mark.parametrize(
        ("asset_type", "value", "message"),
        [
            pytest.param(
                "ip",
                "999.999.999.1",
                "value must be a valid IPv4 or IPv6 address",
                id="ip-out-of-range",
            ),
            pytest.param(
                "ip",
                "not-an-ip",
                "value must be a valid IPv4 or IPv6 address",
                id="ip-garbage",
            ),
            pytest.param(
                "subnet",
                "192.168.0.0/40",
                "value must be a valid CIDR",
                id="subnet-prefix-out-of-range",
            ),
            pytest.param(
                "subnet",
                "192.168.0.0/abc",
                "value must be a valid CIDR",
                id="subnet-garbage-prefix",
            ),
            pytest.param(
                "cloud_resource",
                "arn:aws:s3::us-west-2",
                "value must be a valid ARN",
                id="arn-missing-resource",
            ),
            pytest.param(
                "domain",
                "-bad-.com",
                "value must be a valid FQDN",
                id="domain-leading-dash-label",
            ),
            pytest.param(
                "domain",
                "espacio .com",
                "value must be a valid FQDN",
                id="domain-embedded-space",
            ),
            pytest.param(
                "hostname",
                "bad host",
                "value must be a valid hostname",
                id="hostname-embedded-space",
            ),
            pytest.param(
                "web_app",
                "ftp://x",
                "value must be a valid http(s) URL",
                id="web-app-ftp-scheme",
            ),
            pytest.param(
                "cloud_resource",
                "arn:aws:s3:::",
                "value must be a valid ARN",
                id="arn-empty-resource",
            ),
        ],
    )
    def test_validate_asset_value_rejects_with_exact_message(
        self, asset_type: str, value: str, message: str
    ) -> None:
        from app.modules.assets.service import _validate_asset_value

        with pytest.raises(ValueError) as exc_info:
            _validate_asset_value(asset_type, value)
        assert str(exc_info.value) == message
