"""Verified disruption events + RAG document & pgvector chunk models."""

from datetime import datetime, timezone
from typing import Optional
from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import get_settings
from app.database.session import Base

EMBEDDING_DIM = get_settings().EMBEDDING_DIM


class DisruptionEvent(Base):
    """Structured historical disruption records (verified facts)."""

    __tablename__ = "disruption_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    supplier_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL"), index=True, nullable=True
    )
    region: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(
        String(48), index=True, nullable=False)
    severity: Mapped[str] = mapped_column(
        String(24), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    source_name: Mapped[str] = mapped_column(
        String(120), default="Internal Ops Log", nullable=False)
    verified: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)


class Document(Base):
    """
    Uploaded or ingested unstructured supply-chain documents.
    `content_hash` (SHA-256) prevents duplicate chunking & embedding generation.
    """

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint(
            "uploaded_by", "content_hash",
            name="uq_documents_owner_hash"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(48), default="report", nullable=False)
    source_name: Mapped[str] = mapped_column(
        String(160), default="Uploaded Document", nullable=False)
    file_path: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), default="pending", index=True, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    chunk_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False)
    content_hash: Mapped[str] = mapped_column(
        String(64), index=True, nullable=False)
    uploaded_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        "DocumentChunk", back_populates="document", cascade="all, delete-orphan"
    )


class DocumentChunk(Base):
    """Chunked text + 384-dim Sentence Transformer embedding stored in pgvector."""

    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_estimate: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(
        JSON, default=dict, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(EMBEDDING_DIM), nullable=False)

    document: Mapped["Document"] = relationship(
        "Document", back_populates="chunks")
