from dataclasses import dataclass
from io import BytesIO

from app.domain.source_chunk import ParserErrorCode


@dataclass(frozen=True)
class ParsedSourceUnit:
    unit_key: str
    text: str
    location: dict[str, object]
    status: str
    error_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class TextChunk:
    text: str
    char_start: int
    char_end: int


def failed_document_unit() -> list[ParsedSourceUnit]:
    return [
        ParsedSourceUnit(
            unit_key="document",
            text="",
            location={"document": True},
            status="failed",
            error_codes=(ParserErrorCode.INVALID_FILE.value,),
        )
    ]


def chunk_text(text: str, max_chars: int = 2400, overlap: int = 160) -> list[TextChunk]:
    if max_chars <= 0 or overlap < 0 or overlap >= max_chars:
        raise ValueError("Chunk size and overlap are invalid")
    if not text:
        return []

    chunks: list[TextChunk] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start + max_chars // 2, end), text.rfind(" ", start + max_chars // 2, end))
            if boundary > start:
                end = boundary
        chunks.append(TextChunk(text=text[start:end], char_start=start, char_end=end))
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def buffer_bytes(content: bytes) -> BytesIO:
    return BytesIO(content)
