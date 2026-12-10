"""Persistence models.

Every piece of work an agent produces becomes an ``Action`` that waits in the
approval queue. Nothing reaches LinkedIn until a human approves it.
"""

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class ActionKind(StrEnum):
    POST = "post"  # published through the official API after approval
    PROFILE_AUDIT = "profile_audit"  # report with a score and prioritized changes
    PROFILE_UPDATE = "profile_update"  # applied by hand (API has no profile write)
    COMMENT = "comment"  # applied by hand (comment API is partner-only)
    DM_REPLY = "dm_reply"  # applied by hand (messaging API is partner-only)

    @property
    def auto_executable(self) -> bool:
        return self is ActionKind.POST

    @property
    def label(self) -> str:
        return {
            ActionKind.POST: "Post",
            ActionKind.PROFILE_AUDIT: "Auditoria",
            ActionKind.PROFILE_UPDATE: "Perfil",
            ActionKind.COMMENT: "Comentário",
            ActionKind.DM_REPLY: "Mensagem",
        }[self]


class ActionStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    DONE = "done"  # published by the hub, or marked as applied by the user
    FAILED = "failed"


class SourceKind(StrEnum):
    PROJECT = "project"
    ACHIEVEMENT = "achievement"
    STUDY = "study"


class Action(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: ActionKind
    status: ActionStatus = ActionStatus.PENDING
    agent: str
    title: str
    content: str  # the text that will be published / applied
    rationale: str = ""  # why the agent suggests this (shown in the hub)
    target: str = ""  # profile section, post URL, or conversation the action refers to
    context: str = ""  # the input the agent worked from
    external_id: str = ""  # e.g. LinkedIn post URN once published
    error: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class LinkedInToken(SQLModel, table=True):
    """OAuth token for the single account the hub manages."""

    id: int | None = Field(default=None, primary_key=True)
    access_token: str
    person_urn: str
    expires_at: datetime


class ProfileEntry(SQLModel, table=True):
    """The owner's working draft of one LinkedIn profile section, edited in /profile.

    ``data`` is a string for text sections, a list of entries for list sections and a
    dict for form and checklist sections (see ``app.services.profile.SECTIONS``).
    """

    section: str = Field(primary_key=True)
    data: dict | list | str = Field(sa_column=Column(JSON, nullable=False))
    updated_at: datetime = Field(default_factory=utcnow)


class StoredValue(SQLModel, table=True):
    """Small JSON cache: the latest audit's extracted sections, the benchmark."""

    key: str = Field(primary_key=True)
    value: dict | list = Field(sa_column=Column(JSON, nullable=False))
    updated_at: datetime = Field(default_factory=utcnow)


class ReferenceNote(SQLModel, table=True):
    """Patterns the Reference Analyst found in a profile the owner admires.

    Only the analysis is stored, never the reference profile's text.
    """

    id: int | None = Field(default=None, primary_key=True)
    label: str
    summary: str
    patterns: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    keywords: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    avoid: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
