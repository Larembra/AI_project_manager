from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.project import Project, ProjectDocument
from app.models.user import User
from app.schemas.project import DocumentCreate
from app.utils.permissions import get_member_or_fail, get_member_permissions
from app.utils.audit import log_audit_action
from app.services.chunking import chunk_document
from app.models.document_chunk import DocumentChunk
from sqlalchemy import delete
from app.config import settings
from app.services.embeddings import embed_texts
import logging

logger = logging.getLogger(__name__)


async def create_project_document(db: AsyncSession, project: Project, data: DocumentCreate, user: User) -> ProjectDocument:
    await get_member_or_fail(db, user.id, project.organization_id)
    document = ProjectDocument(project_id=project.id, title=data.title.strip(), content=data.content, category=data.category, author_id=user.id)
    db.add(document)
    await db.flush()
    await _rebuild_document_chunks(db, document)
    await log_audit_action(db, organization_id=project.organization_id, user_id=user.id, action="Создание документа", entity_type="Документ", entity_id=str(document.id), details=f"Создан документ '{document.title}'")
    return document


async def update_project_document(db: AsyncSession, document: ProjectDocument, user: User, changes: dict) -> ProjectDocument:
    project = (await db.execute(select(Project).where(Project.id == document.project_id))).scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="project_not_found")
    member = await get_member_or_fail(db, user.id, project.organization_id)
    permissions = await get_member_permissions(db, member)
    if not permissions.get("is_owner") and document.author_id != user.id:
        raise HTTPException(status_code=403, detail="permission_denied")
    old_content = document.content
    for key in {"title", "content", "category"}:
        value = changes.get(key)
        if value is not None:
            setattr(document, key, value.strip() if key == "title" and isinstance(value, str) else value)
    await db.flush()
    if document.content != old_content:
        await _rebuild_document_chunks(db, document)
    await log_audit_action(db, organization_id=project.organization_id, user_id=user.id, action="Изменение документа", entity_type="Документ", entity_id=str(document.id), details=f"Изменён документ '{document.title}'")
    return document


async def _rebuild_document_chunks(db: AsyncSession, document: ProjectDocument) -> None:
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    chunks = chunk_document(document.content, settings.RAG_CHUNK_MAX_CHARS)
    vectors = None
    try:
        vectors = await embed_texts([chunk.text for chunk in chunks], "RETRIEVAL_DOCUMENT") if chunks else []
    except Exception:
        logger.exception("Не удалось получить эмбеддинги документа %s", document.id)
    for index, chunk in enumerate(chunks, start=1):
        db.add(DocumentChunk(document_id=document.id, project_id=document.project_id, chunk_index=index, content=chunk.text, core_start=chunk.core_start, core_end=chunk.core_end, overlap_left=chunk.overlap_left, overlap_right=chunk.overlap_right))
    await db.flush()
    if vectors is not None:
        for index, vector in enumerate(vectors, start=1):
            await db.execute(text("UPDATE document_chunks SET embedding = CAST(:vector AS vector) WHERE document_id = :document_id AND chunk_index = :chunk_index"), {"vector": str(vector), "document_id": document.id, "chunk_index": index})
