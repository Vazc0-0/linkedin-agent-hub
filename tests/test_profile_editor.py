import pytest
from sqlmodel import select

from app.agents.profile_auditor import ProfileAudit
from app.agents.reference_analyst import ReferenceAnalyst
from app.models import Action, ActionKind, ActionStatus, ReferenceNote
from app.services import profile as store
from tests.test_agents_and_hub import MINIMAL_PDF


def test_profile_page_renders_every_section(client):
    r = client.get("/profile")
    assert r.status_code == 200
    for spec in store.SECTIONS:
        assert spec["key"] in r.text
    assert "Meu perfil" in r.text


def test_sections_start_empty(client):
    data = client.get("/api/profile").json()
    assert data["headline"] == "" and data["experience"] == [] and data["open_to_work"] == {}


def test_save_and_reload_a_list_section(client):
    entry = {
        "title": "Estagiário",
        "company": "ACME",
        "dates": "2026",
        "location": "SP",
        "description": "Automatizei relatórios.",
        "confidential": True,
        "extra": "dropped",
    }
    r = client.put("/api/profile/experience", json={"data": [entry]})
    assert r.status_code == 200
    saved = client.get("/api/profile").json()["experience"][0]
    assert saved["confidential"] is True and "extra" not in saved


@pytest.mark.parametrize(
    ("section", "data", "message"),
    [
        ("headline", "x" * 221, "limite é 220"),
        ("about", "x" * 2601, "limite é 2600"),
        ("custom_url", "Meu Nome", "minúsculas"),
        ("skills", [{"name": f"s{i}", "pinned": True} for i in range(4)], "no máximo 3"),
        ("skills", [{"name": f"s{i}"} for i in range(101)], "no máximo 100"),
        ("languages", [{"language": "Inglês", "level": "fluente demais"}], "valor inválido"),
        ("experience", "not a list", "lista esperada"),
    ],
)
def test_linkedin_limits_are_enforced(client, section, data, message):
    r = client.put(f"/api/profile/{section}", json={"data": data})
    assert r.status_code == 422
    assert message in r.json()["error"]


def test_unknown_section_is_404(client):
    assert client.put("/api/profile/nope", json={"data": ""}).status_code == 404


def test_to_text_formats_entries_and_skills():
    assert store.to_text("skills", [{"name": "Python", "pinned": True}, {"name": "SQL"}]) == (
        "Python (fixada), SQL"
    )
    entry = {
        "title": "Dev",
        "company": "ACME",
        "dates": "",
        "location": "SP",
        "description": "Fiz X",
        "confidential": False,
    }
    assert store.to_text("experience", [entry]) == "Dev · ACME · SP\nFiz X"


def test_suggest_returns_json_and_does_not_enqueue(client, session, fake_llm):
    r = client.post("/api/profile/headline/suggest", json={"text": "Dev"})
    assert r.status_code == 200 and r.json()["proposed_text"]
    assert session.exec(select(Action)).all() == []
    assert "<current_headline>\nDev" in fake_llm.calls[0]["prompt"]


def test_entry_suggestion_respects_confidential_numbers(client, fake_llm):
    body = {"text": "Automatizei custos", "entry": True, "confidential": True}
    client.post("/api/profile/experience/suggest", json=body)
    prompt = fake_llm.calls[0]["prompt"]
    assert "single entry" in prompt and "never add metrics" in prompt


def test_checklist_section_has_no_ai(client):
    assert client.post("/api/profile/photo_banner/suggest", json={}).status_code == 400


def test_suggest_runs_off_the_event_loop(client, fake_llm):
    import asyncio

    loops = []
    original = fake_llm.generate

    def generate(**kwargs):
        try:
            asyncio.get_running_loop()
            loops.append(True)
        except RuntimeError:
            loops.append(False)
        return original(**kwargs)

    fake_llm.generate = generate
    client.post("/api/profile/about/suggest", json={"text": "x"})
    assert loops == [False]


def test_llm_errors_become_json(client, fake_llm):
    from app.llm import LLMError

    def boom(**kwargs):
        raise LLMError("sobrecarregado")

    fake_llm.generate = boom
    r = client.post("/api/profile/about/suggest", json={"text": "x"})
    assert r.status_code == 502 and "sobrecarregado" in r.json()["error"]


