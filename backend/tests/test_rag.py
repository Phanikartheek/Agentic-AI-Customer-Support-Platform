"""Tests for Module 4 RAG chunking, embeddings, reranking, evaluation, and RBAC."""

import asyncio
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import get_db
from app.llm.gateway import ProviderFailure, TemporaryFailure
from app.main import create_app
from app.rag.chunker import chunk_text, clean_text, content_sha256
from app.rag.corpus import SHOPEASE_KNOWLEDGE_DOCUMENTS
from app.rag.embeddings import DeterministicHashEmbeddingProvider, GeminiEmbeddingProvider
from app.rag.service import RetrievedChunk, format_citations, rerank_candidates
from scripts.evaluate_rag import compute_retrieval_metrics, run_offline_corpus_eval


def test_text_cleaning_hashing_and_overlap_chunking() -> None:
    raw = "  ShopEase\r\nReturn\x00 Policy  \n\n\n\nElectronics have   a 7-day window.  "
    cleaned = clean_text(raw)
    assert "\x00" not in cleaned
    assert "\r" not in cleaned
    assert "\n\n\n" not in cleaned
    assert content_sha256(cleaned) == content_sha256(cleaned)

    long_text = " ".join(f"policyword{i}" for i in range(180))
    chunks = chunk_text(long_text, chunk_size_tokens=80, overlap_tokens=20)
    assert len(chunks) >= 3
    assert [c.index for c in chunks] == list(range(len(chunks)))
    # Verify overlap between adjacent chunks
    first_tail = set(chunks[0].content.split()[-10:])
    second_head = set(chunks[1].content.split()[:20])
    assert len(first_tail & second_head) > 0


def test_gemini_embedding_provider_batching_retries_and_errors() -> None:
    async def _run() -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            assert request.headers.get("x-goog-api-key") == "AIzaTest"
            if calls == 1:
                return httpx.Response(429, json={"error": {"message": "rate limited"}})
            import json

            req_body = json.loads(request.content.decode("utf-8"))
            count = len(req_body["requests"])
            return httpx.Response(
                200,
                json={"embeddings": [{"values": [0.1] * 768} for _ in range(count)]},
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        provider = GeminiEmbeddingProvider(
            api_key="AIzaTest",
            dimensions=768,
            batch_size=2,
            max_retries=1,
            client=client,
        )
        vecs = await provider.embed_texts(["doc1", "doc2", "doc3"])
        await client.aclose()
        assert len(vecs) == 3
        assert all(len(v) == 768 for v in vecs)
        assert calls == 3  # 1 retry + 2 batches

        # Invalid dimension rejected
        bad_dim_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"embeddings": [{"values": [0.1] * 128}]})
            )
        )
        bad_dim = GeminiEmbeddingProvider(api_key="AIzaTest", dimensions=768, client=bad_dim_client)
        with pytest.raises(ProviderFailure):
            await bad_dim.embed_texts(["hello"])
        await bad_dim_client.aclose()

        # Exhausted 503 raises TemporaryFailure
        err_client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
        err_prov = GeminiEmbeddingProvider(api_key="AIzaTest", max_retries=0, client=err_client)
        with pytest.raises(TemporaryFailure):
            await err_prov.embed_texts(["hello"])
        await err_client.aclose()

    asyncio.run(_run())


def test_reranker_relevance_filtering_and_citations() -> None:
    doc_id = uuid.uuid4()
    c1 = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_id,
        title="ShopEase Return Policy",
        doc_type="return_policy",
        version=2,
        chunk_index=0,
        content="Electronics have a 7-day return window from delivery.",
        semantic_score=0.82,
        lexical_score=0.60,
        combined_score=0.0,
    )
    c2 = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_id,
        title="Unrelated",
        doc_type="faq",
        version=1,
        chunk_index=1,
        content="Completely unrelated shipping notice.",
        semantic_score=0.10,
        lexical_score=0.0,
        combined_score=0.0,
    )
    ranked = rerank_candidates("electronics return window", [c2, c1], min_score=0.25, top_k=5)
    assert len(ranked) == 1
    assert ranked[0].title == "ShopEase Return Policy"

    citations = format_citations(ranked)
    assert citations[0]["version"] == 2
    assert citations[0]["doc_type"] == "return_policy"
    assert "7-day" in citations[0]["excerpt"]


