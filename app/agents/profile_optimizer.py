from enum import StrEnum

from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.models import Action, ActionKind


class ProfileSection(StrEnum):
    HEADLINE = "headline"
    ABOUT = "about"
    EXPERIENCE = "experience"
    EDUCATION = "education"
    SKILLS = "skills"
    PROJECTS = "projects"
    CERTIFICATIONS = "certifications"
    FEATURED = "featured"
    LANGUAGES = "languages"
    CUSTOM_URL = "custom_url"
    OPEN_TO_WORK = "open_to_work"

    @property
    def label(self) -> str:
        return SECTION_LABELS[self]


SECTION_LABELS = {
    ProfileSection.HEADLINE: "Título (headline)",
    ProfileSection.ABOUT: "Sobre",
    ProfileSection.EXPERIENCE: "Experiência",
    ProfileSection.EDUCATION: "Formação acadêmica",
    ProfileSection.SKILLS: "Competências",
    ProfileSection.PROJECTS: "Projetos",
    ProfileSection.CERTIFICATIONS: "Licenças e certificados",
    ProfileSection.FEATURED: "Em destaque",
    ProfileSection.LANGUAGES: "Idiomas",
    ProfileSection.CUSTOM_URL: "URL personalizada",
    ProfileSection.OPEN_TO_WORK: "Aberto a trabalho",
}

SECTION_GUIDE = {
    ProfileSection.HEADLINE: "Headline, at most 220 characters, keyword-rich for recruiter search.",
    ProfileSection.ABOUT: "About section, at most 2600 characters, the first 3 lines must hook.",
    ProfileSection.EXPERIENCE: "One experience entry: impact-first bullets, strong verbs, metrics.",
    ProfileSection.EDUCATION: (
        "Education entries: degree, school, dates, and one line on relevant coursework or "
        "activities (at most 1000 characters each)."
    ),
    ProfileSection.SKILLS: "An ordered list of up to 15 skills, most relevant to SWE/FDE first.",
    ProfileSection.PROJECTS: (
        "Project entries: what it does, the stack, the hardest technical decision and the "
        "link, at most 2000 characters each."
    ),
    ProfileSection.CERTIFICATIONS: (
        "Licenses and certifications: keep the real ones, order them by relevance to the "
        "target roles, and suggest which are worth highlighting. Never invent one."
    ),
    ProfileSection.FEATURED: (
        "Featured section: which 2 to 4 links to pin (projects, posts, repos) and a short "
        "title for each that tells a recruiter why to click."
    ),
    ProfileSection.LANGUAGES: "Languages with a LinkedIn proficiency level for each.",
    ProfileSection.CUSTOM_URL: (
        "A custom public profile URL handle: 3 to 100 characters, lowercase letters, numbers "
        "and hyphens, based on the owner's name. Return only the handle."
    ),
    ProfileSection.OPEN_TO_WORK: (
        "Open to work preferences: job titles (up to 5), locations, workplace types and "
        "start date that fit the target roles."
    ),
}


class ProfileSuggestion(BaseModel):
    proposed_text: str = Field(description="Text ready to paste into the LinkedIn section")
    changes: list[str] = Field(description="Bullet list of what changed and why")
    keywords: list[str] = Field(description="Recruiter search keywords covered")


class ProfileOptimizer(Agent):
    name = "profile_optimizer"
    role = (
        "You are a technical recruiter turned profile coach. You rewrite LinkedIn profile "
        "sections so a software engineer ranks in recruiter searches for Software Engineer "
        "and Forward Deployed Engineer roles at big techs and banks."
    )

    def suggest(
        self, section: ProfileSection, current_text: str, note: str = ""
    ) -> ProfileSuggestion:
        prompt = (
            f"Rewrite this LinkedIn profile section. {SECTION_GUIDE[section]}\n\n"
            f"<current_{section}>\n{current_text or '(empty)'}\n</current_{section}>"
        )
        if note:
            prompt += f"\n\n{note}"
        return self.llm.generate(
            system=self.system_prompt(), prompt=prompt, schema=ProfileSuggestion
        )

    def run(self, section: ProfileSection, current_text: str, note: str = "") -> Action:
        return self.to_action(section, current_text, self.suggest(section, current_text, note))

    def to_action(
        self, section: ProfileSection, current_text: str, result: ProfileSuggestion
    ) -> Action:
        return Action(
            kind=ActionKind.PROFILE_UPDATE,
            agent=self.name,
            title=f"Atualizar {section.value}",
            content=result.proposed_text,
            rationale=rationale_text(result.changes, result.keywords),
            target=section.value,
            context=current_text,
        )


def rationale_text(changes: list[str], keywords: list[str]) -> str:
    rationale = "\n".join(f"- {c}" for c in changes)
    if keywords:
        rationale += "\nPalavras-chave: " + ", ".join(keywords)
    return rationale
