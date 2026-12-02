"""SQLAlchemy models for the public Certificate-Transparency-style log (F05)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TransparencyLogState(Base):
    """Single-row lockable state for gap-free sequential leaf indexing."""

    __tablename__ = "transparency_log_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    next_index: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)


class TransparencyLeaf(Base):
    """Global append-only Merkle leaf (contains only record_hash, zero tenant PII)."""

    __tablename__ = "transparency_leaves"
    __mapper_args__ = {"eager_defaults": True}

    index: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    leaf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, unique=True
    )
    appended_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class TransparencyTreeHead(Base):
    """Signed Tree Head (STH) sealing the Merkle root at a given ``tree_size``."""

    __tablename__ = "transparency_tree_heads"
    __mapper_args__ = {"eager_defaults": True}

    tree_size: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    root_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    signature: Mapped[str] = mapped_column(String(128), nullable=False)
    key_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("signing_keys.key_id"), nullable=False
    )
