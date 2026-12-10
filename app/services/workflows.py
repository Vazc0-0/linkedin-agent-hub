"""Multi-agent workflows that chain agents together."""

from app.agents import ProfileAuditor, ProfileOptimizer, ProfileSection
from app.agents.profile_auditor import ProfileAudit
from app.llm import LLM
from app.models import Action


def audit_profile(llm: LLM, profile: dict[ProfileSection, str]) -> list[Action]:
    """Audit a pasted profile, then draft rewrites for the sections the auditor flagged."""
    report, audit = ProfileAuditor(llm).run(profile)
    return [report, *_rewrites(llm, audit, profile)]


def audit_profile_pdf(llm: LLM, pdf: bytes, filename: str) -> list[Action]:
    """Same workflow, starting from LinkedIn's "Save to PDF" export."""
    report, audit = ProfileAuditor(llm).run_pdf(pdf, filename)
    return [report, *_rewrites(llm, audit, {})]


def _rewrites(llm: LLM, audit: ProfileAudit, provided: dict[ProfileSection, str]) -> list[Action]:
    """One Profile Optimizer draft per weak section. Nothing is applied automatically."""
    found = {s.section: s.text for s in audit.current_sections}
    optimizer = ProfileOptimizer(llm)
    weak = list(dict.fromkeys(audit.sections_to_rewrite))  # dedupe, keep order
    return [optimizer.run(s, provided.get(s) or found.get(s, "")) for s in weak]
