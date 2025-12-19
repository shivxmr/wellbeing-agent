from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from google import genai
from google.genai import types

from app.json_utils import parse_json_object

logger = logging.getLogger(__name__)


class LLMClient(Protocol):
    async def generate_text(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str: ...

    async def generate_json(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        schema: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> dict[str, Any]: ...


@dataclass
class GeminiLLMClient(LLMClient):
    api_key: str
    model: str
    timeout_s: float = 20.0
    max_retries: int = 2
    _client: genai.Client = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._client = genai.Client(api_key=self.api_key)

    async def _call_with_retries(self, *, purpose: str, coro_factory):
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return await asyncio.wait_for(coro_factory(), timeout=self.timeout_s)
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "llm_call_failed",
                    extra={
                        "fields": {
                            "purpose": purpose,
                            "attempt": attempt,
                            "max_retries": self.max_retries,
                            "error_type": exc.__class__.__name__,
                        }
                    },
                )
                if attempt >= self.max_retries:
                    raise
                await asyncio.sleep(0.5 * (2**attempt))
        raise last_exc or RuntimeError("LLM call failed")

    async def generate_text(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        async def _do():
            config = types.GenerateContentConfig(
                system_instruction=system,
                temperature=temperature if temperature is not None else 0.2,
                max_output_tokens=max_output_tokens,
            )
            resp = await self._client.aio.models.generate_content(model=self.model, contents=user, config=config)
            return getattr(resp, "text", None) or ""

        text = await self._call_with_retries(purpose=purpose, coro_factory=_do)
        return str(text).strip()

    async def generate_json(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        schema: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> dict[str, Any]:
        schema_hint = ""
        if schema:
            schema_hint = f"\n\nJSON Schema (must follow):\n{schema}\n"

        async def _do():
            config = types.GenerateContentConfig(
                system_instruction=system + schema_hint,
                temperature=temperature if temperature is not None else 0.0,
                max_output_tokens=max_output_tokens,
                response_mime_type="application/json",
            )
            resp = await self._client.aio.models.generate_content(model=self.model, contents=user, config=config)
            return getattr(resp, "text", None) or ""

        raw = await self._call_with_retries(purpose=purpose, coro_factory=_do)
        try:
            return parse_json_object(str(raw))
        except Exception:
            repair_system = "You are a strict JSON repair utility. Output ONLY valid JSON for the requested schema."
            repair_user = (
                f"Fix this into valid JSON that matches the schema exactly.\n\nSchema:\n{schema}\n\nText:\n{raw}"
            )
            repaired = await self.generate_text(
                purpose=f"{purpose}_repair",
                system=repair_system,
                user=repair_user,
                temperature=0.0,
                max_output_tokens=max_output_tokens,
            )
            return parse_json_object(repaired)


@dataclass
class MockLLMClient(LLMClient):
    json_by_purpose: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    text_by_purpose: dict[str, list[str]] = field(default_factory=dict)

    async def generate_text(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        values = self.text_by_purpose.get(purpose) or []
        if not values:
            raise RuntimeError(f"MockLLMClient missing text for purpose={purpose}")
        return values.pop(0)

    async def generate_json(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        schema: dict[str, Any] | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> dict[str, Any]:
        values = self.json_by_purpose.get(purpose) or []
        if not values:
            raise RuntimeError(f"MockLLMClient missing json for purpose={purpose}")
        return values.pop(0)

