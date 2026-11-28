import uuid
from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, Text, UniqueConstraint, Computed, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from app.config import settings
from pgvector.sqlalchemy import Vector


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_document_index"), Index("ix_document_chunks_project_id", "project_id"), Index("ix_document_chunks_document_index", "document_id", "chunk_index"), Index("ix_document_chunks_tsv", "tsv", postgresql_using="gin"), Index("ix_document_chunks_embedding", "embedding", postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"}))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project_documents.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding = mapped_column(Vector(max(1, min(settings.RAG_EMBEDDING_DIM, 2000))), nullable=True)
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('russian', content)", persisted=True))
    core_start: Mapped[int] = mapped_column(Integer, nullable=False)
    core_end: Mapped[int] = mapped_column(Integer, nullable=False)
    overlap_left: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overlap_right: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
