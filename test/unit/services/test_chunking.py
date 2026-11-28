from app.services.chunking import chunk_document


def test_chunk_slice_offsets_and_non_overlapping_cores():
    content = "Первый абзац.\n\nВторой абзац с достаточным количеством слов.\nТретий абзац."
    chunks = chunk_document(content, 24)
    for chunk in chunks:
        assert content[chunk.core_start - chunk.overlap_left:chunk.core_end + chunk.overlap_right] == chunk.text
    assert all(left.core_end <= right.core_start for left, right in zip(chunks, chunks[1:]))


def test_empty_and_whitespace_content_produce_no_chunks():
    assert chunk_document("") == []
    assert chunk_document(" \n  \n") == []


def test_long_paragraph_is_split_with_overlap():
    content = "Первое предложение содержит несколько нужных слов. Второе предложение тоже содержит несколько слов. Третье предложение завершает пример."
    chunks = chunk_document(content, 42)
    assert len(chunks) > 1
    assert any(chunk.overlap_left or chunk.overlap_right for chunk in chunks)
    for chunk in chunks:
        assert content[chunk.core_start - chunk.overlap_left:chunk.core_end + chunk.overlap_right] == chunk.text
