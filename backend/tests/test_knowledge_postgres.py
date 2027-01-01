"""Local PostgreSQL integration coverage for knowledge workflows. No external AI requests."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_rbac import rbac_fixture as rbac_fixture

pytestmark = pytest.mark.postgres

DOCS = "/api/v1/knowledge/documents"
SEARCH = "/api/v1/knowledge/search"


def test_knowledge_lifecycle_postgres(rbac_fixture):
    settings = rbac_fixture["settings"].model_copy(update={"llm_enabled": False})

    def headers(role):
        return {"Authorization": "Bearer " + rbac_fixture["tokens"][role]}

    admin = headers("admin")
    customer = headers("cust_a")
    query = {"query": "electronics return window", "top_k": 1}
    doc = {
        "title": "Synthetic return policy",
        "doc_type": "return_policy",
        "content": "Electronics return window is seven days from delivery.",
    }
    with TestClient(create_app(settings)) as client:
        for role in ("cust_a", "agent", "cust_a_stale_admin_claim"):
            assert client.post(DOCS, json=doc, headers=headers(role)).status_code == 403
            assert client.get(DOCS, headers=headers(role)).status_code == 403
        first = client.post(DOCS, json=doc, headers=admin)
        assert first.status_code == 201, first.text
        original = first.json()
        duplicate = client.post(DOCS, json=doc, headers=admin).json()
        assert duplicate["skipped_duplicate"]
        assert duplicate["document_id"] == original["document_id"]
        doc["content"] += " Damaged items require human review."
        revised = client.post(DOCS, json=doc, headers=admin).json()
        assert revised["version"] == original["version"] + 1
        path = DOCS + "/" + revised["document_id"]
        assert client.post(path + "/reindex", headers=customer).status_code == 403
        assert client.delete(path, headers=customer).status_code == 403
        assert client.post(path + "/reindex", headers=admin).status_code == 200
        answer = client.post(SEARCH, json=query, headers=customer)
        assert answer.status_code == 200, answer.text
        hits = answer.json()
        assert hits["citations"][0]["document_id"] == revised["document_id"]
        assert hits["results"][0]["lexical_score"] > 0
        assert hits["results"][0]["semantic_score"] > 0
        assert (
            client.post(SEARCH, json={**query, "doc_type": "faq"}, headers=customer).json()[
                "results"
            ]
            == []
        )
        assert client.delete(path, headers=admin).json()["status"] == "deactivated"
        assert client.post(SEARCH, json=query, headers=customer).json()["results"] == []


def test_model_switch_postgres(rbac_fixture, monkeypatch):
    """An identical query must never compare embeddings from different models."""
    from app.api.v1 import knowledge
    from app.rag.embeddings import DeterministicHashEmbeddingProvider

    admin = {"Authorization": "Bearer " + rbac_fixture["tokens"]["admin"]}
    doc = {
        "title": "Synthetic shipping",
        "doc_type": "shipping_info",
        "content": "Shipping tracking updates appear after dispatch.",
    }
    query = {"query": "shipping tracking updates"}
    provider = DeterministicHashEmbeddingProvider(model_name="test-a")
    monkeypatch.setattr(knowledge, "build_embedding_provider", lambda settings: provider)
    with TestClient(create_app(rbac_fixture["settings"]), headers=admin) as client:
        before = client.post(DOCS, json=doc).json()
        assert client.post(SEARCH, json=query).json()["results"]
        provider = DeterministicHashEmbeddingProvider(model_name="test-b")
        assert not client.post(SEARCH, json=query).json()["results"]
        after = client.post(DOCS, json=doc).json()
        assert not after["skipped_duplicate"]
        assert after["version"] == before["version"] + 1
        assert (
            client.post(SEARCH, json=query).json()["citations"][0]["document_id"]
            == after["document_id"]
        )


def test_concurrent_ingestion_postgres(rbac_fixture):
    from concurrent.futures import ThreadPoolExecutor

    settings = rbac_fixture["settings"].model_copy(update={"llm_enabled": False})
    admin = {"Authorization": "Bearer " + rbac_fixture["tokens"]["admin"]}
    doc = {
        "title": "Concurrent FAQ",
        "doc_type": "faq",
        "content": "Synthetic question about order tracking.",
    }
    with TestClient(create_app(settings), headers=admin) as client:

        def publish():
            response = client.post(DOCS, json=doc)
            assert response.status_code == 201, response.text
            return response.json()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(publish) for _ in range(2)]
            results = [job.result(timeout=30) for job in futures]
        assert results[0]["document_id"] == results[1]["document_id"]
        assert sum(item["skipped_duplicate"] for item in results) == 1
