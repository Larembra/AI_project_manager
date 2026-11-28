from pydantic import BaseModel, Field
from typing import Literal
from app.agent.tools.registry import tool
from app.agent.safety import mark_untrusted_text
from app.models.project import ProjectDocument
from app.models.document_chunk import DocumentChunk
from app.services.document_search import search_chunks
from app.config import settings
from sqlalchemy import select, func
import uuid


class CreateDocumentArgs(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    category: Literal["specs", "guidelines", "reports", "general"] = "general"


class UpdateDocumentArgs(BaseModel):
    document_id: str = Field(min_length=1, max_length=36)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, max_length=20000)
    category: Literal["specs", "guidelines", "reports", "general"] | None = None


async def _propose(_context, arguments: BaseModel) -> dict:
    return {"status": "pending_confirmation", "args": arguments.model_dump(exclude_none=True)}


@tool("create_document", "Предлагает добавить документ в базу знаний выбранного проекта. Требует подтверждения.", CreateDocumentArgs, "write", lambda context: context.project_id is not None)
async def create_document_tool(context, arguments: CreateDocumentArgs) -> dict:
    return await _propose(context, arguments)


@tool("update_document", "Предлагает изменить документ выбранного проекта. Требует подтверждения.", UpdateDocumentArgs, "write", lambda context: context.project_id is not None)
async def update_document_tool(context, arguments: UpdateDocumentArgs) -> dict:
    return await _propose(context, arguments)


class SearchDocumentsArgs(BaseModel):
    query: str = Field(min_length=3, max_length=300, description="Самодостаточный запрос на русском, без местоимений и ссылок на предыдущие реплики.")


class ReadDocumentArgs(BaseModel):
    document_id: str = Field(min_length=36, max_length=36)
    chunk_from: int | None = Field(default=None, ge=1)
    chunk_to: int | None = Field(default=None, ge=1)


@tool("search_documents", "Ищет фрагменты документов базы знаний выбранного проекта.", SearchDocumentsArgs, "read", lambda context: context.project_id is not None)
async def search_documents_tool(context, arguments: SearchDocumentsArgs) -> dict:
    rows = await search_chunks(context.db, context.project_id, arguments.query, limit=settings.RAG_SEARCH_LIMIT)
    data = [{"document_id": str(row["document_id"]), "title": row["title"], "chunk_index": row["chunk_index"], "total_chunks": row["total_chunks"], "text": row["content"]} for row in rows]
    body = "\n\n".join(f"Документ: {item['title']}, чанк {item['chunk_index']}\n{item['text']}" for item in data)
    return {"results": data, "untrusted_text": mark_untrusted_text(body, "document", settings.AI_TOOL_RESULT_MAX_CHARS)}


@tool("read_document", "Читает документ проекта целиком или диапазон его чанков.", ReadDocumentArgs, "read", lambda context: context.project_id is not None)
async def read_document_tool(context, arguments: ReadDocumentArgs) -> dict:
    try:
        document_id = uuid.UUID(arguments.document_id)
    except ValueError:
        return {"error": "Документ не найден"}
    document = (await context.db.execute(select(ProjectDocument).where(ProjectDocument.id == document_id, ProjectDocument.project_id == context.project_id))).scalar_one_or_none()
    if document is None:
        return {"error": "Документ не найден"}
    chunks = (await context.db.execute(select(DocumentChunk).where(DocumentChunk.document_id == document_id).order_by(DocumentChunk.chunk_index))).scalars().all()
    total = len(chunks)
    if arguments.chunk_from is None and arguments.chunk_to is None:
        if len(document.content) <= settings.RAG_FULL_READ_MAX_CHARS:
            body = f"Документ: {document.title}\n{document.content}"
        else:
            preview = "\n".join(f"{c.chunk_index}: {c.content[:100]}" for c in chunks)
            return {"message": "Укажите диапазон чанков.", "total_chunks": total, "preview": preview}
    else:
        first = arguments.chunk_from or 1
        last = arguments.chunk_to or first
        if first > last or last > total:
            return {"error": f"Диапазон должен быть в пределах 1..{total}"}
        if last - first + 1 > settings.RAG_READ_MAX_CHUNKS:
            return {"error": f"Максимальный диапазон — {settings.RAG_READ_MAX_CHUNKS} чанков"}
        a = chunks[first-1].core_start - chunks[first-1].overlap_left
        b = chunks[last-1].core_end + chunks[last-1].overlap_right
        body = f"Документ: {document.title}, чанки {first}-{last}\n{document.content[a:b]}"
    return {"untrusted_text": mark_untrusted_text(body, "document", settings.AI_TOOL_RESULT_MAX_CHARS)}
