r"""The approval workflow: the only path from an agent draft to LinkedIn.

PENDING --approve--> APPROVED --(post: publish via API)--> DONE | FAILED
   |                     \--(profile/comment/DM: user applies it)--> DONE
   \--reject--> REJECTED
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlmodel import Session, select

from app.linkedin.client import LinkedInClient, LinkedInError
from app.models import Action, ActionKind, ActionStatus, LinkedInToken, utcnow


class TransitionError(ValueError):
    pass


def _require(action: Action, *allowed: ActionStatus) -> None:
    if action.status not in allowed:
        raise TransitionError(f"Action {action.id} is {action.status}, expected {allowed}")


def _save(session: Session, action: Action) -> Action:
    action.updated_at = utcnow()
    session.add(action)
    session.commit()
    session.refresh(action)
    return action


def enqueue(session: Session, action: Action) -> Action:
    action.status = ActionStatus.PENDING
    return _save(session, action)


def edit(session: Session, action: Action, content: str) -> Action:
    _require(action, ActionStatus.PENDING, ActionStatus.FAILED)
    action.content = content.strip()
    return _save(session, action)


def reject(session: Session, action: Action) -> Action:
    _require(action, ActionStatus.PENDING, ActionStatus.FAILED)
    action.status = ActionStatus.REJECTED
    return _save(session, action)


def mark_done(session: Session, action: Action) -> Action:
    """The owner confirms they applied a manual action on LinkedIn."""
    _require(action, ActionStatus.APPROVED)
    action.status = ActionStatus.DONE
    return _save(session, action)


def current_token(session: Session) -> LinkedInToken | None:
    token = session.exec(select(LinkedInToken).order_by(LinkedInToken.id.desc())).first()
    if token is None:
        return None
    expires = token.expires_at
    if expires.tzinfo is None:  # SQLite drops tzinfo
        expires = expires.replace(tzinfo=UTC)
    return token if expires > datetime.now(UTC) else None


def approve(session: Session, action: Action, linkedin: LinkedInClient | None) -> Action:
    """Approve an action. Posts are published right away when LinkedIn is connected."""
    _require(action, ActionStatus.PENDING, ActionStatus.FAILED)
    action.status = ActionStatus.APPROVED
    action.error = ""
    if action.kind is ActionKind.POST:
        token = current_token(session)
        if linkedin is None or token is None:
            action.error = "Aprovado. Conecte o LinkedIn para publicar."
        else:
            try:
                action.external_id = linkedin.create_post(
                    token.access_token, token.person_urn, action.content
                )
                action.status = ActionStatus.DONE
            except LinkedInError as exc:
                action.status = ActionStatus.FAILED
                action.error = str(exc)
    return _save(session, action)


def publish_approved(session: Session, action: Action, linkedin: LinkedInClient) -> Action:
    """Publish a post that was approved before LinkedIn was connected."""
    _require(action, ActionStatus.APPROVED)
    if action.kind is not ActionKind.POST:
        raise TransitionError("Only posts can be published through the API")
    action.status = ActionStatus.PENDING
    return approve(session, action, linkedin)
