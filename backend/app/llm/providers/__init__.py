"""External LLM provider adapters for SupportIQ."""

from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.openrouter import OpenRouterProvider

__all__ = ["GeminiProvider", "OpenRouterProvider"]
