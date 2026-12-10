from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.agents.profile_optimizer import ProfileSection
from app.models import Action, ActionKind

CRITERIA = [
    "Headline: role + specialty + keywords recruiters search for (SWE, FDE)",
    "About: hook in the first 3 lines, clear story, proof of impact, call to action",
    "Experience: impact-first bullets with metrics, not task lists",
    "Skills: ordered by relevance to SWE/FDE, top 3 pinned deliberately",
    "Proof of work: projects, GitHub, Featured section, certifications",
    "Consistency: same positioning across headline, about and experience",
    "Recruiter search fit: keywords for big tech and banking roles (e.g. Python, cloud, APIs)",
]


class CriterionScore(BaseModel):
    criterion: str
    score: int = Field(description="0 to 10")
    finding: str = Field(description="What is good or missing, one or two sentences")


class Recommendation(BaseModel):
    priority: int = Field(description="1 = do this first, 2 = important, 3 = nice to have")
    section: str = Field(description="Profile section the change applies to")
    change: str = Field(description="The concrete change to make")
    why: str = Field(description="How it helps with recruiters")


class ProfileAudit(BaseModel):
    overall_score: int = Field(description="0 to 100")
    summary: str = Field(description="Two or three sentences on the profile as a whole")
    criteria: list[CriterionScore]
    recommendations: list[Recommendation] = Field(description="Ordered by priority")
    sections_to_rewrite: list[ProfileSection] = Field(
        description="Sections weak enough that a full rewrite is worth drafting"
    )


class ProfileAuditor(Agent):
    name = "profile_auditor"
    role = (
        "You audit LinkedIn profiles the way a senior technical recruiter at a big tech or a "
        "large bank would screen them for Software Engineer and Forward Deployed Engineer "
        "roles. You are specific and honest: score what is there, not what could be."
    )

    def run(self, profile: dict[ProfileSection, str]) -> tuple[Action, ProfileAudit]:
        sections = "\n".join(
            f"<{s.value}>\n{text.strip() or '(empty)'}\n</{s.value}>" for s, text in profile.items()
        )
        criteria = "\n".join(f"- {c}" for c in CRITERIA)
        prompt = (
            "Audit this LinkedIn profile. Score each criterion below, give an overall score, "
            "and list the concrete changes to make, most impactful first. Mark a section for "
            f"rewrite only when it scores 6 or less.\n\nCriteria:\n{criteria}\n\n{sections}"
        )
        audit = self.llm.generate(system=self.system_prompt(), prompt=prompt, schema=ProfileAudit)
        recs = sorted(audit.recommendations, key=lambda r: r.priority)
        content = f"{audit.summary}\n\nMudanças recomendadas:\n" + "\n".join(
            f"{i}. [P{r.priority} · {r.section}] {r.change}\n   Por quê: {r.why}"
            for i, r in enumerate(recs, 1)
        )
        rationale = "\n".join(
            f"{c.score}/10  {c.criterion}\n      {c.finding}" for c in audit.criteria
        )
        action = Action(
            kind=ActionKind.PROFILE_AUDIT,
            agent=self.name,
            title=f"Auditoria do perfil: {audit.overall_score}/100",
            content=content,
            rationale=rationale,
            target="perfil completo",
            context=sections,
        )
        return action, audit
