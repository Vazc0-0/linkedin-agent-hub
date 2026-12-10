import json

import anthropic
import httpx2 as httpx
import pytest
from pydantic import BaseModel

from app.llm import ClaudeLLM, LLMError


class Out(BaseModel):
    answer: str


def fake_claude(captured: dict, stop_reason: str = "end_turn") -> anthropic.Anthropic:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.read())
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-5",
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "content": [{"type": "text", "text": json.dumps({"answer": "ok"})}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    return anthropic.Anthropic(
        api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_pdf_is_sent_as_document_block_before_the_prompt():
    captured: dict = {}
    llm = ClaudeLLM("claude-opus-5-5", client=fake_claude(captured))
    out = llm.generate(system="s", prompt="audit", schema=Out, pdfs=[b"%PDF-1.4 x"])
    assert out.answer == "ok"
    blocks = captured["body"]["messages"][0]["content"]
    assert blocks[0]["type"] == "document"
    assert blocks[0]["source"]["media_type"] == "application/pdf"
    assert blocks[-1] == {"type": "text", "text": "audit"}
    assert captured["body"]["model"] == "claude-opus-5-5"


def test_refusal_becomes_llm_error():
    llm = ClaudeLLM("claude-opus-5-5", client=fake_claude({}, stop_reason="refusal"))
    with pytest.raises(LLMError):
        llm.generate(system="s", prompt="p", schema=Out)


def test_api_key_from_settings_is_passed_to_the_sdk(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    llm = ClaudeLLM("claude-opus-5-5", api_key="sk-from-dotenv")
    assert llm._client().api_key == "sk-from-dotenv"


def test_missing_credentials_become_a_friendly_error(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", "/nonexistent")
    llm = ClaudeLLM("claude-opus-5-5")
    with pytest.raises(LLMError, match="credencial"):
        llm.generate(system="s", prompt="p", schema=Out)


def test_auth_error_is_translated():
    def handler(request):
        return httpx.Response(
            401,
            json={"type": "error", "error": {"type": "authentication_error", "message": "bad key"}},
        )

    client = anthropic.Anthropic(
        api_key="bad",
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(LLMError, match="inválida"):
        ClaudeLLM("claude-opus-5-5", client=client).generate(system="s", prompt="p", schema=Out)


class _FakeGeminiModels:
    def __init__(self, text: str = '{"answer": "ok"}', exc: Exception | None = None):
        self.text, self.exc, self.calls = text, exc, []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self.exc:
            raise self.exc

        class Candidate:
            finish_reason = "STOP"

        class Response:
            candidates = [Candidate()]

        Response.text = self.text
        return Response()


class _FakeGeminiClient:
    def __init__(self, models):
        self.models = models


def test_gemini_sends_pdf_and_parses_schema():
    from app.llm import GeminiLLM

    models = _FakeGeminiModels()
    llm = GeminiLLM("gemini-3.8-flash", client=_FakeGeminiClient(models))
    out = llm.generate(system="sys", prompt="audit", schema=Out, pdfs=[b"%PDF-1.4 x"])
    assert out.answer == "ok"
    call = models.calls[0]
    assert call["contents"][0].inline_data.mime_type == "application/pdf"
    assert call["contents"][-1] == "audit"
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].system_instruction == "sys"


def test_gemini_rate_limit_is_friendly():
    from google.genai import errors

    from app.llm import GeminiLLM

    exc = errors.ClientError(429, {"error": {"code": 429, "message": "quota"}})
    llm = GeminiLLM("m", client=_FakeGeminiClient(_FakeGeminiModels(exc=exc)))
    with pytest.raises(LLMError, match="Limite gratuito"):
        llm.generate(system="s", prompt="p", schema=Out)


def test_gemini_without_key_is_friendly():
    from app.llm import GeminiLLM

    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiLLM("m").generate(system="s", prompt="p", schema=Out)
