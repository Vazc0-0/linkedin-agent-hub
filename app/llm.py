"""LLM abstraction.

Agents depend on the small ``LLM`` protocol, so the Claude client can be swapped
for ``FakeLLM`` in tests or in an offline demo.
"""

from __future__ import annotations

import base64
import types
import typing
from collections.abc import Sequence
from enum import Enum
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel

from app.config import get_settings

T = TypeVar("T", bound=BaseModel)  # noqa: UP040


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def generate(
        self, *, system: str, prompt: str, schema: type[T], pdfs: Sequence[bytes] = ()
    ) -> T: ...


class ClaudeLLM:
    """Structured generation with Claude (validated against a Pydantic schema)."""

    def __init__(self, model: str, client: anthropic.Anthropic | None = None) -> None:
        self.model = model
        self.client = client or anthropic.Anthropic()

    def generate(
        self, *, system: str, prompt: str, schema: type[T], pdfs: Sequence[bytes] = ()
    ) -> T:
        # PDFs go first as document blocks: Claude reads text and layout natively.
        content = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.standard_b64encode(pdf).decode(),
                },
            }
            for pdf in pdfs
        ]
        content.append({"type": "text", "text": prompt})
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_format=schema,
                output_config={"effort": "medium"},
                # If a safety classifier declines, retry on a fallback model in the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.RateLimitError as exc:
            raise LLMError("Claude rate limit reached, try again in a moment.") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("Could not reach the Claude API.") from exc

        if response.stop_reason == "refusal":
            raise LLMError("The model declined to draft this content.")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise LLMError("The model response was incomplete.")
        return response.parsed_output


class FakeLLM:
    """Deterministic stand-in: fills any schema with placeholder values."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate(
        self, *, system: str, prompt: str, schema: type[T], pdfs: Sequence[bytes] = ()
    ) -> T:
        self.calls.append(
            {"system": system, "prompt": prompt, "schema": schema.__name__, "pdfs": len(pdfs)}
        )
        return _fill(schema)


def _fill(schema: type[T]) -> T:  # noqa: UP047
    values = {}
    for name, field in schema.model_fields.items():
        values[name] = _placeholder(name, field.annotation)
    return schema(**values)


def _placeholder(name: str, annotation):
    origin = typing.get_origin(annotation)
    if origin in (list, typing.List):  # noqa: UP006
        (inner,) = typing.get_args(annotation)
        return [_placeholder(name, inner) for _ in range(2)]
    if origin in (typing.Union, types.UnionType):
        inner = next(a for a in typing.get_args(annotation) if a is not type(None))
        return _placeholder(name, inner)
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return _fill(annotation)
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return next(iter(annotation))
    if annotation is int:
        return 1
    if annotation is bool:
        return True
    return f"[rascunho de exemplo: {name}]"


def get_llm() -> LLM:
    settings = get_settings()
    if settings.llm_provider == "fake":
        return FakeLLM()
    return ClaudeLLM(model=settings.claude_model)
