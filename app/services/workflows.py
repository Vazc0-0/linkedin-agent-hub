"""Multi-agent workflows that chain agents together."""

from app.agents import ProfileAuditor, ProfileOptimizer, ProfileSection
from app.llm import LLM
from app.models import Action


def audit_profile(llm: LLM, profile: dict[ProfileSection, str]) -> list[Action]:
    """Audit the whole profile, then draft rewrites for the sections the auditor flagged.

    Returns the audit report followed by one rewrite draft per weak section. All of them
    go to the approval queue; nothing is applied automatically.
    """
    report, audit = ProfileAuditor(llm).run(profile)
    optimizer = ProfileOptimizer(llm)
    weak = list(dict.fromkeys(audit.sections_to_rewrite))  # dedupe, keep order
    rewrites = [optimizer.run(section, profile.get(section, "")) for section in weak]
    return [report, *rewrites]
