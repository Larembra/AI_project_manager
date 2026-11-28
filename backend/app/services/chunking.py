from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Chunk:
    text: str
    core_start: int
    core_end: int
    overlap_left: int
    overlap_right: int


def _sentences(text: str, offset: int) -> list[tuple[int, int]]:
    try:
        from razdel import sentenize
        return [(offset + item.start, offset + item.stop) for item in sentenize(text)]
    except ImportError:
        parts = re.finditer(r"(?<!т\.е)(?<!г)(?<!руб)(?<!см)(?<=[.!?])\s+", text, re.IGNORECASE)
        result = []
        start = 0
        for match in parts:
            result.append((offset + start, offset + match.start()))
            start = match.end()
        if start < len(text):
            result.append((offset + start, offset + len(text)))
        return result


def chunk_document(content: str, max_chars: int = 1500) -> list[Chunk]:
    if max_chars < 1 or not content.strip():
        return []
    paragraphs = [(m.start(), m.end()) for m in re.finditer(r"[^\n]+(?:\n+|$)", content) if m.group().strip()]
    cores: list[tuple[int, int]] = []
    start = end = None
    def flush():
        nonlocal start, end
        if start is not None:
            cores.append((start, end))
            start = end = None
    for a, b in paragraphs:
        if b - a <= max_chars:
            if start is None:
                start, end = a, b
            elif b - start <= max_chars:
                end = b
            else:
                flush()
                start, end = a, b
            continue
        flush()
        sentences = _sentences(content[a:b], a)
        group_start = group_end = None
        for sa, sb in sentences:
            if sb - sa > max_chars:
                if group_start is not None:
                    cores.append((group_start, group_end))
                    group_start = group_end = None
                pos = sa
                while pos < sb:
                    limit = min(sb, pos + max_chars)
                    if limit < sb:
                        boundary = content.rfind(" ", pos, limit)
                        if boundary > pos:
                            limit = boundary
                    cores.append((pos, limit))
                    pos = limit
                    while pos < sb and content[pos].isspace():
                        pos += 1
            elif group_start is None:
                group_start, group_end = sa, sb
            elif sb - group_start <= max_chars:
                group_end = sb
            else:
                cores.append((group_start, group_end))
                group_start, group_end = sa, sb
        if group_start is not None:
            cores.append((group_start, group_end))
    flush()
    result = []
    cap = max(1, int(max_chars * 0.15))
    for index, (a, b) in enumerate(cores):
        left = right = 0
        if index:
            pa, pb = cores[index - 1]
            candidate = content[pa:pb]
            if candidate.strip() and len(candidate) <= cap:
                left = len(candidate)
            else:
                sents = _sentences(candidate, pa)[-2:]
                left = min(cap, pb - (sents[0][0] if sents else pb))
                while left and content[a-left].isspace():
                    left -= 1
        if index + 1 < len(cores):
            na, nb = cores[index + 1]
            candidate = content[na:nb]
            if candidate.strip() and len(candidate) <= cap:
                right = len(candidate)
            else:
                sents = _sentences(candidate, na)[:2]
                right = min(cap, (sents[-1][1] - na) if sents else 0)
                while right and content[b+right-1].isspace():
                    right -= 1
        left = min(left, a)
        right = min(right, len(content)-b)
        result.append(Chunk(content[a-left:b+right], a, b, left, right))
    return result
