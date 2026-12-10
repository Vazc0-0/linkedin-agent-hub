"""Evaluates and adjusts any text the owner pastes for a profile section.

Unlike the Profile Optimizer, which drafts a full rewrite, the reviewer works on text the
owner brings (it may be longer than LinkedIn allows): it scores it, says what to fix, and
applies quick, targeted rewrites such as "shorten to the limit" or "English version".
"""

from enum import StrEnum

from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.agents.profile_optimizer import SECTION_GUIDE, ProfileSection

TARGET = "Junior Software Engineer and Forward Deployed Engineer roles at big techs and banks"


class RewriteMode(StrEnum):
    SHORTEN = "shorten"
    TECHNICAL = "technical"
    BIG_TECH = "big_tech"
    BANKS = "banks"
    ENGLISH = "english"
    GRAMMAR = "grammar"
    CUSTOM = "custom"


MODE_PROMPTS = {
    RewriteMode.SHORTEN: (
        "Shorten the text so it fits in {limit} characters, keeping the strongest facts, "
        "the keywords and the owner's voice. Cut repetition and filler first."
    ),
    RewriteMode.TECHNICAL: (
        "Make the text more technical: name the real technologies, architecture and "
        "engineering decisions already mentioned, using the vocabulary engineers use."
    ),
    RewriteMode.BIG_TECH: (
        "Adjust the text for recruiters at big techs (Google, Microsoft, Amazon, Meta): "
        "ownership, scale, fundamentals, problem solving and impact, with their keywords."
    ),
    RewriteMode.BANKS: (
        "Adjust the text for recruiters at banks and fintechs (Itaú, Bradesco, BTG, Nubank): "
        "reliability, security, integrations, data and automation, with their keywords."
    ),
    RewriteMode.ENGLISH: (
        "Translate the text into natural, professional English for global recruiters. Keep "
        "the meaning and the facts; do not translate product or technology names."
    ),
    RewriteMode.GRAMMAR: (
        "Fix only grammar, spelling, punctuation and flow. Keep the content, the structure "
        "and the language of the original."
    ),
    RewriteMode.CUSTOM: "Follow this instruction from the owner: {instruction}",
}

MODE_LABELS = {
    RewriteMode.SHORTEN: "Encurtar para o limite",
    RewriteMode.TECHNICAL: "Mais técnico",
    RewriteMode.BIG_TECH: "Foco em big tech",
    RewriteMode.BANKS: "Foco em bancos",
    RewriteMode.ENGLISH: "Versão em inglês",
    RewriteMode.GRAMMAR: "Corrigir gramática",
    RewriteMode.CUSTOM: "Instrução personalizada",
}


class Fix(BaseModel):
    priority: int = Field(description="1 = do this first, 2 = important, 3 = nice to have")
    issue: str = Field(description="What is wrong, quoting at most a few words of the text")
    how: str = Field(description="The concrete change to make")


class SectionReview(BaseModel):
    score: int = Field(description="0 to 10")
    verdict: str = Field(description="One or two sentences on the text as a whole")
    strengths: list[str] = Field(description="What already works, at most 5")
    fixes: list[Fix] = Field(description="Ordered by priority, concrete and specific")
    missing_keywords: list[str] = Field(description="Recruiter search terms worth adding")
    generic_phrases: list[str] = Field(description="Cliches or vague phrases found in the text")
    length_note: str = Field(description="Whether the length fits the section and LinkedIn")


class SectionRewrite(BaseModel):
    text: str = Field(description="The adjusted text, ready to paste into LinkedIn")
    changes: list[str] = Field(description="What changed and why, at most 6 items")


class SectionReviewer(Agent):
    name = "section_reviewer"
    role = (
        "You are a technical recruiter turned profile coach. You review LinkedIn profile text "
        f"for {TARGET}: you are specific, honest and practical, and you never invent facts."
    )

    def review(self, section: ProfileSection, text: str, limit: int = 0, note: str = ""):
        prompt = (
            f"Evaluate this text for the LinkedIn {section.value} section. "
            f"{SECTION_GUIDE[section]} {_length(text, limit)} Score it from 0 to 10 for "
            f"{TARGET}, list what works, the fixes in priority order, the recruiter keywords "
            f"it misses and any generic phrases.{_note(note)}\n\n"
            f"<text>\n{text}\n</text>"
        )
        return self.llm.generate(system=self.system_prompt(), prompt=prompt, schema=SectionReview)

    def rewrite(
        self,
        section: ProfileSection,
        text: str,
        mode: RewriteMode,
        limit: int = 0,
        instruction: str = "",
        note: str = "",
    ) -> SectionRewrite:
        task = MODE_PROMPTS[mode].format(limit=limit, instruction=instruction.strip())
        if limit and mode is not RewriteMode.SHORTEN:
            task += f" The result must fit in {limit} characters."
        prompt = (
            f"Adjust this text for the LinkedIn {section.value} section. {task} Use only facts "
            "that are in the text or in the persona. Write with correct spelling and every "
            "accent of the output language (e.g. 'Ciência da Computação', never 'Ciencia da "
            f"Computacao').{_note(note)}\n\n<text>\n{text}\n</text>"
        )
        result = self.llm.generate(
            system=self.system_prompt(), prompt=prompt, schema=SectionRewrite
        )
        if limit and len(result.text) > limit:  # models miscount: one stricter retry
            retry = (
                f"{prompt}\n\nYour previous version had {len(result.text)} characters. The "
                f"hard limit is {limit}: cut it further."
            )
            result = self.llm.generate(
                system=self.system_prompt(), prompt=retry, schema=SectionRewrite
            )
        return result


def _length(text: str, limit: int) -> str:
    if not limit:
        return ""
    if len(text) > limit:
        return f"It has {len(text)} characters, {len(text) - limit} over LinkedIn's {limit} limit."
    return f"It has {len(text)} of LinkedIn's {limit} characters."


def _note(note: str) -> str:
    return f"\n\n{note}" if note else ""
