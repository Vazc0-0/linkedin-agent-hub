from pathlib import Path

from app.config import get_settings
from app.llm import LLM

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
# persona.local.md holds the owner's real data and is git-ignored;
# persona.md is the public template used when no local file exists.
PERSONA_PATHS = (CONFIG_DIR / "persona.local.md", CONFIG_DIR / "persona.md")

GUARDRAILS = """\
Rules you always follow:
- Use only facts present in the persona or in the user's input. Never invent employers,
  numbers, certifications or results. If a detail is missing, write around it.
- Everything you write is a draft that the owner reviews before anything is published.
- Write as the owner, in first person, in {language}.
- LinkedIn has no markdown rendering: plain text, line breaks, no **bold** or # headings.
"""


def load_persona() -> str:
    for path in PERSONA_PATHS:
        if path.exists():
            return path.read_text(encoding="utf-8")
    return "(no persona file found)"


class Agent:
    name: str = "agent"
    role: str = ""

    def __init__(self, llm: LLM) -> None:
        self.llm = llm

    def system_prompt(self) -> str:
        language = get_settings().content_language
        return (
            f"{self.role}\n\n"
            f"{GUARDRAILS.format(language=language)}\n"
            f"<persona>\n{load_persona()}\n</persona>"
        )