def test_send_suggestion_to_the_queue(client, session):
    body = {"content": "Novo headline", "current_text": "Dev", "changes": ["a"], "keywords": ["k"]}
    r = client.post("/api/profile/headline/queue", json=body)
    action = session.get(Action, r.json()["id"])
    assert action.kind is ActionKind.PROFILE_UPDATE and action.status is ActionStatus.PENDING
    assert action.content == "Novo headline" and "Palavras-chave: k" in action.rationale


def test_import_from_audit_needs_an_audit(client):
    assert client.post("/api/profile/import/audit").status_code == 404


def test_pdf_audit_feeds_the_profile_editor(client):
    client.post("/agents/audit-pdf", files={"pdf": ("p.pdf", MINIMAL_PDF, "application/pdf")})
    r = client.post("/api/profile/import/audit")
    assert r.status_code == 200
    assert r.json()["updated"]  # FakeLLM fills current_sections with example text


def test_import_from_audit_maps_text_to_sections(session):
    audit = ProfileAudit.model_validate(
        {
            "overall_score": 50,
            "summary": "",
            "criteria": [],
            "recommendations": [],
            "sections_to_rewrite": [],
            "current_sections": [
                {"section": "headline", "text": "Dev | Python"},
                {"section": "skills", "text": "Python, SQL\nJava"},
                {"section": "experience", "text": "Estagiário\nFiz X\n\nProfessor\nEnsinei Y"},
            ],
        }
    )
    store.remember_audit(session, audit)
    assert sorted(store.import_from_audit(session)) == ["experience", "headline", "skills"]
    data = store.load_all(session)
    assert [s["name"] for s in data["skills"]] == ["Python", "SQL", "Java"]
    assert [e["title"] for e in data["experience"]] == ["Estagiário", "Professor"]
    assert data["experience"][1]["description"] == "Ensinei Y"


def test_import_from_pdf_fills_sections(client):
    files = {"pdf": ("p.pdf", MINIMAL_PDF, "application/pdf")}
    r = client.post("/api/profile/import/pdf", files=files)
    assert r.status_code == 200
    body = r.json()
    assert "headline" in body["updated"] and body["data"]["experience"]


def test_import_from_pdf_rejects_non_pdf(client):
    r = client.post("/api/profile/import/pdf", files={"pdf": ("x.png", b"\x89PNG", "image/png")})
    assert r.status_code == 400 and "PDF inválido" in r.json()["error"]


def test_search_links_never_fetch_anything():
    links = store.search_links()
    assert links and all(
        link["url"].startswith("https://www.linkedin.com/search/results/people/?keywords=")
        for link in links
    )


def test_reference_analysis_is_saved_without_the_source_text(client, session, fake_llm):
    source = "Texto do perfil de referência " * 5
    r = client.post("/api/references/analyze", data={"label": "SWE banco", "text": source})
    assert r.status_code == 200 and r.json()["label"] == "SWE banco"
    note = session.exec(select(ReferenceNote)).one()
    assert source not in str(note.model_dump())
    assert "Never copy sentences" in fake_llm.calls[0]["system"]


def test_reference_needs_text_or_pdf(client):
    r = client.post("/api/references/analyze", data={"text": "curto"})
    assert r.status_code == 422


def test_reference_can_be_deleted(client, session):
    client.post("/api/references/analyze", data={"text": "x" * 100})
    note = session.exec(select(ReferenceNote)).one()
    assert client.delete(f"/api/references/{note.id}").json() == {"ok": True}
    assert client.delete(f"/api/references/{note.id}").status_code == 404


def test_benchmark_is_cached_until_refreshed(client, fake_llm):
    assert client.get("/api/references").json()["benchmark"] is None
    created = client.post("/api/references/benchmark").json()
    assert created["sections"] and created["updated_at"]
    assert client.get("/api/references").json()["benchmark"]["target"] == created["target"]
    assert len(fake_llm.calls) == 1  # reading the cache costs no LLM call


def test_benchmark_prompt_forbids_real_people(fake_llm):
    ReferenceAnalyst(fake_llm).benchmark("Software Engineers")
    assert "not real people" in fake_llm.calls[0]["prompt"]
