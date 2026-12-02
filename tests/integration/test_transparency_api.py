"""Integration tests for public transparency endpoints, rate limit, and CLI (F05 T4)."""

from __future__ import annotations

import base64
import hashlib
import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.modules.evidence.keys import SigningKeyProvider
from app.modules.evidence.service import EvidenceService
from app.modules.transparency.router import (
    TRANSPARENCY_RATE_LIMIT_MAX,
)
from app.modules.transparency.service import TransparencyService

pytestmark = pytest.mark.integration


def _test_provider() -> SigningKeyProvider:
    priv = Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(
        priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    ).decode("ascii")
    return SigningKeyProvider.from_base64(key_id="api-trans-key", private_key_b64=priv_b64)


async def test_public_transparency_endpoints_no_auth_and_validation(
    client: AsyncClient, db_session: AsyncSession, seed_data
) -> None:
    provider = _test_provider()
    ev_service = EvidenceService(provider)
    tr_service = TransparencyService(provider)

    await set_tenant_context(db_session, None, is_superadmin=True)
    await ev_service.ensure_key_registered(db_session)

    h1 = hashlib.sha256(b"pub-1").hexdigest()
    h2 = hashlib.sha256(b"pub-2").hexdigest()
    l1 = await tr_service.append_leaf(db_session, record_hash=h1, evidence_id=uuid.uuid4())
    head1 = await tr_service.seal_tree(db_session)
    await tr_service.append_leaf(db_session, record_hash=h2, evidence_id=uuid.uuid4())
    head2 = await tr_service.seal_tree(db_session)

    # No auth headers!
    head_resp = await client.get("/api/v1/transparency/head")
    assert head_resp.status_code == 200
    assert head_resp.json()["tree_size"] == head2.tree_size
    assert head_resp.json()["root_hash"] == head2.root_hash

    inc_resp = await client.get(
        f"/api/v1/transparency/proof/inclusion?record_hash={h1}&tree_size={head2.tree_size}"
    )
    assert inc_resp.status_code == 200
    assert inc_resp.json()["leaf_index"] == l1.index

    cons_resp = await client.get(
        f"/api/v1/transparency/proof/consistency?first={head1.tree_size}&second={head2.tree_size}"
    )
    assert cons_resp.status_code == 200
    assert cons_resp.json()["first"] == head1.tree_size

    # Missing hash -> 404 without hints
    missing_hash = "f" * 64
    miss_resp = await client.get(
        f"/api/v1/transparency/proof/inclusion?record_hash={missing_hash}&tree_size={head2.tree_size}"
    )
    assert miss_resp.status_code == 404
    assert miss_resp.json()["detail"] == "Not found"

    # Out-of-range parameters -> 422
    bad_inc = await client.get(
        "/api/v1/transparency/proof/inclusion?record_hash=not-hex&tree_size=0"
    )
    assert bad_inc.status_code == 422

    bad_cons = await client.get(
        "/api/v1/transparency/proof/consistency?first=5&second=2"
    )
    assert bad_cons.status_code == 422


async def test_public_transparency_rate_limit(
    client: AsyncClient, db_session: AsyncSession, seed_data
) -> None:
    for _ in range(TRANSPARENCY_RATE_LIMIT_MAX):
        await client.get("/api/v1/transparency/head")

    limited = await client.get("/api/v1/transparency/head")
    assert limited.status_code == 429
