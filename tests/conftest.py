import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("LLM_PROVIDER", "fake")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

from app import db  # noqa: E402
from app.llm import FakeLLM, get_llm  # noqa: E402
from app.main import app, get_linkedin  # noqa: E402


@pytest.fixture
def session():
    SQLModel.metadata.drop_all(db.engine)
    SQLModel.metadata.create_all(db.engine)
    with Session(db.engine) as s:
        yield s


@pytest.fixture
def fake_llm():
    return FakeLLM()


class StubLinkedIn:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.posts: list[str] = []

    def create_post(self, access_token, author_urn, text):
        from app.linkedin.client import LinkedInError

        if self.fail:
            raise LinkedInError("boom")
        self.posts.append(text)
        return f"urn:li:share:{len(self.posts)}"


@pytest.fixture
def client(session, fake_llm):
    app.dependency_overrides[get_llm] = lambda: fake_llm
    app.dependency_overrides[get_linkedin] = lambda: None
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
