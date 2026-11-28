from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.embeddings import embed_texts
import logging

logger = logging.getLogger(__name__)


async def search_chunks(db: AsyncSession, project_id, query_text: str, query_embedding=None, limit: int = 6):
    """Выполняет полнотекстовый поиск и при наличии эмбеддинга объединяет топ-20 результатов через Reciprocal Rank Fusion."""
    limit = max(1, min(limit, 8))
    if query_embedding is None:
        try:
            query_embedding = (await embed_texts([query_text], "RETRIEVAL_QUERY"))[0]
        except Exception:
            logger.exception("Не удалось получить эмбеддинг поискового запроса")
    if query_embedding is None:
        sql = text("""WITH q AS (SELECT websearch_to_tsquery('russian', :query) AS ts), f AS (
            SELECT c.id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv, q.ts) DESC) AS rf
            FROM document_chunks c CROSS JOIN q WHERE c.project_id=:project_id AND q.ts IS NOT NULL AND c.tsv @@ q.ts
            ORDER BY ts_rank_cd(c.tsv, q.ts) DESC LIMIT 20)
            SELECT c.id, c.document_id, d.title, c.chunk_index,
            (SELECT count(*) FROM document_chunks allc WHERE allc.document_id=c.document_id) AS total_chunks, c.content
            FROM f JOIN document_chunks c ON c.id=f.id JOIN project_documents d ON d.id=c.document_id
            ORDER BY 1.0/(60+f.rf) DESC LIMIT :limit""")
        params = {"query": query_text, "project_id": project_id, "limit": limit}
    else:
        sql = text("""WITH q AS (SELECT websearch_to_tsquery('russian', :query) AS ts),
            v AS (SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:embedding AS vector)) rv FROM document_chunks
            WHERE project_id=:project_id AND embedding IS NOT NULL ORDER BY embedding <=> CAST(:embedding AS vector) LIMIT 20),
            f AS (SELECT c.id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv,q.ts) DESC) rf FROM document_chunks c CROSS JOIN q
            WHERE c.project_id=:project_id AND q.ts IS NOT NULL AND c.tsv @@ q.ts ORDER BY ts_rank_cd(c.tsv,q.ts) DESC LIMIT 20),
            r AS (SELECT coalesce(v.id,f.id) id, coalesce(1.0/(60+v.rv),0)+coalesce(1.0/(60+f.rf),0) score FROM v FULL OUTER JOIN f ON v.id=f.id)
            SELECT c.id,c.document_id,d.title,c.chunk_index,(SELECT count(*) FROM document_chunks allc WHERE allc.document_id=c.document_id) total_chunks,c.content
            FROM r JOIN document_chunks c ON c.id=r.id JOIN project_documents d ON d.id=c.document_id ORDER BY r.score DESC LIMIT :limit""")
        params = {"query": query_text, "embedding": str(query_embedding), "project_id": project_id, "limit": limit}
    result = await db.execute(sql, params)
    return [dict(row._mapping) for row in result]
