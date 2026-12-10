from sqlmodel import select

from app.agents import Engagement, PostWriter, ProfileOptimizer, ProfileSection
from app.models import Action, ActionKind, ActionStatus, SourceKind


def test_post_writer_builds_pending_post(fake_llm):
    action = PostWriter(fake_llm).run(SourceKind.PROJECT, "Hub", "built it", "https://gh.io/x")
    assert action.kind is ActionKind.POST
    assert "https://gh.io/x" in action.content
    assert action.content.count("#") == 2
    assert "<persona>" in fake_llm.calls[0]["system"]


def test_profile_optimizer_targets_section(fake_llm):
    action = ProfileOptimizer(fake_llm).run(ProfileSection.HEADLINE, "Dev")
    assert action.kind is ActionKind.PROFILE_UPDATE
    assert action.target == "headline"


def test_engagement_drafts_dm_reply(fake_llm):
    action = Engagement(fake_llm).reply_to_message("Oi, vaga de FDE?", "Recruiter")
    assert action.kind is ActionKind.DM_REPLY


def test_hub_end_to_end(client, session):
    r = client.post("/agents/post", data={"kind": "study", "title": "RAG", "details": "estudei"})
    assert r.status_code == 200 and "fila de aprova" in r.text
    action = session.exec(select(Action)).one()
    assert action.status is ActionStatus.PENDING

    r = client.post(f"/actions/{action.id}/approve", data={"content": "texto final"})
    assert r.status_code == 200
    session.refresh(action)
    assert action.content == "texto final"
    assert action.status is ActionStatus.APPROVED  # LinkedIn not connected in tests

    assert client.get("/?status=approved").text.count("texto final") == 1


def test_manual_flow_through_hub(client, session):
    client.post("/agents/message", data={"conversation": "Oi!", "contact": "Ana"})
    action = session.exec(select(Action)).one()
    client.post(f"/actions/{action.id}/approve")
    client.post(f"/actions/{action.id}/done")
    session.refresh(action)
    assert action.status is ActionStatus.DONE


def test_invalid_transition_returns_409(client, session):
    client.post("/agents/comment", data={"post_text": "post"})
    action = session.exec(select(Action)).one()
    client.post(f"/actions/{action.id}/reject")
    assert client.post(f"/actions/{action.id}/approve").status_code == 409


def test_audit_workflow_chains_optimizer_for_weak_sections(fake_llm):
    from app.services.workflows import audit_profile

    actions = audit_profile(fake_llm, {ProfileSection.HEADLINE: "Dev", ProfileSection.ABOUT: ""})
    report, *rewrites = actions
    assert report.kind is ActionKind.PROFILE_AUDIT
    assert report.title.endswith("/100")
    assert "Mudanças recomendadas" in report.content
    # FakeLLM flags the first section; duplicates are collapsed into one rewrite
    assert [r.kind for r in rewrites] == [ActionKind.PROFILE_UPDATE]
    assert rewrites[0].target == "headline"


def test_audit_endpoint_queues_report_and_rewrites(client, session):
    r = client.post("/agents/audit", data={"headline": "Dev", "about": "Sobre mim"})
    assert r.status_code == 200 and "2 rascunho" in r.text
    kinds = {a.kind for a in session.exec(select(Action)).all()}
    assert kinds == {ActionKind.PROFILE_AUDIT, ActionKind.PROFILE_UPDATE}


MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def test_pdf_audit_sends_the_pdf_and_rewrites_from_extracted_text(fake_llm):
    from app.services.workflows import audit_profile_pdf

    report, *rewrites = audit_profile_pdf(fake_llm, MINIMAL_PDF, "perfil.pdf")
    assert fake_llm.calls[0]["pdfs"] == 1
    assert report.context == "PDF enviado: perfil.pdf"
    # the optimizer gets the section text the auditor extracted from the PDF
    assert "rascunho de exemplo" in fake_llm.calls[1]["prompt"]
    assert len(rewrites) == 1


def test_pdf_upload_endpoint(client, session):
    files = {"pdf": ("perfil.pdf", MINIMAL_PDF, "application/pdf")}
    r = client.post("/agents/audit-pdf", files=files)
    assert r.status_code == 200 and "2 rascunho" in r.text
    assert len(session.exec(select(Action)).all()) == 2


def test_pdf_audit_runs_off_the_event_loop(client, session, fake_llm):
    # A slow LLM call on the event loop would freeze every page of the hub.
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
    client.post("/agents/audit-pdf", files={"pdf": ("p.pdf", MINIMAL_PDF, "application/pdf")})
    assert loops and not any(loops)


def test_pdf_upload_rejects_non_pdf(client, session):
    files = {"pdf": ("foto.png", b"\x89PNG...", "image/png")}
    r = client.post("/agents/audit-pdf", files=files)
    assert "PDF inválido" in r.text
    assert session.exec(select(Action)).all() == []


def test_local_persona_takes_precedence(tmp_path, monkeypatch):
    from app.agents import base

    (tmp_path / "persona.md").write_text("template")
    monkeypatch.setattr(
        base, "PERSONA_PATHS", (tmp_path / "persona.local.md", tmp_path / "persona.md")
    )
    assert base.load_persona() == "template"
    (tmp_path / "persona.local.md").write_text("real")
    assert base.load_persona() == "real"


def test_unexpected_errors_redirect_with_a_message(session, fake_llm):
    from fastapi.testclient import TestClient

    from app.llm import get_llm
    from app.main import app

    class Broken:
        def generate(self, **kwargs):
            raise RuntimeError("boom")

    app.dependency_overrides[get_llm] = lambda: Broken()
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post("/agents/audit-pdf", files={"pdf": ("p.pdf", MINIMAL_PDF, "application/pdf")})
    app.dependency_overrides.clear()
    assert r.status_code == 200
    assert "Erro inesperado (RuntimeError)" in r.text
