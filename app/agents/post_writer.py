from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.models import Action, ActionKind, SourceKind


class PostDraft(BaseModel):
    title: str = Field(description="Short internal title for the approval queue")
    body: str = Field(description="Full post text, ready to publish on LinkedIn")
    hashtags: list[str] = Field(description="3 to 5 hashtags without the # sign")
    rationale: str = Field(description="One or two sentences on why this angle attracts recruiters")


SOURCE_LABEL = {
    SourceKind.PROJECT: "a project I built",
    SourceKind.ACHIEVEMENT: "an achievement",
    SourceKind.STUDY: "something I studied or learned",
}


class PostWriter(Agent):
    name = "post_writer"
    role = (
        "You write LinkedIn posts for a software engineer who wants visibility with "
        "recruiters at big techs and banks for Software Engineer and Forward Deployed "
        "Engineer roles. Posts show technical depth, ownership and customer impact."
    )

    def run(self, kind: SourceKind, title: str, details: str, link: str = "") -> Action:
        prompt = (
            f"Write one LinkedIn post about {SOURCE_LABEL[kind]}.\n\n"
            f"<title>{title}</title>\n<details>\n{details}\n</details>\n"
            + (f"<link>{link}</link>\n" if link else "")
            + "Structure: a hook line, the problem, what I did and the technical decisions, "
            "the result or lesson, and a question that invites comments. 900 to 1500 characters."
        )
        draft = self.llm.generate(system=self.system_prompt(), prompt=prompt, schema=PostDraft)
        tags = " ".join(f"#{t.lstrip('#')}" for t in draft.hashtags[:5])
        body = draft.body.rstrip()
        if link and link not in body:
            body += f"\n\n{link}"
        return Action(
            kind=ActionKind.POST,
            agent=self.name,
            title=draft.title,
            content=f"{body}\n\n{tags}".strip(),
            rationale=draft.rationale,
            context=f"[{kind}] {title}\n{details}",
        )
