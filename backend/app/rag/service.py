"""Knowledge document ingestion, versioning, hybrid pgvector+FTS retrieval, and reranking."""

import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.knowledge import Document, DocumentChunk, Embedding
from app.rag.chunker import chunk_text, clean_text, content_sha256
from app.rag.embeddings import (
    DeterministicHashEmbeddingProvider,
    EmbeddingProvider,
    GeminiEmbeddingProvider,
)

logger = logging.getLogger("supportiq.rag")

ALLOWED_DOC_TYPES = {
    "return_policy",
    "refund_policy",
    "shipping_info",
    "cancellation_policy",
    "product_info",
    "faq",
    "support_procedure",
    "policy",
}


@dataclass(frozen=True)
class RetrievedChunk:
    """Traceable retrieved knowledge chunk with hybrid and rerank scores."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    doc_type: str
    version: int
    chunk_index: int
    content: str
    semantic_score: float
    lexical_score: float
    combined_score: float


@dataclass(frozen=True)
class IngestionResult:
    """Outcome of document ingestion or re-indexing."""

    document_id: uuid.UUID
    title: str
    doc_type: str
    version: int
    chunk_count: int
    skipped_duplicate: bool


def _model_key(embedder: EmbeddingProvider) -> str:
    """Never truncate provider identifiers into colliding vector spaces."""
    if not 1 <= len(embedder.model_name) <= 64:
        raise ValueError("Embedding model identifier must be 1 to 64 characters.")
    return embedder.model_name


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Return GeminiEmbeddingProvider when configured, else offline deterministic embedder."""
    if settings.llm_enabled and settings.gemini_api_key is not None:
        return GeminiEmbeddingProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model_name=settings.gemini_embedding_model_id,
            dimensions=settings.rag_embedding_dimensions,
        )
    return DeterministicHashEmbeddingProvider(dimensions=settings.rag_embedding_dimensions)


_STOP_WORDS = {
    "a",
    "an",
    "the",
    "is",
    "are",
    "was",
    "were",
    "what",
    "when",
    "where",
    "who",
    "how",
    "why",
    "can",
    "could",
    "do",
    "does",
    "did",
    "for",
    "of",
    "on",
    "in",
    "to",
    "with",
    "my",
    "your",
    "our",
    "this",
    "that",
    "it",
    "be",
    "have",
    "has",
}


_GENERIC_SUPPORT_TERMS = {
    "policy",
    "policies",
    "warranty",
    "warranties",
    "return",
    "returns",
    "refund",
    "refunds",
    "cost",
    "price",
    "much",
    "many",
    "maximum",
    "minimum",
    "length",
    "window",
    "general",
    "explain",
    "tell",
    "about",
    "details",
    "information",
    "info",
    "shopease",
    "product",
    "products",
    "item",
    "items",
    "order",
    "orders",
    "eligible",
    "eligibility",
    "days",
    "day",
    "get",
    "take",
    "long",
    "time",
}


def _clean_tokens(text: str) -> set[str]:
    return {
        t.strip(".,?!:;()[]\"'").lower() for t in text.split() if len(t.strip(".,?!:;()[]\"'")) > 1
    }


def _subject_terms(query: str) -> set[str]:
    return {
        t for t in _clean_tokens(query) if t not in _STOP_WORDS and t not in _GENERIC_SUPPORT_TERMS
    }


def _matches_subject(subject_terms: set[str], title: str, content: str) -> bool:
    if not subject_terms:
        return True
    haystack_tokens = _clean_tokens(f"{title} {content}")
    for term in subject_terms:
        stem = term[:5] if len(term) >= 5 else term
        if term in haystack_tokens or any(tok.startswith(stem) for tok in haystack_tokens):
            return True
    return False


def _lexical_overlap(query: str, text: str) -> float:
    q_terms = {t for t in _clean_tokens(query) if t not in _STOP_WORDS}
    if not q_terms:
        return 0.0
    t_terms = _clean_tokens(text)
    return len(q_terms & t_terms) / len(q_terms)


def rerank_candidates(
    query: str,
    candidates: list[RetrievedChunk],
    *,
    min_score: float = 0.25,
    top_k: int = 5,
) -> list[RetrievedChunk]:
    """Combine semantic + lexical overlap scores, filter below min_score, and sort."""
    subject = _subject_terms(query)
    reranked: list[RetrievedChunk] = []
    for item in candidates:
        if (
            subject
            and item.semantic_score < 0.72
            and not _matches_subject(subject, item.title, item.content)
        ):
            continue
        overlap = _lexical_overlap(query, item.content)
        boosted = round(0.70 * item.semantic_score + 0.15 * item.lexical_score + 0.15 * overlap, 4)
        if boosted < min_score:
            continue
        reranked.append(
            RetrievedChunk(
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                title=item.title,
                doc_type=item.doc_type,
                version=item.version,
                chunk_index=item.chunk_index,
                content=item.content,
                semantic_score=round(item.semantic_score, 4),
                lexical_score=round(max(item.lexical_score, overlap), 4),
                combined_score=boosted,
            )
        )
    reranked.sort(key=lambda c: c.combined_score, reverse=True)
    return reranked[:top_k]


