from pydantic import BaseModel, Field

from app.agents.base import Agent
from app.models import Action, ActionKind


class ReplyDraft(BaseModel):
    reply: str = Field(description="The reply text, ready to paste")
    rationale: str = Field(description="Why this reply is relevant and builds the relationship")


class Engagement(Agent):
    name = "engagement"
    role = (
        "You help a software engineer engage on LinkedIn: thoughtful comments on posts and "
        "polite, useful replies to direct messages. Add a concrete insight or question; never "
        "write generic praise like 'Great post!'. Keep it short and human."
    )

    def comment_on_post(self, post_text: str, author: str = "", post_url: str = "") -> Action:
        prompt = (
            "Draft a comment for this LinkedIn post. 1 to 4 sentences.\n\n"
            f"<author>{author or 'unknown'}</author>\n<post>\n{post_text}\n</post>"
        )
        draft = self.llm.generate(system=self.system_prompt(), prompt=prompt, schema=ReplyDraft)
        return Action(
            kind=ActionKind.COMMENT,
            agent=self.name,
            title=f"Comentar post de {author or 'conexão'}",
            content=draft.reply,
            rationale=draft.rationale,
            target=post_url,
            context=post_text,
        )

    def reply_to_message(self, conversation: str, contact: str = "") -> Action:
        prompt = (
            "Draft a reply to the last message in this LinkedIn conversation. If it is a "
            "recruiter, show interest and propose next steps without committing to dates.\n\n"
            f"<contact>{contact or 'unknown'}</contact>\n<conversation>\n{conversation}\n"
            "</conversation>"
        )
        draft = self.llm.generate(system=self.system_prompt(), prompt=prompt, schema=ReplyDraft)
        return Action(
            kind=ActionKind.DM_REPLY,
            agent=self.name,
            title=f"Responder {contact or 'mensagem'}",
            content=draft.reply,
            rationale=draft.rationale,
            target=contact,
            context=conversation,
        )
