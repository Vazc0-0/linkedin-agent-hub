"""LLM abstraction.

Agents depend on the small ``LLM`` protocol, so the Claude client can be swapped
for ``FakeLLM`` in tests or in an offline demo.
"""

from __future__ import annotations

import base64
import functools
import logging
import time
import types
import typing
from collections.abc import Sequence
from enum import Enum
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel

from app.config import get_settings

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger("hub.llm")  # noqa: UP040


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def generate(
        self, *, system: str, prompt: str, schema: type[T], pdfs: Sequence[bytes] = ()
    ) -> T: ...


class ClaudeLLM:
    """Structured generation with Claude (validated against a Pydantic schema)."""

    def __init__(
        self, model: str, client: anthropic.Anthropic | None = None, api_key: str = ""
    ) -> None:
        self.model = model
        # The SDK only reads os.environ; pass the key explicitly so a value in .env works.
        self.client = client
        self._api_key = api_key

    def _client(self) -> anthropic.Anthropic:
        if self.client is None:  # built lazily so a missing credential surfaces as LLMError
            key = self._api_key
            self.client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return self.client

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
            response = self._call(system, content, schema)
        except anthropic.AuthenticationError as exc:
            raise LLMError(
                "Chave da API do Claude inválida. Confira ANTHROPIC_API_KEY no .env."
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise LLMError(f"Sem permissão na API do Claude: {exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError(
                "Limite de uso da API do Claude atingido. Tente de novo em instantes."
            ) from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Erro {exc.status_code} da API do Claude: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("Não foi possível conectar à API do Claude.") from exc
        except (TypeError, anthropic.CredentialsError) as exc:
            # The SDK raises these before sending anything when no credential is configured.
            if isinstance(exc, TypeError) and "authentication" not in str(exc).lower():
                raise
            raise LLMError(
                "Nenhuma credencial do Claude encontrada. Preencha ANTHROPIC_API_KEY no .env "
                "e reinicie o servidor."
            ) from exc

        if response.stop_reason == "refusal":
            raise LLMError("O modelo se recusou a gerar este conteúdo.")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise LLMError("A resposta do modelo veio incompleta. Tente de novo.")
        return response.parsed_output

    def _call(self, system: str, content: list, schema: type[T]):
        return self._client().beta.messages.parse(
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


class GeminiLLM:
    """Structured generation with Google Gemini, which has a free tier (AI Studio key).

    Free-tier models get overloaded (503) and rate limited (429). Each model is retried
    with backoff, then the next model in ``fallback_models`` is tried; quotas are per model.
    """

    RETRYABLE = {429, 500, 503, 504}

    def __init__(
        self,
        model: str,
        api_key: str = "",
        client=None,
        fallback_models: Sequence[str] = (),
        attempts_per_model: int = 2,
        backoff_seconds: float = 3.0,
        request_timeout_seconds: float = 90.0,
        total_budget_seconds: float = 180.0,
        sleep=time.sleep,
        clock=time.monotonic,
    ) -> None:
        self.models = [model, *(m for m in fallback_models if m and m != model)]
        self._preferred = model
        self._api_key = api_key
        self.client = client
        self.attempts_per_model = attempts_per_model
        self.backoff_seconds = backoff_seconds
        self.request_timeout_seconds = request_timeout_seconds
        self.total_budget_seconds = total_budget_seconds
        self._sleep = sleep
        self._clock = clock

    @property
    def model(self) -> str:
        return self.models[0]

    def _client(self):
        if self.client is None:
            if not self._api_key:
                raise LLMError(
                    "Nenhuma chave do Gemini encontrada. Preencha GEMINI_API_KEY no .env "
                    "e reinicie o servidor."
                )
            from google import genai  # imported lazily: only needed for this provider
            from google.genai import types

            # Hard per-request timeout (ms) and no hidden SDK retries: retries are ours.
            self.client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(
                    timeout=int(self.request_timeout_seconds * 1000),
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        return self.client

    def generate(
        self, *, system: str, prompt: str, schema: type[T], pdfs: Sequence[bytes] = ()
    ) -> T:
        from google.genai import errors, types

        contents = [types.Part.from_bytes(data=pdf, mime_type="application/pdf") for pdf in pdfs]
        contents.append(prompt)
        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=schema,
            # Low thinking keeps free-tier calls fast; the schema does the heavy lifting.
            thinking_config=types.ThinkingConfig(thinking_level="LOW"),
        )
        deadline = self._clock() + self.total_budget_seconds
        last: Exception | None = None
        # Start from the model that answered last: an overloaded main model stays
        # overloaded for minutes, so later calls (e.g. the section rewrites) skip it.
        preferred = self._preferred
        order = [preferred, *(m for m in self.models if m != preferred)]
        for model in order:
            for attempt in range(self.attempts_per_model):
                if self._clock() >= deadline:
                    raise LLMError(
                        "O Gemini não respondeu a tempo (limite de "
                        f"{int(self.total_budget_seconds)}s). Tente de novo em alguns minutos."
                    )
                logger.info("Gemini: calling %s (attempt %d)", model, attempt + 1)
                try:
                    response = self._client().models.generate_content(
                        model=model, contents=contents, config=config
                    )
                    result = self._parse(response, schema)
                    self._preferred = model
                    return result
                except errors.APIError as exc:
                    if exc.code == 400 and "thinking" in str(exc).lower():
                        config.thinking_config = None  # model without thinking levels
                        continue
                    if exc.code not in self.RETRYABLE:
                        raise self._translate(exc) from exc
                    last = exc
                    logger.warning("Gemini %s on %s (attempt %d)", exc.code, model, attempt + 1)
                    if exc.code == 429:
                        break  # quota is per model: move on instead of waiting
                except Exception as exc:  # network timeouts and dropped connections
                    if "timeout" not in type(exc).__name__.lower() and not isinstance(
                        exc, (ConnectionError, OSError)
                    ):
                        raise
                    last = exc
                    logger.warning("Gemini timeout on %s (attempt %d)", model, attempt + 1)
                    break  # a slow model will likely stay slow: try the next one
                if attempt + 1 < self.attempts_per_model:
                    self._sleep(self.backoff_seconds * (attempt + 1))
        assert last is not None
        if not isinstance(last, errors.APIError):
            raise LLMError(
                "O Gemini demorou demais para responder em todos os modelos. Tente de novo "
                "em alguns minutos."
            ) from last
        raise self._translate(last) from last

    @staticmethod
    def _parse(response, schema: type[T]) -> T:
        candidate = (response.candidates or [None])[0]
        reason = getattr(candidate, "finish_reason", None)
        reason = getattr(reason, "name", reason)
        if reason in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
            raise LLMError("O Gemini bloqueou este conteúdo pelos filtros de segurança.")
        if reason == "MAX_TOKENS" or not response.text:
            raise LLMError("A resposta do Gemini veio incompleta. Tente de novo.")
        try:
            return schema.model_validate_json(response.text)
        except ValueError as exc:
            raise LLMError("O Gemini devolveu um formato inesperado. Tente de novo.") from exc

    def _translate(self, exc) -> LLMError:
        tried = ", ".join(self.models)
        if exc.code == 429:
            return LLMError(
                f"Limite gratuito do Gemini atingido em todos os modelos ({tried}). Espere um "
                "minuto, ou até amanhã se foi o limite diário, e tente de novo."
            )
        if exc.code in (500, 503, 504):
            return LLMError(
                f"Os modelos do Gemini estão sobrecarregados agora ({tried}). Isso costuma "
                "passar em poucos minutos: tente de novo daqui a pouco."
            )
        if exc.code in (400, 401, 403) and "key" in str(exc).lower():
            return LLMError("Chave do Gemini inválida. Confira GEMINI_API_KEY no .env.")
        if exc.code == 404:
            return LLMError(f"Modelo do Gemini não encontrado. Confira GEMINI_MODEL ({tried}).")
        return LLMError(f"Erro {exc.code} da API do Gemini: {exc.message}")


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


@functools.lru_cache
def _gemini(model: str, api_key: str, fallback_models: str) -> GeminiLLM:
    # One shared instance, so the model that last answered is remembered across requests.
    return GeminiLLM(
        model=model,
        api_key=api_key,
        fallback_models=[m.strip() for m in fallback_models.split(",")],
    )


def get_llm() -> LLM:
    settings = get_settings()
    if settings.llm_provider == "fake":
        return FakeLLM()
    if settings.llm_provider == "gemini":
        return _gemini(
            settings.gemini_model, settings.gemini_api_key, settings.gemini_fallback_models
        )
    return ClaudeLLM(model=settings.claude_model, api_key=settings.anthropic_api_key)
