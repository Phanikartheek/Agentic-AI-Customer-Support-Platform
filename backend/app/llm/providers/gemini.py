"""Asynchronous Google Gemini Free API provider adapter."""

from typing import Any

import httpx

from app.llm.gateway import Completion, ProviderFailure, TemporaryFailure

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiProvider:
    """Async REST adapter for Google Gemini generateContent with structured JSON output."""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None,
        model_id: str = "gemini-3.1-flash-lite",
        timeout_seconds: float = 4.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key else ""
        self.model_id = model_id.strip()
        self._timeout = timeout_seconds
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
        )

    async def aclose(self) -> None:
        """Close the underlying AsyncClient if owned by this provider."""
        if self._owns_client:
            await self._client.aclose()

    async def complete(self, *, system: str, message: str, schema: dict[str, Any]) -> Completion:
        """Call Gemini generateContent and extract text + usageMetadata token counts."""
        if not self._api_key or self._api_key.startswith("replace_with_"):
            raise ProviderFailure("Gemini API key is not configured.")
        if not self.model_id:
            raise ProviderFailure("Gemini model ID is not configured.")

        url = f"{GEMINI_API_BASE}/{self.model_id}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": message}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        try:
            resp = await self._client.post(
                url,
                headers=headers,
                json=payload,
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            raise TemporaryFailure("Gemini request timed out.") from exc
        except httpx.HTTPError as exc:
            raise TemporaryFailure("Gemini transport error.") from exc

        if resp.status_code in {401, 403}:
            raise ProviderFailure(f"Gemini authentication failed ({resp.status_code}).")
        if resp.status_code in {400, 404}:
            raise ProviderFailure(f"Gemini request/model error ({resp.status_code}).")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TemporaryFailure(f"Gemini transient error ({resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderFailure(f"Gemini unexpected error ({resp.status_code}).")

        try:
            data = resp.json()
        except ValueError:
            return Completion(payload="")

        usage = data.get("usageMetadata") if isinstance(data, dict) else None
        in_tok = usage.get("promptTokenCount") if isinstance(usage, dict) else None
        out_tok = usage.get("candidatesTokenCount") if isinstance(usage, dict) else None

        text = ""
        candidates = data.get("candidates") if isinstance(data, dict) else None
        if isinstance(candidates, list) and candidates:
            content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
            parts = content.get("parts") if isinstance(content, dict) else None
            if isinstance(parts, list) and parts and isinstance(parts[0], dict):
                raw_text = parts[0].get("text")
                if isinstance(raw_text, str):
                    text = raw_text

        return Completion(
            payload=text,
            input_tokens=in_tok if isinstance(in_tok, int) else None,
            output_tokens=out_tok if isinstance(out_tok, int) else None,
        )
