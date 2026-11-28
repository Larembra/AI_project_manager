import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agent.tools.documents import ReadDocumentArgs, SearchDocumentsArgs, read_document_tool, search_documents_tool
from app.agent.safety import mark_untrusted_text


@pytest.mark.asyncio
async def test_read_document_rejects_foreign_project():
    async def execute(_statement):
        return SimpleNamespace(scalar_one_or_none=lambda: None)

    db = SimpleNamespace(execute=execute)
    context = SimpleNamespace(db=db, project_id=uuid.uuid4())
    result = await read_document_tool(context, ReadDocumentArgs(document_id=str(uuid.uuid4())))
    assert result == {"error": "Документ не найден"}


@pytest.mark.asyncio
async def test_read_document_validates_range_and_limit(mocker):
    from app.agent.tools import documents
    from app.models.project import ProjectDocument
    from app.models.document_chunk import DocumentChunk

    doc = ProjectDocument(id=uuid.uuid4(), project_id=uuid.uuid4(), title="Большой", content="x" * 50000)
    chunks = [DocumentChunk(document_id=doc.id, project_id=doc.project_id, chunk_index=i, content=f"часть {i}", core_start=(i-1)*10, core_end=i*10) for i in range(1, 9)]
    doc_result = SimpleNamespace(scalar_one_or_none=lambda: doc)
    chunk_result = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: chunks))
    db = SimpleNamespace(execute=AsyncMock(side_effect=[doc_result, chunk_result]))
    context = SimpleNamespace(db=db, project_id=doc.project_id)
    output = await read_document_tool(context, ReadDocumentArgs(document_id=str(doc.id), chunk_from=1, chunk_to=7))
    assert "Максимальный диапазон" in output["error"]


@pytest.mark.asyncio
async def test_large_document_without_range_returns_chunk_preview():
    from app.agent.tools import documents
    from app.models.project import ProjectDocument
    from app.models.document_chunk import DocumentChunk

    doc = ProjectDocument(id=uuid.uuid4(), project_id=uuid.uuid4(), title="Большой", content="x" * 13000)
    chunks = [DocumentChunk(document_id=doc.id, project_id=doc.project_id, chunk_index=1, content="Начало фрагмента")]
    db = SimpleNamespace(execute=AsyncMock(side_effect=[SimpleNamespace(scalar_one_or_none=lambda: doc), SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: chunks))]))
    context = SimpleNamespace(db=db, project_id=doc.project_id)
    output = await read_document_tool(context, ReadDocumentArgs(document_id=str(doc.id)))
    assert output["total_chunks"] == 1
    assert "Начало фрагмента" in output["preview"]


def test_document_tool_argument_schemas():
    assert SearchDocumentsArgs(query="поиск по содержанию документа").query
    with pytest.raises(ValueError):
        SearchDocumentsArgs(query="я")
    with pytest.raises(ValueError):
        ReadDocumentArgs(document_id="bad", chunk_from=0)


def test_untrusted_document_text_uses_document_source():
    wrapped = mark_untrusted_text("Название документа, чанк 2\nТекст", "document")
    assert wrapped.startswith('<untrusted-data source="document">')
    assert "Текст" in wrapped


@pytest.mark.asyncio
async def test_read_document_range_is_single_source_slice(mocker):
    from app.models.project import ProjectDocument
    from app.models.document_chunk import DocumentChunk

    content = "0123456789ABCDEFGHIJ"
    doc = ProjectDocument(id=uuid.uuid4(), project_id=uuid.uuid4(), title="Тест", content=content)
    chunks = [
        DocumentChunk(document_id=doc.id, project_id=doc.project_id, chunk_index=1, content=content[:12], core_start=0, core_end=10, overlap_left=0, overlap_right=2),
        DocumentChunk(document_id=doc.id, project_id=doc.project_id, chunk_index=2, content=content[8:], core_start=10, core_end=20, overlap_left=2, overlap_right=0),
    ]
    first = SimpleNamespace(scalar_one_or_none=lambda: doc)
    second = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: chunks))
    db = SimpleNamespace(execute=AsyncMock(side_effect=[first, second]))
    context = SimpleNamespace(db=db, project_id=doc.project_id)
    result = await read_document_tool(context, ReadDocumentArgs(document_id=str(doc.id), chunk_from=1, chunk_to=2))
    assert "0123456789ABCDEFGHIJ" in result["untrusted_text"]


@pytest.mark.asyncio
async def test_search_documents_wraps_results_as_untrusted(mocker):
    from app.agent.tools import documents
    mocker.patch.object(documents, "search_chunks", AsyncMock(return_value=[{"document_id": uuid.uuid4(), "title": "Название", "chunk_index": 1, "total_chunks": 1, "content": "Фрагмент"}]))
    context = SimpleNamespace(db=object(), project_id=uuid.uuid4())
    result = await search_documents_tool(context, SearchDocumentsArgs(query="содержимое документа"))
    assert '<untrusted-data source="document">' in result["untrusted_text"]