def test_stop_word_filtering_and_min_relevance_threshold_015() -> None:
    doc_id = uuid.uuid4()
    policy_chunk = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_id,
        title="ShopEase Return Policy",
        doc_type="return_policy",
        version=1,
        chunk_index=0,
        content="What is the electronics return window? Electronics have a 7-day return window.",
        semantic_score=0.10,
        lexical_score=0.0,
        combined_score=0.0,
    )
    # Stop-word-only or out-of-domain query must not pass min_score=0.15
    assert rerank_candidates("what is the for my", [policy_chunk], min_score=0.15) == []
    assert (
        rerank_candidates("What is the recipe for chocolate cake?", [policy_chunk], min_score=0.15)
        == []
    )

    # Relevant query retains chunk at min_score=0.15 due to domain term overlap
    relevant = rerank_candidates(
        "What is the electronics return window?",
        [policy_chunk],
        min_score=0.15,
    )
    assert len(relevant) == 1
    assert relevant[0].combined_score >= 0.15


def test_subject_filtering_blocks_unrelated_shared_keyword_and_deduplicates_citations() -> None:
    doc_a = uuid.uuid4()
    doc_b = uuid.uuid4()
    warranty_chunk = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_a,
        title="ShopEase Product Care and Warranty FAQ",
        doc_type="product_info",
        version=1,
        chunk_index=0,
        content="Electronics include manufacturer warranty details on the specification sheet.",
        semantic_score=0.35,
        lexical_score=0.20,
        combined_score=0.0,
    )
    # Out-of-domain subject ("lunar", "rover") must not match solely on "warranty"/"policy"
    assert (
        rerank_candidates(
            "What is your lunar rover warranty policy?",
            [warranty_chunk],
            min_score=0.15,
        )
        == []
    )

    # format_citations deduplicates by document_id and drops tangential <70%-of-top chunks
    c1 = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_a,
        title="Gift Wrapping Policy",
        doc_type="policy",
        version=1,
        chunk_index=0,
        content="Gift wrapping costs ₹49 per eligible physical item.",
        semantic_score=0.90,
        lexical_score=0.80,
        combined_score=0.85,
    )
    c1_dup = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_a,
        title="Gift Wrapping Policy",
        doc_type="policy",
        version=1,
        chunk_index=1,
        content="Maximum personalized gift message length is 150 characters.",
        semantic_score=0.80,
        lexical_score=0.60,
        combined_score=0.72,
    )
    c_tangential = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_b,
        title="Unrelated Shipping",
        doc_type="shipping_info",
        version=1,
        chunk_index=0,
        content="Standard delivery takes 3 to 5 business days.",
        semantic_score=0.30,
        lexical_score=0.10,
        combined_score=0.35,
    )
    cits = format_citations([c1, c1_dup, c_tangential])
    assert len(cits) == 1
    assert cits[0]["title"] == "Gift Wrapping Policy"

    # Equivalent duplicate FAQ document is deduplicated even with high score
    doc_dup = uuid.uuid4()
    c_equiv = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_dup,
        title="Gift Wrapping FAQ — Demo Test",
        doc_type="faq",
        version=1,
        chunk_index=0,
        content="Gift wrapping costs ₹49 per eligible physical item at checkout.",
        semantic_score=0.88,
        lexical_score=0.78,
        combined_score=0.83,
    )
    assert len(format_citations([c1, c_equiv])) == 1

    # Genuinely distinct supporting doc >= 85% of top score IS preserved
    doc_c = uuid.uuid4()
    c_distinct = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=doc_c,
        title="Return Policy",
        doc_type="return_policy",
        version=1,
        chunk_index=0,
        content="Electronics have a 7-day return window from actual delivery.",
        semantic_score=0.85,
        lexical_score=0.75,
        combined_score=0.78,
    )
    assert len(format_citations([c1, c_distinct])) == 2


def test_corpus_and_offline_retrieval_evaluation() -> None:
    assert len(SHOPEASE_KNOWLEDGE_DOCUMENTS) >= 6
    metrics = asyncio.run(
        run_offline_corpus_eval(DeterministicHashEmbeddingProvider(dimensions=768), k=3)
    )
    assert metrics["total"] == 16
    assert float(metrics["hit_rate_at_k"]) >= 0.75
    assert float(metrics["mrr"]) >= 0.50

    m = compute_retrieval_metrics([["a", "b"], ["c", "d"]], ["a", "x"], k=2, latencies_ms=[10, 20])
    assert m["hit_rate_at_k"] == 0.5
    assert m["mrr"] == 0.5
    assert m["avg_latency_ms"] == 15.0


def test_knowledge_routes_require_authentication() -> None:
    async def _dummy_db():
        yield None

    app = create_app(settings=Settings(_env_file=None, app_env="test"))
    app.dependency_overrides[get_db] = _dummy_db
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/knowledge/documents",
                json={"title": "Test", "doc_type": "faq", "content": "x" * 30},
            ).status_code
            == 401
        )
        assert (
            client.post("/api/v1/knowledge/search", json={"query": "return policy"}).status_code
            == 401
        )