async def ingest_document(
    db: AsyncSession,
    *,
    title: str,
    doc_type: str,
    content: str,
    uploaded_by: uuid.UUID,
    embedder: EmbeddingProvider,
    source_filename: str | None = None,
    chunk_size_tokens: int = 300,
    overlap_tokens: int = 50,
) -> IngestionResult:
    """Validate, clean, deduplicate, version, chunk, embed, and persist a knowledge document."""
    clean_title = title.strip()
    clean_type = doc_type.strip().lower()
    if not clean_title:
        raise ValueError("Document title must not be empty.")
    if clean_type not in ALLOWED_DOC_TYPES:
        raise ValueError(f"Unsupported doc_type '{doc_type}'.")

    cleaned_body = clean_text(content)
    if len(cleaned_body) < 20:
        raise ValueError("Document content must contain at least 20 non-whitespace characters.")

    digest = content_sha256(cleaned_body)

    # Serialize duplicate detection and version allocation for one logical document.
    await db.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(clean_type), func.hashtext(clean_title)))
    )
    existing_active = await db.scalar(
        select(Document)
        .where(
            Document.title == clean_title,
            Document.doc_type == clean_type,
            Document.is_active.is_(True),
        )
        .order_by(Document.version.desc())
        .limit(1)
    )
    if existing_active is not None:
        first_chunk_meta = await db.scalar(
            select(DocumentChunk.metadata_json)
            .join(Embedding, Embedding.chunk_id == DocumentChunk.id)
            .where(
                DocumentChunk.document_id == existing_active.id,
                DocumentChunk.chunk_index == 0,
                Embedding.model_name == _model_key(embedder),
            )
            .limit(1)
        )
        if isinstance(first_chunk_meta, dict) and first_chunk_meta.get("sha256") == digest:
            cnt = await db.scalar(
                select(func.count())
                .select_from(DocumentChunk)
                .where(DocumentChunk.document_id == existing_active.id)
            )
            return IngestionResult(
                document_id=existing_active.id,
                title=existing_active.title,
                doc_type=existing_active.doc_type,
                version=existing_active.version,
                chunk_count=int(cnt or 0),
                skipped_duplicate=True,
            )

    max_ver = await db.scalar(
        select(func.max(Document.version)).where(
            Document.title == clean_title,
            Document.doc_type == clean_type,
        )
    )
    next_version = int(max_ver or 0) + 1

    if max_ver is not None:
        await db.execute(
            update(Document)
            .where(
                Document.title == clean_title,
                Document.doc_type == clean_type,
                Document.is_active.is_(True),
            )
            .values(is_active=False)
        )

    chunks = chunk_text(
        cleaned_body, chunk_size_tokens=chunk_size_tokens, overlap_tokens=overlap_tokens
    )
    if not chunks:
        raise ValueError("Document produced zero chunks after cleaning.")

    vectors = await embedder.embed_texts(
        [c.content for c in chunks], task_type="RETRIEVAL_DOCUMENT"
    )
    if len(vectors) != len(chunks):
        raise RuntimeError("Embedding count mismatch.")

    doc = Document(
        title=clean_title,
        doc_type=clean_type,
        version=next_version,
        source_filename=source_filename,
        is_active=True,
        uploaded_by=uploaded_by,
    )
    db.add(doc)
    await db.flush()

    for chunk, vec in zip(chunks, vectors, strict=True):
        if len(vec) != 768:
            raise ValueError(f"Expected 768-dim vector for pgvector column, got {len(vec)}.")
        chunk_row = DocumentChunk(
            document_id=doc.id,
            chunk_index=chunk.index,
            content=chunk.content,
            token_count=chunk.token_count,
            metadata_json={
                "sha256": digest,
                "title": clean_title,
                "doc_type": clean_type,
                "version": next_version,
            },
        )
        db.add(chunk_row)
        await db.flush()
        db.add(
            Embedding(
                chunk_id=chunk_row.id,
                model_name=_model_key(embedder),
                embedding=vec,
            )
        )

    await db.flush()
    return IngestionResult(
        document_id=doc.id,
        title=doc.title,
        doc_type=doc.doc_type,
        version=doc.version,
        chunk_count=len(chunks),
        skipped_duplicate=False,
    )


