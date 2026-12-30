"""Asynchronous OpenRouter free-tier provider adapter."""

from typing import Any

import httpx

from app.llm.gateway import Completion, ProviderFailure, TemporaryFailure

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"


def is_free_openrouter_model(model_id: str) -> bool:
    """Allow only the free router or explicit ':free' model identifiers."""
    cleaned = model_id.strip()
    return cleaned == "openrouter/free" or cleaned.endswith(":free")


class OpenRouterProvider:
    """Async REST adapter for OpenRouter free models with strict JSON schema output."""

    name = "openrouter"

    def __init__(
        self,
        *,
        api_key: str | None,
        model_id: str = "openrouter/free",
        timeout_seconds: float = 6.0,
        max_tokens: int = 256,
        disable_reasoning: bool = True,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip() if api_key else ""
        self.model_id = model_id.strip()
        self._timeout = timeout_seconds
        self._max_tokens = max_tokens
        self._disable_reasoning = disable_reasoning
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
        """Call OpenRouter chat completions using free-only routing and JSON schema."""
        if not is_free_openrouter_model(self.model_id):
            raise ProviderFailure("Only free OpenRouter models are permitted.")
        if not self._api_key or self._api_key.startswith("replace_with_"):
            raise ProviderFailure("OpenRouter API key is not configured.")

        payload: dict[str, Any] = {
            "model": self.model_id,
            "temperature": 0.0,
            "max_tokens": self._max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": message},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "support_classification",
                    "strict": True,
                    "schema": schema,
                },
            },
        }
        if self._disable_reasoning:
            payload["reasoning"] = {"effort": "none"}
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
            "HTTP-Referer": "https://supportiq.local",
            "X-Title": "SupportIQ",
        }

        try:
            resp = await self._client.post(
                OPENROUTER_API_URL,
                headers=headers,
                json=payload,
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            raise TemporaryFailure("OpenRouter request timed out.") from exc
        except httpx.HTTPError as exc:
            raise TemporaryFailure("OpenRouter transport error.") from exc

        if resp.status_code in {401, 402, 403}:
            raise ProviderFailure(f"OpenRouter auth/billing error ({resp.status_code}).")
        if resp.status_code in {400, 404}:
            raise ProviderFailure(f"OpenRouter request/model error ({resp.status_code}).")
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TemporaryFailure(f"OpenRouter transient error ({resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderFailure(f"OpenRouter unexpected error ({resp.status_code}).")

        try:
            data = resp.json()
        except ValueError:
            return Completion(payload="")

        usage = data.get("usage") if isinstance(data, dict) else None
        in_tok = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        out_tok = usage.get("completion_tokens") if isinstance(usage, dict) else None

        text = ""
        choices = data.get("choices") if isinstance(data, dict) else None
        if isinstance(choices, list) and choices:
            msg = choices[0].get("message") if isinstance(choices[0], dict) else None
            raw_content = msg.get("content") if isinstance(msg, dict) else None
            if isinstance(raw_content, str):
                text = raw_content

        return Completion(
            payload=text,
            input_tokens=in_tok if isinstance(in_tok, int) else None,
            output_tokens=out_tok if isinstance(out_tok, int) else None,
        )
