"""Запуск: python -m backend.reindex_documents после установки зависимостей и применения схемы БД."""
import asyncio
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from sqlalchemy import select, text
from app.database import async_session
from app.models.project import ProjectDocument
from app.models.document_chunk import DocumentChunk
from app.services.documents import _rebuild_document_chunks


async def main():
    async with async_session() as db:
        documents = (await db.execute(select(ProjectDocument))).scalars().all()
        for document in documents:
            chunks = (await db.execute(select(DocumentChunk).where(DocumentChunk.document_id == document.id).order_by(DocumentChunk.chunk_index))).scalars().all()
            if not chunks:
                await _rebuild_document_chunks(db, document)
                continue
            missing = [chunk for chunk in chunks if chunk.embedding is None]
            for offset in range(0, len(missing), 100):
                batch = missing[offset:offset + 100]
                from app.services.embeddings import embed_texts
                import logging
                try:
                    vectors = await embed_texts([chunk.content for chunk in batch], "RETRIEVAL_DOCUMENT")
                    for chunk, vector in zip(batch, vectors):
                        await db.execute(text("UPDATE document_chunks SET embedding = CAST(:vector AS vector) WHERE id = :id"), {"vector": str(vector), "id": chunk.id})
                except Exception:
                    logging.getLogger(__name__).exception("Не удалось обработать пакет эмбеддингов документа %s", document.id)
        await db.commit()


if __name__ == "__main__":
    asyncio.run(main())
