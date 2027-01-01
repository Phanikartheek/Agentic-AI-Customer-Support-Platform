"""Text cleaning, hashing, and overlap-aware chunking for ShopEase knowledge documents."""

import hashlib
import re
from dataclasses import dataclass

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")


@dataclass(frozen=True)
class TextChunk:
    """Single cleaned text chunk with deterministic token estimate."""

    index: int
    content: str
    token_count: int


def clean_text(raw_text: str) -> str:
    """Normalize whitespace and strip control characters while preserving paragraphs."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_RE.sub(" ", text)
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(lines).strip()
    return _MULTI_NEWLINE_RE.sub("\n\n", cleaned)


def content_sha256(text: str) -> str:
    """Return deterministic SHA-256 hex digest for duplicate/version detection."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def estimate_tokens(text: str) -> int:
    """Estimate token count conservatively from word count."""
    words = text.split()
    return max(1, int(len(words) * 1.3)) if words else 0


def chunk_text(
    raw_text: str,
    *,
    chunk_size_tokens: int = 300,
    overlap_tokens: int = 50,
) -> list[TextChunk]:
    """Split cleaned text into overlapping word-bounded chunks."""
    cleaned = clean_text(raw_text)
    if not cleaned:
        return []

    words = cleaned.split()
    max_words = max(20, int(chunk_size_tokens / 1.3))
    overlap_words = min(max_words - 1, max(0, int(overlap_tokens / 1.3)))
    step = max(1, max_words - overlap_words)

    chunks: list[TextChunk] = []
    start = 0
    idx = 0
    while start < len(words):
        end = min(len(words), start + max_words)
        segment = " ".join(words[start:end]).strip()
        if segment:
            chunks.append(
                TextChunk(
                    index=idx,
                    content=segment,
                    token_count=estimate_tokens(segment),
                )
            )
            idx += 1
        if end >= len(words):
            break
        start += step
    return chunks
