"""Multi-agent workflows that chain agents together."""

from concurrent.futures import ThreadPoolExecutor

from app.agents import ProfileAuditor, ProfileOptimizer, ProfileSection
from app.agents.profile_auditor import ProfileAudit
from app.llm import LLM
from app.models import Action

MAX_REWRITES = 4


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
    weak = list(dict.fromkeys(audit.sections_to_rewrite))[:MAX_REWRITES]  # dedupe, keep order
    if not weak:
        return []
    # Rewrites are independent, so run them in parallel instead of one after another.
    with ThreadPoolExecutor(max_workers=len(weak)) as pool:
        return list(pool.map(lambda s: optimizer.run(s, provided.get(s) or found.get(s, "")), weak))
