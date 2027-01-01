"""Embedding provider adapters with batching, retries, and dimension validation."""

import asyncio
import hashlib
import math
from typing import Protocol

import httpx

from app.llm.gateway import ProviderFailure, TemporaryFailure

GEMINI_EMBED_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class EmbeddingProvider(Protocol):
    """Protocol for text embedding providers."""

    model_name: str
    dimensions: int

    async def embed_texts(
        self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]: ...


class GeminiEmbeddingProvider:
    """Async Gemini batchEmbedContents adapter with bounded retries and rate-limit handling."""

    def __init__(
        self,
        *,
        api_key: str | None,
        model_name: str = "gemini-embedding-001",
        dimensions: int = 768,
        timeout_seconds: float = 10.0,
        batch_size: int = 50,
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key else ""
        self.model_name = model_name.strip()
        self.dimensions = dimensions
        self._timeout = timeout_seconds
        self._batch_size = max(1, min(batch_size, 100))
        self._max_retries = max(0, max_retries)
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def embed_texts(
        self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        if not texts:
            return []
        if not self._api_key or self._api_key.startswith("replace_with_"):
            raise ProviderFailure("Gemini API key is not configured for embeddings.")

        vectors: list[list[float]] = []
        url = f"{GEMINI_EMBED_BASE}/{self.model_name}:batchEmbedContents"
        headers = {"Content-Type": "application/json", "x-goog-api-key": self._api_key}

        for i in range(0, len(texts), self._batch_size):
            batch = texts[i : i + self._batch_size]
            body = {
                "requests": [
                    {
                        "model": f"models/{self.model_name}",
                        "content": {"parts": [{"text": text}]},
                        "taskType": task_type,
                        "outputDimensionality": self.dimensions,
                    }
                    for text in batch
                ]
            }
            data = await self._post_with_retry(url, headers, body)
            embeddings = data.get("embeddings") if isinstance(data, dict) else None
            if not isinstance(embeddings, list) or len(embeddings) != len(batch):
                raise ProviderFailure("Gemini embedding response count mismatch.")
            for item in embeddings:
                values = item.get("values") if isinstance(item, dict) else None
                if not isinstance(values, list) or len(values) != self.dimensions:
                    raise ProviderFailure(
                        f"Expected {self.dimensions}-dim embedding, got "
                        f"{len(values) if isinstance(values, list) else 'invalid'}."
                    )
                vectors.append([float(v) for v in values])
        return vectors

    async def _post_with_retry(self, url: str, headers: dict[str, str], body: dict) -> dict:
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = await self._client.post(
                    url, headers=headers, json=body, timeout=self._timeout
                )
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                last_exc = TemporaryFailure("Gemini embedding transport/timeout error.")
                if attempt < self._max_retries:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise last_exc from exc

            if resp.status_code in {401, 403, 400, 404}:
                raise ProviderFailure(f"Gemini embedding error ({resp.status_code}).")
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = TemporaryFailure(f"Gemini embedding transient ({resp.status_code}).")
                if attempt < self._max_retries:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue
                raise last_exc
            if resp.status_code >= 400:
                raise ProviderFailure(f"Gemini embedding unexpected error ({resp.status_code}).")
            return resp.json()
        raise last_exc or TemporaryFailure("Gemini embedding failed.")


class DeterministicHashEmbeddingProvider:
    """Offline deterministic n-gram hash embedder for unit tests and local demos."""

    def __init__(self, *, dimensions: int = 768, model_name: str = "deterministic-hash-v1") -> None:
        self.dimensions = dimensions
        self.model_name = model_name

    async def embed_texts(
        self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        _ = task_type
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        tokens = [t.strip(".,?!:;()[]\"'").lower() for t in text.split() if t.strip()]
        features = list(tokens)
        features.extend(f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1))
        for feat in features:
            digest = hashlib.sha256(feat.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec
