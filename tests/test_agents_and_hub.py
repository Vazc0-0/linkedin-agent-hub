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
