"""Fixtures shared by the HTTP API tests."""

import pytest


@pytest.fixture
async def dispatcher(tenant_client):
    """Replace the scan dispatcher with a fake that records every dispatch."""
    from app.modules.scans.dispatch import get_scan_dispatcher

    class Fake:
        def __init__(self) -> None:
            self.calls: list = []
            self.fail = False

        async def dispatch(self, scan_id, tenant_id):
            self.calls.append((scan_id, tenant_id))
            if self.fail:
                raise RuntimeError("unavailable")

    fake = Fake()
    tenant_client.app.dependency_overrides[get_scan_dispatcher] = lambda: fake
    yield fake
    tenant_client.app.dependency_overrides.pop(get_scan_dispatcher, None)
