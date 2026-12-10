import pytest

from app.agents.profile_optimizer import ProfileSection
from app.agents.section_reviewer import RewriteMode, SectionReviewer, SectionRewrite
from app.llm import FakeLLM

LONG_ABOUT = "Construo automações em Python e Azure. " * 100  # ~3900 chars, over the 2600 limit


def test_review_accepts_text_longer_than_the_limit(client, fake_llm):
    r = client.post("/api/profile/about/review", json={"text": LONG_ABOUT})
    assert r.status_code == 200
    body = r.json()
    assert body["limit"] == 2600 and body["length"] == len(LONG_ABOUT)
    assert body["over"] == len(LONG_ABOUT) - 2600
    assert {"score", "verdict", "strengths", "fixes", "missing_keywords", "generic_phrases"} <= (
        body.keys()
    )
    prompt = fake_llm.calls[0]["prompt"]
    assert f"{len(LONG_ABOUT) - 2600} over LinkedIn's 2600 limit" in prompt
    assert LONG_ABOUT.strip() in prompt  # sent whole, never truncated


def test_review_of_an_entry_uses_the_field_limit_and_confidential_rule(client, fake_llm):
    body = {"text": "Automatizei", "entry": True, "field": "description", "confidential": True}
    r = client.post("/api/profile/experience/review", json=body)
    assert r.json()["limit"] == 2000
    prompt = fake_llm.calls[0]["prompt"]
    assert "single entry" in prompt and "never add metrics" in prompt


def test_review_needs_text(client):
    assert client.post("/api/profile/about/review", json={"text": "  "}).status_code == 422


def test_review_rejects_absurdly_long_paste(client):
    r = client.post("/api/profile/about/review", json={"text": "x" * 20_001})
    assert r.status_code == 422


def test_checklist_has_no_review(client):
    r = client.post("/api/profile/photo_banner/review", json={"text": "x"})
    assert r.status_code == 400


@pytest.mark.parametrize("mode", [m.value for m in RewriteMode if m is not RewriteMode.CUSTOM])
def test_quick_rewrites(client, fake_llm, mode):
    r = client.post("/api/profile/about/rewrite", json={"text": LONG_ABOUT, "mode": mode})
    assert r.status_code == 200
    assert r.json()["mode"] == mode and r.json()["text"]


def test_custom_rewrite_needs_an_instruction(client):
    body = {"text": "Dev", "mode": "custom", "instruction": " "}
    assert client.post("/api/profile/about/rewrite", json=body).status_code == 422


def test_custom_instruction_reaches_the_prompt(client, fake_llm):
    body = {"text": "Dev", "mode": "custom", "instruction": "Destaque o projeto de IA"}
    client.post("/api/profile/headline/rewrite", json=body)
    assert "Destaque o projeto de IA" in fake_llm.calls[0]["prompt"]


def test_unknown_mode_is_rejected(client):
    body = {"text": "Dev", "mode": "make-it-viral"}
    assert client.post("/api/profile/about/rewrite", json=body).status_code == 422


class _Sequence(FakeLLM):
    def __init__(self, texts):
        super().__init__()
        self.texts = list(texts)

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        return SectionRewrite(text=self.texts.pop(0), changes=["x"])


def test_shorten_retries_once_when_the_model_misses_the_limit():
    llm = _Sequence(["x" * 300, "x" * 200])
    out = SectionReviewer(llm).rewrite(
        ProfileSection.HEADLINE, "long", RewriteMode.SHORTEN, limit=220
    )
    assert len(out.text) == 200 and len(llm.calls) == 2
    assert "hard limit is 220" in llm.calls[1]["prompt"]


def test_rewrite_asks_to_keep_accents():
    llm = _Sequence(["ok"])
    SectionReviewer(llm).rewrite(ProfileSection.ABOUT, "t", RewriteMode.SHORTEN, limit=2600)
    assert "every accent" in llm.calls[0]["prompt"]


def test_rewrite_within_limit_makes_one_call():
    llm = _Sequence(["short"])
    SectionReviewer(llm).rewrite(ProfileSection.ABOUT, "t", RewriteMode.GRAMMAR, limit=2600)
    assert len(llm.calls) == 1


def test_rewrite_reports_what_is_still_over_the_limit(client, fake_llm, monkeypatch):
    from app.agents import section_reviewer

    monkeypatch.setattr(
        section_reviewer.SectionReviewer,
        "rewrite",
        lambda self, *a, **k: SectionRewrite(text="y" * 2700, changes=[]),
    )
    r = client.post("/api/profile/about/rewrite", json={"text": "t", "mode": "technical"})
    assert r.json()["over"] == 100


def test_rewrite_runs_off_the_event_loop(client, fake_llm):
    import asyncio

    seen = []
    original = fake_llm.generate

    def generate(**kwargs):
        try:
            asyncio.get_running_loop()
            seen.append(True)
        except RuntimeError:
            seen.append(False)
        return original(**kwargs)

    fake_llm.generate = generate
    client.post("/api/profile/about/rewrite", json={"text": "t", "mode": "grammar"})
    assert seen and not any(seen)
