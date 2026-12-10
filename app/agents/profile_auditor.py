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

MAX_PDF_BYTES = 10 * 1024 * 1024


class CriterionScore(BaseModel):
    criterion: str
    score: int = Field(description="0 to 10")
    finding: str = Field(description="What is good or missing, one or two sentences")


class Recommendation(BaseModel):
    priority: int = Field(description="1 = do this first, 2 = important, 3 = nice to have")
    section: str = Field(description="Profile section the change applies to")
    change: str = Field(description="The concrete change to make")
    why: str = Field(description="How it helps with recruiters")


class SectionText(BaseModel):
    section: ProfileSection
    text: str = Field(description="The section's current text, copied verbatim")


class ProfileAudit(BaseModel):
    overall_score: int = Field(description="0 to 100")
    summary: str = Field(description="Two or three sentences on the profile as a whole")
    criteria: list[CriterionScore]
    recommendations: list[Recommendation] = Field(description="Ordered by priority")
    sections_to_rewrite: list[ProfileSection] = Field(
        description="Sections weak enough that a full rewrite is worth drafting"
    )
    current_sections: list[SectionText] = Field(
        description="Current text of each profile section found in the input (headline, about, "
        "experience, education, skills, projects, certifications, languages...)"
    )


class InvalidPDF(ValueError):
    pass


def validate_pdf(data: bytes) -> bytes:
    if not data:
        raise InvalidPDF("O arquivo está vazio.")
    if len(data) > MAX_PDF_BYTES:
        raise InvalidPDF("O PDF passa de 10 MB.")
    if not data.startswith(b"%PDF-"):
        raise InvalidPDF("O arquivo não é um PDF.")
    return data


class ProfileAuditor(Agent):
    name = "profile_auditor"
    role = (
        "You audit LinkedIn profiles the way a senior technical recruiter at a big tech or a "
        "large bank would screen them for Software Engineer and Forward Deployed Engineer "
        "roles. You are specific and honest: score what is there, not what could be."
    )

    def run(self, profile: dict[ProfileSection, str]) -> tuple[Action, ProfileAudit]:
        """Audit a profile pasted section by section."""
        sections = "\n".join(
            f"<{s.value}>\n{text.strip() or '(empty)'}\n</{s.value}>" for s, text in profile.items()
        )
        return self._audit(sections, source=sections, pdfs=())

    def run_pdf(self, pdf: bytes, filename: str = "perfil.pdf") -> tuple[Action, ProfileAudit]:
        """Audit the PDF that LinkedIn exports via "More > Save to PDF"."""
        intro = (
            "The attached PDF is the owner's LinkedIn profile exported with 'Save to PDF'. "
            "It may also list contact info, languages, certifications and education: use them "
            "for the proof-of-work criterion."
        )
        return self._audit(intro, source=f"PDF enviado: {filename}", pdfs=(validate_pdf(pdf),))

    def _audit(self, profile_block: str, source: str, pdfs) -> tuple[Action, ProfileAudit]:
        criteria = "\n".join(f"- {c}" for c in CRITERIA)
        prompt = (
            "Audit this LinkedIn profile. Score each criterion below, give an overall score, "
            "and list the concrete changes to make, most impactful first. Mark a section for "
            "rewrite only when it scores 6 or less. Also copy the current text of each section "
            f"you find.\n\nCriteria:\n{criteria}\n\n{profile_block}"
        )
        audit = self.llm.generate(
            system=self.system_prompt(), prompt=prompt, schema=ProfileAudit, pdfs=pdfs
        )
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
            context=source,
        )
        return action, audit
