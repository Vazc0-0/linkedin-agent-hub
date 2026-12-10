"""Learns from strong profiles in related areas without copying anyone.

The LinkedIn API does not let an app search or read other members' profiles, and scraping
breaks the User Agreement. So references come from the owner: a profile they admire, pasted
or exported to PDF. The analyst extracts patterns, never text, and the benchmark describes
what strong profiles usually contain, with illustrative examples instead of real people.
"""

from collections.abc import Sequence

from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.agents.profile_auditor import validate_pdf
from app.agents.profile_optimizer import ProfileSection

NO_COPY = """\
Rules for references:
- Never copy sentences from the reference profile. Describe the pattern in your own words.
- Do not name the reference person, their employer or their clients in your answer.
- Apply patterns only with facts from the owner's persona; never borrow the reference's
  experience, numbers or achievements.
"""


class ReferencePattern(BaseModel):
    section: ProfileSection
    pattern: str = Field(description="What the reference does well, in your own words")
    how_to_apply: str = Field(description="How the owner can apply it with their own facts")


class ReferenceAnalysis(BaseModel):
    summary: str = Field(description="Two sentences: why this profile works for recruiters")
    patterns: list[ReferencePattern] = Field(description="Ordered by impact, at most 12")
    keywords: list[str] = Field(description="Search keywords the reference ranks for")
    avoid: list[str] = Field(description="Things in the reference not worth copying")


class BenchmarkSection(BaseModel):
    section: ProfileSection
    patterns: list[str] = Field(description="What strong profiles usually have, 2 to 5 items")
    illustrative_example: str = Field(
        description="A short example written for the owner with persona facts only"
    )


class Benchmark(BaseModel):
    target: str = Field(description="The kind of profile this benchmark describes")
    sections: list[BenchmarkSection]


class ReferenceAnalyst(Agent):
    name = "reference_analyst"
    role = (
        "You are a technical recruiter who has screened thousands of software engineering "
        "profiles at big techs and banks. You explain which patterns make a profile stand "
        f"out, so the owner can apply them to their own profile.\n\n{NO_COPY}"
    )

    def analyze(
        self, my_profile: str, reference_text: str = "", pdfs: Sequence[bytes] = ()
    ) -> ReferenceAnalysis:
        pdfs = tuple(validate_pdf(p) for p in pdfs)
        source = (
            "The reference profile is the attached PDF."
            if pdfs
            else f"<reference_profile>\n{reference_text}\n</reference_profile>"
        )
        prompt = (
            "Compare a reference LinkedIn profile the owner admires with the owner's current "
            "profile. List the patterns worth adopting, per section, and how the owner can "
            f"apply each one with their own facts.\n\n{source}\n\n"
            f"<owner_profile>\n{my_profile or '(empty)'}\n</owner_profile>"
        )
        return self.llm.generate(
            system=self.system_prompt(), prompt=prompt, schema=ReferenceAnalysis, pdfs=pdfs
        )

    def benchmark(self, target: str) -> Benchmark:
        sections = ", ".join(s.value for s in ProfileSection)
        prompt = (
            f"Describe what strong LinkedIn profiles of {target} usually contain, section by "
            f"section ({sections}). These are common patterns, not real people: never name "
            "anyone. For each section give 2 to 5 patterns and one short illustrative example "
            "written for the owner using only facts from the persona."
        )
        return self.llm.generate(system=self.system_prompt(), prompt=prompt, schema=Benchmark)
