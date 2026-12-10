from enum import StrEnum

from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.models import Action, ActionKind


class ProfileSection(StrEnum):
    HEADLINE = "headline"
    ABOUT = "about"
    EXPERIENCE = "experience"
    SKILLS = "skills"


SECTION_GUIDE = {
    ProfileSection.HEADLINE: "Headline, at most 220 characters, keyword-rich for recruiter search.",
    ProfileSection.ABOUT: "About section, at most 2600 characters, the first 3 lines must hook.",
    ProfileSection.EXPERIENCE: "One experience entry: impact-first bullets, strong verbs, metrics.",
    ProfileSection.SKILLS: "An ordered list of up to 15 skills, most relevant to SWE/FDE first.",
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

    def run(self, section: ProfileSection, current_text: str) -> Action:
        prompt = (
            f"Rewrite this LinkedIn profile section. {SECTION_GUIDE[section]}\n\n"
            f"<current_{section}>\n{current_text or '(empty)'}\n</current_{section}>"
        )
        result = self.llm.generate(
            system=self.system_prompt(), prompt=prompt, schema=ProfileSuggestion
        )
        rationale = "\n".join(f"- {c}" for c in result.changes)
        if result.keywords:
            rationale += "\nPalavras-chave: " + ", ".join(result.keywords)
        return Action(
            kind=ActionKind.PROFILE_UPDATE,
            agent=self.name,
            title=f"Atualizar {section.value}",
            content=result.proposed_text,
            rationale=rationale,
            target=section.value,
            context=current_text,
        )
