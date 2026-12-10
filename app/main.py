"""FastAPI app: the approval hub plus the endpoints that run the agents."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlmodel import Session, func, select

from app import db
from app.agents import Engagement, PostWriter, ProfileOptimizer, ProfileSection
from app.agents.profile_auditor import MAX_PDF_BYTES, InvalidPDF
from app.agents.profile_importer import ProfileImporter
from app.agents.profile_optimizer import rationale_text
from app.agents.reference_analyst import ReferenceAnalyst
from app.agents.section_reviewer import RewriteMode, SectionReviewer
from app.config import get_settings
from app.linkedin.client import LinkedInClient, LinkedInError, new_state
from app.llm import LLM, LLMError, get_llm
from app.models import (
    Action,
    ActionKind,
    ActionStatus,
    LinkedInToken,
    ReferenceNote,
    SourceKind,
)
from app.services import approval, workflows
from app.services import profile as profile_store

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
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": f"Erro inesperado ({type(exc).__name__})."}, 500)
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
    remember = lambda audit: profile_store.remember_audit(session, audit)  # noqa: E731
    return _run(session, lambda: workflows.audit_profile(llm, profile, remember))


@app.post("/agents/audit-pdf")
async def run_profile_audit_pdf(
    session: SessionDep, llm: LLMDep, pdf: Annotated[UploadFile, File()]
):
    data = await pdf.read(MAX_PDF_BYTES + 1)
    filename = pdf.filename or "perfil.pdf"
    # The LLM call blocks for minutes: run it off the event loop so the hub stays responsive.
    return await run_in_threadpool(
        _run,
        session,
        lambda: workflows.audit_profile_pdf(
            llm, data, filename, lambda audit: profile_store.remember_audit(session, audit)
        ),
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


# ---------- Profile editor ----------
# JSON endpoints for /profile. They are plain `def`, so FastAPI runs them in its
# threadpool: a slow LLM call never blocks the rest of the hub.


def _api_error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _llm_call(fn):
    """Run an agent call and turn its expected failures into JSON errors."""
    try:
        return fn()
    except LLMError as exc:
        return _api_error(f"Erro do agente: {exc}", 502)
    except InvalidPDF as exc:
        return _api_error(f"PDF inválido: {exc}", 400)


def _section(section: str) -> str:
    if section not in profile_store.SPEC:
        raise HTTPException(404, "Seção desconhecida")
    return section


def _optimizable(section: str) -> ProfileSection:
    try:
        return ProfileSection(section)
    except ValueError as exc:
        raise HTTPException(400, "Esta seção não tem sugestão por IA") from exc


@app.get("/profile")
def profile_page(request: Request, session: SessionDep):
    s = get_settings()
    return templates.TemplateResponse(
        request,
        "profile.html",
        {
            "boot": {
                "sections": profile_store.SECTIONS,
                "data": profile_store.load_all(session),
                "keywords": s.keywords,
                "has_audit": profile_store.get_value(session, profile_store.AUDIT_SECTIONS_KEY)
                is not None,
            }
        },
    )


@app.get("/api/profile")
def get_profile(session: SessionDep):
    return profile_store.load_all(session)


class SectionBody(BaseModel):
    data: Any


@app.put("/api/profile/{section}")
def put_profile_section(section: str, body: SectionBody, session: SessionDep):
    try:
        row = profile_store.save(session, _section(section), body.data)
    except ValueError as exc:
        return _api_error(str(exc), 422)
    return {"ok": True, "data": row.data, "updated_at": row.updated_at.isoformat()}


class SuggestBody(BaseModel):
    text: str = ""
    entry: bool = False  # rewrite one entry's description instead of the whole section
    confidential: bool = False


@app.post("/api/profile/{section}/suggest")
def suggest_profile_section(section: str, body: SuggestBody, llm: LLMDep):
    target = _optimizable(_section(section))
    note = _entry_notes(body.entry, body.confidential, "Rewrite")
    result = _llm_call(lambda: ProfileOptimizer(llm).suggest(target, body.text, note))
    if isinstance(result, JSONResponse):
        return result
    return {
        "proposed_text": result.proposed_text,
        "changes": result.changes,
        "keywords": result.keywords,
    }


def _entry_notes(entry: bool, confidential: bool, verb: str) -> str:
    notes = []
    if entry:
        notes.append(
            f"{verb} only this single entry's description. Return just the description text, "
            "without the title, company or dates."
        )
    if confidential:
        notes.append(
            "The numbers of this entry are confidential: never add metrics, clients or values. "
            "Describe the impact qualitatively."
        )
    return " ".join(notes)


MAX_PASTE = 20_000  # pasted text may exceed LinkedIn's limit, but not without bound


class ReviewBody(BaseModel):
    text: str = Field(max_length=MAX_PASTE)
    entry: bool = False
    field: str = ""  # entry field the text belongs to, e.g. "description"
    confidential: bool = False


class RewriteBody(ReviewBody):
    mode: RewriteMode
    instruction: str = Field(default="", max_length=500)


def _length(section: str, body: ReviewBody) -> dict:
    limit = profile_store.text_limit(section, body.field if body.entry else "")
    return {"length": len(body.text), "limit": limit, "over": max(len(body.text) - limit, 0)}


@app.post("/api/profile/{section}/review")
def review_profile_text(section: str, body: ReviewBody, llm: LLMDep):
    """Evaluate any pasted text for a section, even text longer than LinkedIn allows."""
    target = _optimizable(_section(section))
    if not body.text.strip():
        return _api_error("Cole ou escreva um texto para avaliar.", 422)
    length = _length(section, body)
    note = _entry_notes(body.entry, body.confidential, "Evaluate")
    result = _llm_call(
        lambda: SectionReviewer(llm).review(target, body.text, length["limit"], note)
    )
    if isinstance(result, JSONResponse):
        return result
    return {**result.model_dump(), **length}


@app.post("/api/profile/{section}/rewrite")
def rewrite_profile_text(section: str, body: RewriteBody, llm: LLMDep):
    """Quick adjustments: shorten to the limit, more technical, English version..."""
    target = _optimizable(_section(section))
    if not body.text.strip():
        return _api_error("Cole ou escreva um texto para ajustar.", 422)
    if body.mode is RewriteMode.CUSTOM and not body.instruction.strip():
        return _api_error("Escreva a instrução personalizada.", 422)
    length = _length(section, body)
    note = _entry_notes(body.entry, body.confidential, "Adjust")
    result = _llm_call(
        lambda: SectionReviewer(llm).rewrite(
            target, body.text, body.mode, length["limit"], body.instruction, note
        )
    )
    if isinstance(result, JSONResponse):
        return result
    limit = length["limit"]
    return {
        "text": result.text,
        "changes": result.changes,
        "mode": body.mode.value,
        "length": len(result.text),
        "limit": limit,
        "over": max(len(result.text) - limit, 0) if limit else 0,
    }


class QueueBody(BaseModel):
    content: str
    current_text: str = ""
    changes: list[str] = []
    keywords: list[str] = []


@app.post("/api/profile/{section}/queue")
def queue_profile_section(section: str, body: QueueBody, session: SessionDep):
    target = _optimizable(_section(section))
    if not body.content.strip():
        return _api_error("O texto sugerido está vazio.", 422)
    action = Action(
        kind=ActionKind.PROFILE_UPDATE,
        agent="profile_optimizer",
        title=f"Atualizar {target.value}",
        content=body.content,
        rationale=rationale_text(body.changes, body.keywords),
        target=target.value,
        context=body.current_text,
    )
    approval.enqueue(session, action)
    return {"ok": True, "id": action.id}


@app.post("/api/profile/import/audit")
def import_profile_from_audit(session: SessionDep):
    try:
        updated = profile_store.import_from_audit(session)
    except LookupError as exc:
        return _api_error(str(exc), 404)
    return {"updated": updated, "data": profile_store.load_all(session)}


@app.post("/api/profile/import/pdf")
def import_profile_from_pdf(session: SessionDep, llm: LLMDep, pdf: Annotated[UploadFile, File()]):
    data = pdf.file.read(MAX_PDF_BYTES + 1)
    imported = _llm_call(lambda: ProfileImporter(llm).run_pdf(data))
    if isinstance(imported, JSONResponse):
        return imported
    updated = profile_store.import_profile(session, imported)
    return {"updated": updated, "data": profile_store.load_all(session)}


# ---------- References ----------


def _note_json(note: ReferenceNote) -> dict:
    return {
        "id": note.id,
        "label": note.label,
        "summary": note.summary,
        "patterns": note.patterns,
        "keywords": note.keywords,
        "avoid": note.avoid,
        "created_at": note.created_at.isoformat(),
    }


def _benchmark_json(session: Session) -> dict | None:
    stored = profile_store.get_value(session, profile_store.BENCHMARK_KEY)
    if stored is None:
        return None
    return {**stored.value, "updated_at": stored.updated_at.isoformat()}


@app.get("/api/references")
def get_references(session: SessionDep):
    notes = session.exec(select(ReferenceNote).order_by(ReferenceNote.id.desc())).all()
    return {
        "links": profile_store.search_links(),
        "benchmark": _benchmark_json(session),
        "notes": [_note_json(n) for n in notes],
    }


@app.post("/api/references/analyze")
def analyze_reference(
    session: SessionDep,
    llm: LLMDep,
    label: Annotated[str, Form()] = "",
    text: Annotated[str, Form()] = "",
    pdf: Annotated[UploadFile | None, File()] = None,
):
    pdfs = [pdf.file.read(MAX_PDF_BYTES + 1)] if pdf is not None and pdf.filename else []
    if not pdfs and len(text.strip()) < 80:
        return _api_error("Cole o texto do perfil de referência ou envie o PDF dele.", 422)
    mine = profile_store.profile_text(profile_store.load_all(session))
    analysis = _llm_call(lambda: ReferenceAnalyst(llm).analyze(mine, text, pdfs))
    if isinstance(analysis, JSONResponse):
        return analysis
    return _note_json(profile_store.save_reference(session, label, analysis))


@app.delete("/api/references/{note_id}")
def delete_reference(note_id: int, session: SessionDep):
    note = session.get(ReferenceNote, note_id)
    if note is None:
        raise HTTPException(404, "Referência não encontrada")
    session.delete(note)
    session.commit()
    return {"ok": True}


@app.post("/api/references/benchmark")
def refresh_benchmark(session: SessionDep, llm: LLMDep):
    result = _llm_call(lambda: ReferenceAnalyst(llm).benchmark(profile_store.benchmark_target()))
    if isinstance(result, JSONResponse):
        return result
    profile_store.put_value(session, profile_store.BENCHMARK_KEY, result.model_dump(mode="json"))
    return _benchmark_json(session)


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
