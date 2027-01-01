"""Retrieval evaluation dataset and Recall@K / Hit Rate@K / MRR calculator for SupportIQ."""

import asyncio
import json
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rag.chunker import chunk_text  # noqa: E402
from app.rag.corpus import SHOPEASE_KNOWLEDGE_DOCUMENTS  # noqa: E402
from app.rag.embeddings import DeterministicHashEmbeddingProvider, EmbeddingProvider  # noqa: E402
from app.rag.service import RetrievedChunk, rerank_candidates  # noqa: E402


@dataclass(frozen=True)
class RetrievalEvalCase:
    """Single retrieval evaluation query with expected document type."""

    case_id: str
    query: str
    expected_doc_type: str


RETRIEVAL_EVAL_DATASET: tuple[RetrievalEvalCase, ...] = (
    RetrievalEvalCase("r01", "What is the return window for electronics?", "return_policy"),
    RetrievalEvalCase("r02", "Are digital products or e-books returnable?", "return_policy"),
    RetrievalEvalCase("r03", "What happens if my product arrives damaged?", "return_policy"),
    RetrievalEvalCase("r04", "How many days is the return window for clothing?", "return_policy"),
    RetrievalEvalCase(
        "r05", "How long does refund settlement take after approval?", "refund_policy"
    ),
    RetrievalEvalCase("r06", "Can an AI assistant approve my refund?", "refund_policy"),
    RetrievalEvalCase("r07", "What are the different refund statuses?", "refund_policy"),
    RetrievalEvalCase("r08", "How many days does standard delivery take?", "shipping_info"),
    RetrievalEvalCase("r09", "How fast is express metro shipping?", "shipping_info"),
    RetrievalEvalCase("r10", "How do I track a shipped order?", "shipping_info"),
    RetrievalEvalCase("r11", "Can I cancel an order after it has shipped?", "cancellation_policy"),
    RetrievalEvalCase(
        "r12", "How long for a cancelled prepaid order refund?", "cancellation_policy"
    ),
    RetrievalEvalCase("r13", "Where can I find electronics warranty details?", "product_info"),
    RetrievalEvalCase("r14", "Where are clothing and footwear sizing charts?", "product_info"),
    RetrievalEvalCase("r15", "When does SupportIQ escalate to a human agent?", "support_procedure"),
    RetrievalEvalCase(
        "r16", "What do support agents do with escalated tickets?", "support_procedure"
    ),
)


def compute_retrieval_metrics(
    ranked_doc_types: list[list[str]],
    expected_doc_types: list[str],
    *,
    k: int = 3,
    latencies_ms: list[int] | None = None,
) -> dict[str, float | int | None]:
    """Compute Recall@K, Hit Rate@K, MRR, and latency stats."""
    total = len(expected_doc_types)
    if total == 0:
        return {"total": 0, "hit_rate_at_k": None, "recall_at_k": None, "mrr": None}

    hits = 0
    rr_sum = 0.0
    for retrieved, expected in zip(ranked_doc_types, expected_doc_types, strict=True):
        top = retrieved[:k]
        if expected in top:
            hits += 1
            rank = top.index(expected) + 1
            rr_sum += 1.0 / rank

    avg_lat = round(sum(latencies_ms) / len(latencies_ms), 2) if latencies_ms else None
    return {
        "total": total,
        "k": k,
        "hits": hits,
        "hit_rate_at_k": round(hits / total, 4),
        "recall_at_k": round(hits / total, 4),
        "mrr": round(rr_sum / total, 4),
        "avg_latency_ms": avg_lat,
    }


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


async def run_offline_corpus_eval(
    embedder: EmbeddingProvider | None = None, *, k: int = 3
) -> dict[str, float | int | None]:
    """Evaluate chunking + embedding + reranking over the ShopEase corpus in-memory."""
    emb = embedder or DeterministicHashEmbeddingProvider(dimensions=768)
    corpus_chunks: list[tuple[RetrievedChunk, list[float]]] = []

    for doc in SHOPEASE_KNOWLEDGE_DOCUMENTS:
        doc_id = uuid.uuid5(uuid.NAMESPACE_DNS, doc["title"])
        for ch in chunk_text(doc["content"], chunk_size_tokens=120, overlap_tokens=20):
            vec = (await emb.embed_texts([ch.content], task_type="RETRIEVAL_DOCUMENT"))[0]
            corpus_chunks.append(
                (
                    RetrievedChunk(
                        chunk_id=uuid.uuid4(),
                        document_id=doc_id,
                        title=doc["title"],
                        doc_type=doc["doc_type"],
                        version=1,
                        chunk_index=ch.index,
                        content=ch.content,
                        semantic_score=0.0,
                        lexical_score=0.0,
                        combined_score=0.0,
                    ),
                    vec,
                )
            )

    ranked_types: list[list[str]] = []
    expected_types: list[str] = []
    for case in RETRIEVAL_EVAL_DATASET:
        q_vec = (await emb.embed_texts([case.query], task_type="RETRIEVAL_QUERY"))[0]
        scored = [
            RetrievedChunk(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                title=c.title,
                doc_type=c.doc_type,
                version=c.version,
                chunk_index=c.chunk_index,
                content=c.content,
                semantic_score=max(0.0, _cosine(q_vec, vec)),
                lexical_score=0.0,
                combined_score=0.0,
            )
            for c, vec in corpus_chunks
        ]
        top = rerank_candidates(case.query, scored, min_score=0.0, top_k=k)
        ranked_types.append([item.doc_type for item in top])
        expected_types.append(case.expected_doc_type)

    return compute_retrieval_metrics(ranked_types, expected_types, k=k)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_offline_corpus_eval()), indent=2))
