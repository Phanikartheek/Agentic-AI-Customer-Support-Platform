"""Offline checks for gateway routing and escalation."""

import asyncio
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from app.llm.gateway import Completion, ProviderFailure, TemporaryFailure, classify


def answer(**overrides):
    fields = {
        "intent": "order_tracking",
        "human_requested": False,
        "refund_approval_requested": False,
        "uncertain": False,
    }
    return Completion(json.dumps(fields | overrides), 10, 4)


class GatewayTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.primary = Mock()
        self.primary.name = "gemini"
        self.primary.complete = AsyncMock(return_value=answer())
        self.fallback = Mock()
        self.fallback.name = "openrouter"
        self.fallback.complete = AsyncMock(return_value=answer())

    async def route(self, **options):
        return await classify("Track my order", self.primary, self.fallback, **options)

    async def test_primary(self):
        result = await self.route()
        self.assertFalse(result.requires_review)
        self.assertEqual((result.input_tokens, result.output_tokens), (10, 4))
        self.assertEqual(result.prompt_version, "support-intent-v1")
        request = self.primary.complete.call_args.kwargs
        self.assertNotIn(request["message"], request["system"])
        self.fallback.complete.assert_not_called()

    async def test_transient(self):
        self.primary.complete.side_effect = TemporaryFailure()
        result = await self.route()
        self.assertTrue(result.fallback_used)
        self.assertEqual(result.provider, "openrouter")
        self.fallback.complete.assert_awaited_once()

    async def test_timeout_and_outage(self):
        async def slow(**kwargs):
            await asyncio.sleep(5)

        self.primary.complete.side_effect = slow
        self.fallback.complete.side_effect = TemporaryFailure()
        result = await self.route(timeout=0.01)
        self.assertEqual(result.reason, "unavailable")
        self.assertTrue(result.requires_review)

    async def test_configuration_error(self):
        self.primary.complete.side_effect = ProviderFailure()
        self.assertTrue((await self.route()).requires_review)
        self.fallback.complete.assert_not_called()

    async def test_invalid_json_and_schema(self):
        for bad in (
            Completion("oops"),
            answer(intent="approve"),
            answer(uncertain="false"),
            answer(extra=True),
        ):
            self.primary.complete.return_value = bad
            result = await self.route()
            self.assertEqual(result.reason, "invalid_output")
            self.assertTrue(result.requires_review)
        self.fallback.complete.assert_not_called()

    async def test_review(self):
        for flagged in (
            answer(intent="complaint_or_damage"),
            answer(human_requested=True),
            answer(refund_approval_requested=True),
            answer(uncertain=True),
            answer(intent="other"),
        ):
            self.primary.complete.return_value = flagged
            result = await self.route()
            self.assertEqual(result.reason, "classified")
            self.assertTrue(result.requires_review)

    async def test_cancellation(self):
        self.primary.complete.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.route()
        self.fallback.complete.assert_not_called()

    async def test_invalid_timeout(self):
        with self.assertRaises(ValueError):
            await self.route(timeout=0)
        self.primary.complete.assert_not_called()