async def reindex_document(
    db: AsyncSession,
    *,
    document_id: uuid.UUID,
    embedder: EmbeddingProvider,
) -> IngestionResult | None:
    """Re-embed all existing chunks of a document using the configured embedding provider."""
    doc = await db.get(Document, document_id)
    if doc is None:
        return None
    chunks = (
        await db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
        )
    ).all()
    if not chunks:
        return IngestionResult(doc.id, doc.title, doc.doc_type, doc.version, 0, False)

    vectors = await embedder.embed_texts(
        [c.content for c in chunks], task_type="RETRIEVAL_DOCUMENT"
    )
    for chunk_row, vec in zip(chunks, vectors, strict=True):
        if len(vec) != 768:
            raise ValueError(f"Expected 768-dim vector, got {len(vec)}.")
        existing_emb = await db.scalar(select(Embedding).where(Embedding.chunk_id == chunk_row.id))
        if existing_emb is not None:
            existing_emb.embedding = vec
            existing_emb.model_name = _model_key(embedder)
        else:
            db.add(
                Embedding(
                    chunk_id=chunk_row.id,
                    model_name=_model_key(embedder),
                    embedding=vec,
                )
            )
    await db.flush()
    return IngestionResult(doc.id, doc.title, doc.doc_type, doc.version, len(chunks), False)


async def delete_document(
    db: AsyncSession, *, document_id: uuid.UUID, hard_delete: bool = False
) -> bool:
    """Deactivate or permanently remove a knowledge document."""
    doc = await db.get(Document, document_id)
    if doc is None:
        return False
    if hard_delete:
        await db.delete(doc)
    else:
        doc.is_active = False
    await db.flush()
    return True


async def retrieve_chunks(
    db: AsyncSession,
    *,
    query: str,
    embedder: EmbeddingProvider,
    top_k: int = 5,
    min_score: float = 0.25,
    doc_type: str | None = None,
) -> tuple[list[RetrievedChunk], int]:
    """Perform hybrid pgvector + PostgreSQL FTS retrieval with CPU reranking and logging."""
    t0 = time.perf_counter()
    cleaned_query = clean_text(query)
    if not cleaned_query:
        return [], 0

    query_vecs = await embedder.embed_texts([cleaned_query], task_type="RETRIEVAL_QUERY")
    q_vec = query_vecs[0]

    semantic_expr = (1.0 - Embedding.embedding.cosine_distance(q_vec)).label("semantic_score")
    ts_query = func.plainto_tsquery("english", cleaned_query)
    lexical_expr = func.ts_rank_cd(DocumentChunk.search_tsv, ts_query).label("lexical_score")

    stmt = (
        select(
            DocumentChunk.id,
            Document.id.label("document_id"),
            Document.title,
            Document.doc_type,
            Document.version,
            DocumentChunk.chunk_index,
            DocumentChunk.content,
            semantic_expr,
            lexical_expr,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .join(Embedding, Embedding.chunk_id == DocumentChunk.id)
        .where(Document.is_active.is_(True), Embedding.model_name == _model_key(embedder))
    )
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type.strip().lower())

    candidate_limit = max(top_k * 4, 20)
    rows = (await db.execute(stmt.order_by(semantic_expr.desc()).limit(candidate_limit))).all()

    candidates = [
        RetrievedChunk(
            chunk_id=r.id,
            document_id=r.document_id,
            title=r.title,
            doc_type=r.doc_type,
            version=r.version,
            chunk_index=r.chunk_index,
            content=r.content,
            semantic_score=max(0.0, float(r.semantic_score or 0.0)),
            lexical_score=min(1.0, max(0.0, float(r.lexical_score or 0.0))),
            combined_score=0.0,
        )
        for r in rows
    ]
    results = rerank_candidates(cleaned_query, candidates, min_score=min_score, top_k=top_k)
    latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
    logger.info(
        "rag_retrieval_completed",
        extra={
            "latency_ms": latency_ms,
            "candidates": len(candidates),
            "returned": len(results),
            "top_score": results[0].combined_score if results else 0.0,
        },
    )
    return results, latency_ms


def _content_similarity(a: str, b: str) -> float:
    ta = {t for t in _clean_tokens(a) if t not in _STOP_WORDS}
    tb = {t for t in _clean_tokens(b) if t not in _STOP_WORDS}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def format_citations(chunks: list[RetrievedChunk]) -> list[dict[str, Any]]:
    """Serialize deduplicated supporting chunks into traceable citation objects."""
    if not chunks:
        return []
    top_score = max(c.combined_score for c in chunks)
    min_rel = top_score * 0.85
    seen_docs: set[uuid.UUID] = set()
    kept_contents: list[str] = []
    citations: list[dict[str, Any]] = []
    for c in chunks:
        if c.combined_score < min_rel or c.document_id in seen_docs:
            continue
        if any(_content_similarity(c.content, prev) >= 0.60 for prev in kept_contents):
            continue
        seen_docs.add(c.document_id)
        kept_contents.append(c.content)
        citations.append(
            {
                "document_id": str(c.document_id),
                "title": c.title,
                "doc_type": c.doc_type,
                "version": c.version,
                "chunk_index": c.chunk_index,
                "score": c.combined_score,
                "excerpt": c.content[:240],
            }
        )
    return citations
