"""Knowledge base management and hybrid retrieval endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.dependencies.authorization import require_admin
from app.models.knowledge import Document, DocumentChunk
from app.models.user import User
from app.rag.service import (
    build_embedding_provider,
    delete_document,
    format_citations,
    ingest_document,
    reindex_document,
    retrieve_chunks,
)
from app.schemas.knowledge import (
    DocumentIngestRequest,
    DocumentIngestResponse,
    DocumentListItem,
    DocumentListResponse,
    KnowledgeCitationItem,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.post(
    "/documents",
    response_model=DocumentIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_knowledge_document(
    payload: DocumentIngestRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentIngestResponse:
    """Ingest or version a ShopEase knowledge document (admin only)."""
    embedder = build_embedding_provider(settings)
    try:
        res = await ingest_document(
            db,
            title=payload.title,
            doc_type=payload.doc_type,
            content=payload.content,
            uploaded_by=admin.id,
            embedder=embedder,
            source_filename=payload.source_filename,
            chunk_size_tokens=settings.rag_chunk_size_tokens,
            overlap_tokens=settings.rag_chunk_overlap_tokens,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        aclose = getattr(embedder, "aclose", None)
        if aclose is not None:
            await aclose()

    return DocumentIngestResponse(
        document_id=res.document_id,
        title=res.title,
        doc_type=res.doc_type,
        version=res.version,
        chunk_count=res.chunk_count,
        skipped_duplicate=res.skipped_duplicate,
    )


@router.get("/documents", response_model=DocumentListResponse)
async def list_knowledge_documents(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    active_only: Annotated[bool, Query()] = True,
) -> DocumentListResponse:
    """List knowledge base documents with chunk counts (admin only)."""
    stmt = (
        select(
            Document,
            func.count(DocumentChunk.id).label("chunk_count"),
        )
        .outerjoin(DocumentChunk, DocumentChunk.document_id == Document.id)
        .group_by(Document.id)
        .order_by(Document.created_at.desc())
    )
    if active_only:
        stmt = stmt.where(Document.is_active.is_(True))
    rows = (await db.execute(stmt)).all()
    items = [
        DocumentListItem(
            id=doc.id,
            title=doc.title,
            doc_type=doc.doc_type,
            version=doc.version,
            source_filename=doc.source_filename,
            is_active=doc.is_active,
            chunk_count=int(cnt),
            created_at=doc.created_at,
        )
        for doc, cnt in rows
    ]
    return DocumentListResponse(items=items, total=len(items))


@router.post("/documents/{document_id}/reindex", response_model=DocumentIngestResponse)
async def reindex_knowledge_document(
    document_id: UUID,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentIngestResponse:
    """Re-embed all chunks of an existing document (admin only)."""
    embedder = build_embedding_provider(settings)
    try:
        res = await reindex_document(db, document_id=document_id, embedder=embedder)
    finally:
        aclose = getattr(embedder, "aclose", None)
        if aclose is not None:
            await aclose()
    if res is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentIngestResponse(
        document_id=res.document_id,
        title=res.title,
        doc_type=res.doc_type,
        version=res.version,
        chunk_count=res.chunk_count,
        skipped_duplicate=res.skipped_duplicate,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_200_OK)
async def remove_knowledge_document(
    document_id: UUID,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    hard_delete: Annotated[bool, Query()] = False,
) -> dict[str, str]:
    """Deactivate or remove a knowledge document (admin only)."""
    ok = await delete_document(db, document_id=document_id, hard_delete=hard_delete)
    if not ok:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"status": "deleted" if hard_delete else "deactivated", "document_id": str(document_id)}


@router.post("/search", response_model=KnowledgeSearchResponse)
async def search_knowledge_base(
    payload: KnowledgeSearchRequest,
    _user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> KnowledgeSearchResponse:
    """Run hybrid semantic + full-text search with reranking and traceable citations."""
    embedder = build_embedding_provider(settings)
    try:
        chunks, latency_ms = await retrieve_chunks(
            db,
            query=payload.query,
            embedder=embedder,
            top_k=payload.top_k,
            min_score=settings.rag_min_relevance_score,
            doc_type=payload.doc_type,
        )
    finally:
        aclose = getattr(embedder, "aclose", None)
        if aclose is not None:
            await aclose()

    return KnowledgeSearchResponse(
        query=payload.query,
        latency_ms=latency_ms,
        results=[
            KnowledgeCitationItem(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                title=c.title,
                doc_type=c.doc_type,
                version=c.version,
                chunk_index=c.chunk_index,
                content=c.content,
                semantic_score=c.semantic_score,
                lexical_score=c.lexical_score,
                combined_score=c.combined_score,
            )
            for c in chunks
        ],
        citations=format_citations(chunks),
    )
