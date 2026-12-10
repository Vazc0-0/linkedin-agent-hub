"""Reads LinkedIn's "Save to PDF" export into structured sections for the profile editor."""

from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.agents.profile_auditor import validate_pdf


class ImportedExperience(BaseModel):
    title: str
    company: str
    dates: str = Field(description="As written, e.g. 'abr 2026 - o momento'")
    location: str
    description: str = Field(description="Copied verbatim, empty if there is none")


class ImportedEducation(BaseModel):
    school: str
    degree: str
    dates: str
    description: str


class ImportedProject(BaseModel):
    name: str
    description: str
    stack: str
    link: str


class ImportedCertification(BaseModel):
    name: str
    issuer: str
    date: str
    link: str


class ImportedLanguage(BaseModel):
    language: str
    level: str


class ImportedProfile(BaseModel):
    headline: str
    about: str
    experience: list[ImportedExperience]
    education: list[ImportedEducation]
    skills: list[str] = Field(description="Skill names in the order they appear")
    projects: list[ImportedProject]
    certifications: list[ImportedCertification]
    languages: list[ImportedLanguage]
    custom_url: str = Field(description="The handle after linkedin.com/in/, empty if absent")


class ProfileImporter(Agent):
    name = "profile_importer"
    role = (
        "You extract a LinkedIn profile into structured fields. You copy text exactly as it "
        "appears, you never rewrite or improve it, and you leave a field empty when the "
        "profile does not have it."
    )

    def run_pdf(self, pdf: bytes) -> ImportedProfile:
        prompt = (
            "The attached PDF is a LinkedIn profile exported with 'Save to PDF'. Extract every "
            "section into the schema. Copy the text verbatim. Use an empty string or an empty "
            "list for anything that is not in the PDF."
        )
        return self.llm.generate(
            system=self.system_prompt(),
            prompt=prompt,
            schema=ImportedProfile,
            pdfs=(validate_pdf(pdf),),
        )
