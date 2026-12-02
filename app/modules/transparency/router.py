"""Public, unauthenticated transparency log endpoints with IP rate limiting (F05)."""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import select

from app.core.client_ip import get_request_client_ip
from app.dependencies import DBDep, RedisDep
from app.modules.evidence.models import SigningKey
from app.modules.transparency.schemas import (
    ConsistencyProofResponse,
    InclusionProofResponse,
    SignedTreeHeadResponse,
)
from app.modules.transparency.service import TransparencyService

router = APIRouter(prefix="/transparency", tags=["transparency"])

TRANSPARENCY_RATE_LIMIT_MAX = 60
TRANSPARENCY_RATE_LIMIT_WINDOW_SECONDS = 60
_HEX64_PATTERN = r"^[0-9a-f]{64}$"


async def _enforce_ip_rate_limit(request: Request, redis: RedisDep) -> None:
    ip = get_request_client_ip(request)
    ip_hash = hashlib.sha256(ip.encode("utf-8")).hexdigest()[:16]
    key = f"ratelimit:transparency:{ip_hash}"
    pipe_fn = getattr(redis, "pipeline", None)
    pipe = pipe_fn(transaction=True) if callable(pipe_fn) else None
    if pipe is not None and hasattr(pipe, "__aenter__"):
        async with pipe as tx:
            tx.incr(key)
            tx.expire(key, TRANSPARENCY_RATE_LIMIT_WINDOW_SECONDS, nx=True)
            results = await tx.execute()
        count = int(results[0])
    else:
        if pipe is not None and hasattr(pipe, "close"):
            pipe.close()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, TRANSPARENCY_RATE_LIMIT_WINDOW_SECONDS)
    if count > TRANSPARENCY_RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(TRANSPARENCY_RATE_LIMIT_WINDOW_SECONDS)},
        )


@router.get("/head", response_model=SignedTreeHeadResponse)
async def get_latest_tree_head(
    request: Request,
    db: DBDep,
    redis: RedisDep,
) -> SignedTreeHeadResponse:
    """Return the latest Signed Tree Head (public, rate-limited by IP)."""
    await _enforce_ip_rate_limit(request, redis)
    service = TransparencyService()
    head = await service.get_latest_head(db)
    if head is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    key = (
        await db.execute(select(SigningKey).where(SigningKey.key_id == head.key_id))
    ).scalar_one_or_none()
    return SignedTreeHeadResponse(
        tree_size=head.tree_size,
        root_hash=head.root_hash,
        signed_at=head.signed_at,
        signature=head.signature,
        key_id=head.key_id,
        public_key=key.public_key if key else None,
    )


@router.get("/proof/inclusion", response_model=InclusionProofResponse)
async def get_inclusion_proof(
    request: Request,
    db: DBDep,
    redis: RedisDep,
    record_hash: str = Query(..., pattern=_HEX64_PATTERN),
    tree_size: int = Query(..., ge=1),
) -> InclusionProofResponse:
    """Return Merkle inclusion proof for ``record_hash`` in ``tree_size``."""
    await _enforce_ip_rate_limit(request, redis)
    service = TransparencyService()
    proof = await service.get_inclusion_proof(
        db, record_hash=record_hash, tree_size=tree_size
    )
    if proof is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    return InclusionProofResponse(
        record_hash=proof.record_hash,
        tree_size=proof.tree_size,
        leaf_index=proof.leaf_index,
        hashes=proof.hashes,
        root_hash=proof.root_hash,
    )


@router.get("/proof/consistency", response_model=ConsistencyProofResponse)
async def get_consistency_proof(
    request: Request,
    db: DBDep,
    redis: RedisDep,
    first: int = Query(..., ge=1),
    second: int = Query(..., ge=1),
) -> ConsistencyProofResponse:
    """Return Merkle consistency proof between two sealed tree sizes."""
    await _enforce_ip_rate_limit(request, redis)
    if second < first:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="second must be >= first",
        )
    service = TransparencyService()
    proof = await service.get_consistency_proof(db, first=first, second=second)
    if proof is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    return ConsistencyProofResponse(
        first=proof.first,
        second=proof.second,
        first_root=proof.first_root,
        second_root=proof.second_root,
        hashes=proof.hashes,
    )
