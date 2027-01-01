"""Pydantic v2 schemas for Knowledge Base ingestion and retrieval endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DocumentIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=255)
    doc_type: str = Field(min_length=2, max_length=32)
    content: str = Field(min_length=20, max_length=100_000)
    source_filename: str | None = Field(default=None, max_length=255)


class DocumentIngestResponse(BaseModel):
    document_id: uuid.UUID
    title: str
    doc_type: str
    version: int
    chunk_count: int
    skipped_duplicate: bool


class DocumentListItem(BaseModel):
    id: uuid.UUID
    title: str
    doc_type: str
    version: int
    source_filename: str | None
    is_active: bool
    chunk_count: int
    created_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentListItem]
    total: int


class KnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    doc_type: str | None = Field(default=None, max_length=32)


class KnowledgeCitationItem(BaseModel):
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


class KnowledgeSearchResponse(BaseModel):
    query: str
    latency_ms: int
    results: list[KnowledgeCitationItem]
    citations: list[dict[str, Any]]
