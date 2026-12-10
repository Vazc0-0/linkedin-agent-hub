"""FastAPI app: the approval hub plus the endpoints that run the agents."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, func, select

from app import db
from app.agents import Engagement, PostWriter, ProfileOptimizer, ProfileSection
from app.agents.profile_auditor import MAX_PDF_BYTES, InvalidPDF
from app.config import get_settings
from app.linkedin.client import LinkedInClient, LinkedInError, new_state
from app.llm import LLM, LLMError, get_llm
from app.models import Action, ActionKind, ActionStatus, LinkedInToken, SourceKind
from app.services import approval, workflows

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
logger = logging.getLogger("hub")
WEB = Path(__file__).parent / "web"
templates = Jinja2Templates(directory=WEB / "templates")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="LinkedIn Agent Hub", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")

SessionDep = Annotated[Session, Depends(db.get_session)]


def get_linkedin() -> LinkedInClient | None:
    s = get_settings()
    if not s.linkedin_configured:
        return None
    return LinkedInClient(
        s.linkedin_client_id,
        s.linkedin_client_secret,
        s.linkedin_redirect_uri,
        s.linkedin_api_version,
    )


LLMDep = Annotated[LLM, Depends(get_llm)]
LinkedInDep = Annotated[LinkedInClient | None, Depends(get_linkedin)]


def _back(status: str = "pending", flash: str = "", error: bool = False) -> RedirectResponse:
    query = {"status": status}
    if flash:
        query["flash"] = flash
    if error:
        query["level"] = "error"
    return RedirectResponse(f"/?{urlencode(query)}", status_code=303)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    """Never show a bare 500: log the traceback and send the user back with a message."""
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return _back(flash=f"Erro inesperado ({type(exc).__name__}). Veja o terminal.", error=True)


def _get(session: Session, action_id: int) -> Action:
    action = session.get(Action, action_id)
    if action is None:
        raise HTTPException(404, "Action not found")
    return action


# ---------- Hub ----------


@app.get("/")
def hub(
    request: Request,
    session: SessionDep,
    status: str = "pending",
    flash: str = "",
    level: str = "info",
):
    try:
        selected = ActionStatus(status)
    except ValueError:
        selected = ActionStatus.PENDING
    actions = session.exec(
        select(Action).where(Action.status == selected).order_by(Action.id)
    ).all()
    counts = dict(session.exec(select(Action.status, func.count()).group_by(Action.status)).all())
    return templates.TemplateResponse(
        request,
        "hub.html",
        {
            "actions": actions,
            "selected": selected,
            "statuses": list(ActionStatus),
            "counts": counts,
            "flash": flash,
            "flash_error": level == "error",
            "linkedin_connected": approval.current_token(session) is not None,
            "linkedin_configured": get_settings().linkedin_configured,
        },
    )


@app.get("/new")
def new_form(request: Request):
    return templates.TemplateResponse(
        request,
        "new.html",
        {"source_kinds": list(SourceKind), "sections": list(ProfileSection)},
    )


# ---------- Agents ----------


def _run(session: Session, make_actions) -> RedirectResponse:
    try:
        result = make_actions()
    except LLMError as exc:
        return _back(flash=f"Erro do agente: {exc}", error=True)
    except InvalidPDF as exc:
        return _back(flash=f"PDF inválido: {exc}", error=True)
    actions = result if isinstance(result, list) else [result]
    for action in actions:
        approval.enqueue(session, action)
    n = len(actions)
    return _back(flash=f"{n} rascunho(s) novo(s) na fila de aprovação.")


@app.post("/agents/post")
def run_post_writer(
    session: SessionDep,
    llm: LLMDep,
    kind: Annotated[SourceKind, Form()],
    title: Annotated[str, Form()],
    details: Annotated[str, Form()],
    link: Annotated[str, Form()] = "",
):
    return _run(session, lambda: PostWriter(llm).run(kind, title, details, link))


@app.post("/agents/profile")
def run_profile_optimizer(
    session: SessionDep,
    llm: LLMDep,
    section: Annotated[ProfileSection, Form()],
    current_text: Annotated[str, Form()] = "",
):
    return _run(session, lambda: ProfileOptimizer(llm).run(section, current_text))


@app.post("/agents/audit")
def run_profile_audit(
    session: SessionDep,
    llm: LLMDep,
    headline: Annotated[str, Form()] = "",
    about: Annotated[str, Form()] = "",
    experience: Annotated[str, Form()] = "",
    skills: Annotated[str, Form()] = "",
):
    profile = {
        ProfileSection.HEADLINE: headline,
        ProfileSection.ABOUT: about,
        ProfileSection.EXPERIENCE: experience,
        ProfileSection.SKILLS: skills,
    }
    return _run(session, lambda: workflows.audit_profile(llm, profile))


@app.post("/agents/audit-pdf")
async def run_profile_audit_pdf(
    session: SessionDep, llm: LLMDep, pdf: Annotated[UploadFile, File()]
):
    data = await pdf.read(MAX_PDF_BYTES + 1)
    filename = pdf.filename or "perfil.pdf"
    # The LLM call blocks for minutes: run it off the event loop so the hub stays responsive.
    return await run_in_threadpool(
        _run, session, lambda: workflows.audit_profile_pdf(llm, data, filename)
    )


@app.post("/agents/comment")
def run_comment(
    session: SessionDep,
    llm: LLMDep,
    post_text: Annotated[str, Form()],
    author: Annotated[str, Form()] = "",
    post_url: Annotated[str, Form()] = "",
):
    return _run(session, lambda: Engagement(llm).comment_on_post(post_text, author, post_url))


@app.post("/agents/message")
def run_message_reply(
    session: SessionDep,
    llm: LLMDep,
    conversation: Annotated[str, Form()],
    contact: Annotated[str, Form()] = "",
):
    return _run(session, lambda: Engagement(llm).reply_to_message(conversation, contact))


# ---------- Approval actions ----------


@app.post("/actions/{action_id}/edit")
def edit_action(action_id: int, session: SessionDep, content: Annotated[str, Form()]):
    action = _get(session, action_id)
    _guard(lambda: approval.edit(session, action, content))
    return _back(action.status.value, "Texto atualizado.")


@app.post("/actions/{action_id}/approve")
def approve_action(
    action_id: int,
    session: SessionDep,
    linkedin: LinkedInDep,
    content: Annotated[str | None, Form()] = None,
):
    action = _get(session, action_id)
    if content is not None and content.strip() != action.content:
        _guard(lambda: approval.edit(session, action, content))  # approve what is on screen
    action = _guard(lambda: approval.approve(session, action, linkedin))
    msg = {
        ActionStatus.DONE: "Publicado no LinkedIn.",
        ActionStatus.FAILED: "Falha ao publicar, veja o erro.",
    }.get(action.status, "Aprovado.")
    return _back("pending", msg)


@app.post("/actions/{action_id}/reject")
def reject_action(action_id: int, session: SessionDep):
    _guard(lambda: approval.reject(session, _get(session, action_id)))
    return _back("pending", "Rejeitado.")


@app.post("/actions/{action_id}/done")
def mark_done(action_id: int, session: SessionDep):
    _guard(lambda: approval.mark_done(session, _get(session, action_id)))
    return _back("approved", "Marcado como aplicado.")


@app.post("/actions/{action_id}/publish")
def publish(action_id: int, session: SessionDep, linkedin: LinkedInDep):
    if linkedin is None:
        return _back("approved", "LinkedIn não configurado.")
    action = _guard(lambda: approval.publish_approved(session, _get(session, action_id), linkedin))
    return _back(action.status.value, "Publicado." if action.status is ActionStatus.DONE else "")


def _guard(fn):
    try:
        return fn()
    except approval.TransitionError as exc:
        raise HTTPException(409, str(exc)) from exc


# ---------- LinkedIn OAuth ----------

_pending_states: set[str] = set()


@app.get("/linkedin/connect")
def linkedin_connect(linkedin: LinkedInDep):
    if linkedin is None:
        return _back(flash="Configure LINKEDIN_CLIENT_ID e LINKEDIN_CLIENT_SECRET no .env.")
    state = new_state()
    _pending_states.add(state)
    return RedirectResponse(linkedin.authorization_url(state), status_code=303)


@app.get("/linkedin/callback")
def linkedin_callback(
    session: SessionDep,
    linkedin: LinkedInDep,
    code: str = "",
    state: str = "",
    error: str = "",
):
    if error or linkedin is None:
        return _back(flash=f"LinkedIn não conectado: {error or 'não configurado'}")
    if state not in _pending_states:
        raise HTTPException(400, "Invalid OAuth state")
    _pending_states.discard(state)
    try:
        token = linkedin.exchange_code(code)
        urn = linkedin.person_urn(token.access_token)
    except LinkedInError as exc:
        return _back(flash=str(exc))
    session.add(
        LinkedInToken(access_token=token.access_token, person_urn=urn, expires_at=token.expires_at)
    )
    session.commit()
    return _back(flash="LinkedIn conectado.")


@app.get("/health")
def health():
    return {"ok": True, "kinds": [k.value for k in ActionKind]}
