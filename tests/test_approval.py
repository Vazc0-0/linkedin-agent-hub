from datetime import UTC, datetime, timedelta

import pytest

from app.models import Action, ActionKind, ActionStatus, LinkedInToken
from app.services import approval
from tests.conftest import StubLinkedIn


def make(session, kind=ActionKind.POST):
    return approval.enqueue(
        session, Action(kind=kind, agent="test", title="t", content="hello #python")
    )


def connect(session, expires_in=timedelta(days=30)):
    session.add(
        LinkedInToken(
            access_token="tok",
            person_urn="urn:li:person:abc",
            expires_at=datetime.now(UTC) + expires_in,
        )
    )
    session.commit()


def test_nothing_is_published_without_approval(session):
    li = StubLinkedIn()
    connect(session)
    action = make(session)
    approval.edit(session, action, "edited text")
    assert li.posts == []
    assert action.status is ActionStatus.PENDING


def test_approving_a_post_publishes_it(session):
    li = StubLinkedIn()
    connect(session)
    action = approval.approve(session, make(session), li)
    assert action.status is ActionStatus.DONE
    assert action.external_id == "urn:li:share:1"
    assert li.posts == ["hello #python"]


def test_approved_post_waits_when_linkedin_not_connected(session):
    action = approval.approve(session, make(session), StubLinkedIn())
    assert action.status is ActionStatus.APPROVED
    assert "Conecte" in action.error


def test_expired_token_is_ignored(session):
    connect(session, expires_in=timedelta(days=-1))
    action = approval.approve(session, make(session), StubLinkedIn())
    assert action.status is ActionStatus.APPROVED


def test_publish_failure_is_recorded_and_retryable(session):
    connect(session)
    action = approval.approve(session, make(session), StubLinkedIn(fail=True))
    assert action.status is ActionStatus.FAILED
    assert "boom" in action.error
    action = approval.approve(session, action, StubLinkedIn())
    assert action.status is ActionStatus.DONE


@pytest.mark.parametrize(
    "kind", [ActionKind.PROFILE_UPDATE, ActionKind.COMMENT, ActionKind.DM_REPLY]
)
def test_manual_actions_are_never_sent_by_the_hub(session, kind):
    li = StubLinkedIn()
    connect(session)
    action = approval.approve(session, make(session, kind), li)
    assert action.status is ActionStatus.APPROVED
    assert li.posts == []
    assert approval.mark_done(session, action).status is ActionStatus.DONE


def test_rejected_action_cannot_be_approved(session):
    action = approval.reject(session, make(session))
    with pytest.raises(approval.TransitionError):
        approval.approve(session, action, StubLinkedIn())
