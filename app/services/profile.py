"""The owner's profile draft: section spec, validation, storage and imports.

The spec drives both the server-side validation and the editor in ``static/profile.js``,
so the limits shown while typing are the same ones enforced on save. Limits follow
LinkedIn's own field limits.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from sqlmodel import Session, select

from app.agents.profile_auditor import ProfileAudit
from app.agents.profile_importer import ImportedProfile
from app.agents.profile_optimizer import SECTION_LABELS, ProfileSection
from app.config import get_settings
from app.models import ProfileEntry, ReferenceNote, StoredValue, utcnow

ME = "https://www.linkedin.com/in/me/"
MAX_ENTRIES = 50


def _field(name, label, limit=200, multiline=False, ai=False, kind="text", options=()):
    return {
        "name": name,
        "label": label,
        "limit": limit,
        "multiline": multiline,
        "ai": ai,
        "type": kind,
        "options": list(options),
    }


SECTIONS: list[dict[str, Any]] = [
    {
        "key": "headline",
        "kind": "text",
        "limit": 220,
        "ideal": [120, 220],
        "edit_url": ME,
        "help": "Cargo-alvo + especialidade + stack. É o campo com mais peso na busca.",
    },
    {
        "key": "about",
        "kind": "text",
        "limit": 2600,
        "ideal": [1200, 2600],
        "edit_url": ME,
        "help": "As 3 primeiras linhas aparecem antes do “ver mais”: abra com o posicionamento.",
    },
    {
        "key": "experience",
        "kind": "list",
        "title_field": "title",
        "edit_url": ME + "details/experience/",
        "help": "Bullets de impacto: verbo de ação + o que fez + resultado.",
        "fields": [
            _field("title", "Cargo", 100),
            _field("company", "Empresa", 100),
            _field("dates", "Período", 60),
            _field("location", "Local", 80),
            _field("description", "Descrição", 2000, multiline=True, ai=True),
            _field("confidential", "Números confidenciais (não pedir métricas)", kind="bool"),
        ],
    },
    {
        "key": "education",
        "kind": "list",
        "title_field": "degree",
        "edit_url": ME + "details/education/",
        "help": "Curso, instituição, período e matérias ou atividades relevantes.",
        "fields": [
            _field("school", "Instituição", 100),
            _field("degree", "Curso", 100),
            _field("dates", "Período", 60),
            _field("description", "Atividades e destaques", 1000, multiline=True, ai=True),
        ],
    },
    {
        "key": "skills",
        "kind": "skills",
        "max_items": 100,
        "max_pinned": 3,
        "edit_url": ME + "details/skills/",
        "help": "Até 100 competências. Fixe as 3 mais importantes para a vaga-alvo.",
    },
    {
        "key": "projects",
        "kind": "list",
        "title_field": "name",
        "edit_url": ME + "details/projects/",
        "help": "O que faz, stack, a decisão técnica mais difícil e o link.",
        "fields": [
            _field("name", "Nome", 255),
            _field("stack", "Stack", 200),
            _field("link", "Link", 500),
            _field("description", "Descrição", 2000, multiline=True, ai=True),
        ],
    },
    {
        "key": "certifications",
        "kind": "list",
        "title_field": "name",
        "edit_url": ME + "details/certifications/",
        "help": "Só certificados reais, os mais relevantes para a vaga primeiro.",
        "fields": [
            _field("name", "Nome", 120),
            _field("issuer", "Emissor", 120),
            _field("date", "Data", 60),
            _field("link", "Link da credencial", 500),
        ],
    },
    {
        "key": "featured",
        "kind": "list",
        "title_field": "title",
        "edit_url": ME,
        "help": "Fixe de 2 a 4 links: repositórios, projetos e posts que provam o que você faz.",
        "fields": [
            _field("title", "Título", 100),
            _field("link", "Link", 500),
            _field("why", "Por que um recrutador deveria clicar", 300, multiline=True, ai=True),
        ],
    },
    {
        "key": "languages",
        "kind": "list",
        "title_field": "language",
        "edit_url": ME + "details/languages/",
        "help": "Idioma e nível de proficiência.",
        "fields": [
            _field("language", "Idioma", 60),
            _field(
                "level",
                "Nível",
                kind="select",
                options=[
                    "",
                    "Nível básico",
                    "Proficiência limitada",
                    "Proficiência profissional",
                    "Proficiência profissional completa",
                    "Nativo ou bilíngue",
                ],
            ),
        ],
    },
    {
        "key": "custom_url",
        "kind": "text",
        "limit": 100,
        "ideal": [3, 30],
        "prefix": "linkedin.com/in/",
        "edit_url": "https://www.linkedin.com/public-profile/settings",
        "help": "Curta, com seu nome, só letras minúsculas, números e hífens.",
    },
    {
        "key": "open_to_work",
        "kind": "form",
        "edit_url": ME,
        "help": "Preferências do “Aberto a trabalho”. Recrutadores filtram por elas.",
        "fields": [
            _field("roles", "Cargos (até 5, separados por vírgula)", 300),
            _field("locations", "Localidades", 200),
            _field(
                "workplace",
                "Modelo",
                kind="select",
                options=["", "Presencial", "Híbrido", "Remoto", "Híbrido ou remoto", "Todos"],
            ),
            _field("start", "Início", kind="select", options=["", "Imediato", "Flexível"]),
            _field(
                "visibility",
                "Quem vê",
                kind="select",
                options=["", "Só recrutadores", "Todos (selo #OpenToWork)"],
            ),
        ],
    },
    {
        "key": "photo_banner",
        "kind": "checklist",
        "label": "Foto e capa",
        "edit_url": ME,
        "help": "Perfis com foto recebem muito mais visitas. Marque o que já fez.",
        "items": [
            ["photo", "Foto de rosto, recente, com fundo neutro e boa luz"],
            ["photo_frame", "Rosto ocupando cerca de 60% da foto, olhando para a câmera"],
            ["banner", "Capa personalizada (1584 × 396 px), não a padrão do LinkedIn"],
            ["banner_message", "A capa reforça o posicionamento (stack, área ou projeto)"],
            ["public", "Foto visível para todos os membros, não só conexões"],
        ],
    },
]

for _s in SECTIONS:
    if "label" not in _s:
        _s["label"] = SECTION_LABELS[ProfileSection(_s["key"])]

SPEC = {s["key"]: s for s in SECTIONS}


def text_limit(section: str, field: str = "") -> int:
    """LinkedIn's character limit for a section's text, or one entry field (0 = none)."""
    spec = SPEC[section]
    if field:
        return next((f["limit"] for f in spec.get("fields", []) if f["name"] == field), 0)
    return spec.get("limit", 0)


def empty(section: str) -> Any:
    kind = SPEC[section]["kind"]
    return "" if kind == "text" else [] if kind in ("list", "skills") else {}


# ---------- validation ----------


def validate(section: str, data: Any) -> Any:
    """Return a clean copy of ``data`` or raise ``ValueError`` with a pt-BR message."""
    if section not in SPEC:
        raise ValueError(f"Seção desconhecida: {section}")
    spec = SPEC[section]
    kind = spec["kind"]
    label = spec["label"]
    if kind == "text":
        if not isinstance(data, str):
            raise ValueError(f"{label}: texto esperado.")
        data = data.strip() if section == "custom_url" else data
        _limit(label, data, spec["limit"])
        if section == "custom_url" and data and not re.fullmatch(r"[a-z0-9-]{3,100}", data):
            raise ValueError("URL personalizada: use 3 a 100 letras minúsculas, números ou hífens.")
        return data
    if kind == "skills":
        if not isinstance(data, list) or len(data) > spec["max_items"]:
            raise ValueError(f"{label}: no máximo {spec['max_items']} competências.")
        out = []
        for item in data:
            name = str((item or {}).get("name", "")).strip() if isinstance(item, dict) else ""
            _limit(label, name, 80)
            if name:
                out.append({"name": name, "pinned": bool(item.get("pinned"))})
        if sum(s["pinned"] for s in out) > spec["max_pinned"]:
            raise ValueError(f"{label}: fixe no máximo {spec['max_pinned']}.")
        return out
    if kind == "list":
        if not isinstance(data, list):
            raise ValueError(f"{label}: lista esperada.")
        if len(data) > MAX_ENTRIES:
            raise ValueError(f"{label}: no máximo {MAX_ENTRIES} itens.")
        return [_fields(label, spec["fields"], item) for item in data]
    if kind == "form":
        return _fields(label, spec["fields"], data)
    if kind == "checklist":
        if not isinstance(data, dict):
            raise ValueError(f"{label}: formato inválido.")
        return {key: bool(data.get(key)) for key, _ in spec["items"]}
    raise ValueError(f"{label}: tipo desconhecido.")


def _fields(label: str, fields: list[dict], item: Any) -> dict:
    if not isinstance(item, dict):
        raise ValueError(f"{label}: formato inválido.")
    out: dict[str, Any] = {}
    for f in fields:
        value = item.get(f["name"], False if f["type"] == "bool" else "")
        if f["type"] == "bool":
            out[f["name"]] = bool(value)
            continue
        value = "" if value is None else str(value)
        if f["type"] == "select" and value not in f["options"]:
            raise ValueError(f"{label}: valor inválido em {f['label']}.")
        _limit(f"{label} · {f['label']}", value, f["limit"])
        out[f["name"]] = value
    return out


def _limit(label: str, value: str, limit: int) -> None:
    if len(value) > limit:
        raise ValueError(f"{label}: {len(value)} caracteres, o limite é {limit}.")


# ---------- storage ----------


def load_all(session: Session) -> dict[str, Any]:
    rows = {r.section: r.data for r in session.exec(select(ProfileEntry)).all()}
    return {s["key"]: rows.get(s["key"], empty(s["key"])) for s in SECTIONS}


def save(session: Session, section: str, data: Any) -> ProfileEntry:
    clean = validate(section, data)
    row = session.get(ProfileEntry, section)
    if row is None:
        row = ProfileEntry(section=section, data=clean)
    else:
        row.data = clean
        row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def get_value(session: Session, key: str) -> StoredValue | None:
    return session.get(StoredValue, key)


def put_value(session: Session, key: str, value: dict | list) -> StoredValue:
    row = session.get(StoredValue, key) or StoredValue(key=key, value=value)
    row.value = value
    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


# ---------- text rendering (copy button, AI prompts) ----------


def to_text(section: str, data: Any) -> str:
    spec = SPEC[section]
    kind = spec["kind"]
    if kind == "text":
        return data or ""
    if kind == "skills":
        return ", ".join(s["name"] + (" (fixada)" if s.get("pinned") else "") for s in data)
    if kind == "list":
        return "\n\n".join(entry_text(section, e) for e in data)
    if kind == "form":
        return "\n".join(
            f"{f['label']}: {data[f['name']]}" for f in spec["fields"] if data.get(f["name"])
        )
    return "\n".join(f"[{'x' if data.get(key) else ' '}] {text}" for key, text in spec["items"])


def entry_text(section: str, entry: dict) -> str:
    fields = SPEC[section]["fields"]
    head = " · ".join(
        entry[f["name"]]
        for f in fields
        if f["type"] != "bool" and not f["multiline"] and entry.get(f["name"])
    )
    body = "\n".join(entry[f["name"]] for f in fields if f["multiline"] and entry.get(f["name"]))
    return "\n".join(p for p in (head, body) if p)


def profile_text(data: dict[str, Any]) -> str:
    """The whole draft as tagged text, for agents that compare profiles."""
    return "\n".join(
        f"<{s['key']}>\n{to_text(s['key'], data[s['key']])}\n</{s['key']}>"
        for s in SECTIONS
        if data.get(s["key"])
    )


# ---------- imports ----------

AUDIT_SECTIONS_KEY = "latest_audit_sections"
BENCHMARK_KEY = "benchmark"


def remember_audit(session: Session, audit: ProfileAudit) -> None:
    sections = {s.section.value: s.text for s in audit.current_sections if s.text.strip()}
    if sections:
        put_value(session, AUDIT_SECTIONS_KEY, sections)


def import_from_audit(session: Session) -> list[str]:
    stored = get_value(session, AUDIT_SECTIONS_KEY)
    if stored is None:
        raise LookupError("Nenhuma auditoria com texto das seções ainda. Audite o PDF primeiro.")
    updated = []
    for section, text in stored.value.items():
        if section not in SPEC:
            continue
        data = _from_text(section, text)
        if data:
            save(session, section, data)
            updated.append(section)
    return updated


def _from_text(section: str, text: str) -> Any:
    spec = SPEC[section]
    kind = spec["kind"]
    if kind == "text":
        value = text.strip()[: spec["limit"]]
        if section == "custom_url":
            value = value.rsplit("/in/", 1)[-1].strip("/ ").lower()
            return value if re.fullmatch(r"[a-z0-9-]{3,100}", value) else ""
        return value
    if kind == "skills":
        names = [n.strip(" -•·") for n in re.split(r"[,\n•·|]", text)]
        return [{"name": n[:80], "pinned": False} for n in dict.fromkeys(names) if n][:100]
    if kind == "list":
        title_field = spec["title_field"]
        body = next((f for f in spec["fields"] if f["multiline"]), None)
        entries = []
        for block in re.split(r"\n\s*\n", text.strip())[:MAX_ENTRIES]:
            first, _, rest = block.strip().partition("\n")
            entry = {f["name"]: False if f["type"] == "bool" else "" for f in spec["fields"]}
            entry[title_field] = first[:100]
            if body:
                entry[body["name"]] = rest.strip()[: body["limit"]]
            entries.append(entry)
        return entries
    return None


def import_profile(session: Session, imported: ImportedProfile) -> list[str]:
    """Save every section the importer found. Empty sections keep the current draft."""
    data: dict[str, Any] = {
        "headline": imported.headline[:220],
        "about": imported.about[:2600],
        "experience": [
            {**e.model_dump(), "description": e.description[:2000], "confidential": False}
            for e in imported.experience
        ],
        "education": [
            {**e.model_dump(), "description": e.description[:1000]} for e in imported.education
        ],
        "skills": [
            {"name": n[:80], "pinned": False} for n in dict.fromkeys(imported.skills) if n.strip()
        ][:100],
        "projects": [
            {**p.model_dump(), "description": p.description[:2000]} for p in imported.projects
        ],
        "certifications": [c.model_dump() for c in imported.certifications],
        "languages": [
            {"language": lang.language, "level": _level(lang.level)} for lang in imported.languages
        ],
        "custom_url": _from_text("custom_url", imported.custom_url),
    }
    updated = []
    for section, value in data.items():
        if not value:
            continue
        if isinstance(value, list):
            value = [_clip(section, e) for e in value][:MAX_ENTRIES]
        try:
            save(session, section, value)
        except ValueError:
            continue  # one odd section must not lose the others
        updated.append(section)
    return updated


def _clip(section: str, entry: dict) -> dict:
    fields = SPEC[section].get("fields")
    if not fields:
        return entry
    return {
        f["name"]: entry.get(f["name"], False)
        if f["type"] == "bool"
        else str(entry.get(f["name"], ""))[: f["limit"]]
        for f in fields
    }


def _level(text: str) -> str:
    options = SPEC["languages"]["fields"][1]["options"]
    low = text.lower()
    for keyword, option in (
        ("nativ", "Nativo ou bilíngue"),
        ("bil", "Nativo ou bilíngue"),
        ("native", "Nativo ou bilíngue"),
        ("complet", "Proficiência profissional completa"),
        ("full", "Proficiência profissional completa"),
        ("limit", "Proficiência limitada"),
        ("profis", "Proficiência profissional"),
        ("professional", "Proficiência profissional"),
        ("básic", "Nível básico"),
        ("basic", "Nível básico"),
        ("elementary", "Nível básico"),
    ):
        if keyword in low:
            return option
    return text if text in options else ""


# ---------- references ----------


def search_links() -> list[dict[str, str]]:
    """LinkedIn people-search URLs the owner opens in their own browser.

    The hub never fetches these pages: the API does not allow member search and
    scraping it would put the account at risk.
    """
    s = get_settings()
    roles = s.roles or ["Software Engineer"]
    queries = [f"{role} {s.target_location}".strip() for role in roles]
    queries += [f"{roles[0]} {company}" for company in s.companies]
    return [
        {
            "label": q,
            "url": "https://www.linkedin.com/search/results/people/?keywords=" + quote(q),
        }
        for q in dict.fromkeys(queries)
    ]


def benchmark_target() -> str:
    s = get_settings()
    roles = " / ".join(s.roles) or "Software Engineer"
    companies = ", ".join(s.companies) or "big techs and banks"
    return f"{roles} candidates aiming at {companies}"


def save_reference(session: Session, label: str, analysis) -> ReferenceNote:
    note = ReferenceNote(
        label=label.strip() or "Referência",
        summary=analysis.summary,
        patterns=[p.model_dump(mode="json") for p in analysis.patterns],
        keywords=list(analysis.keywords),
        avoid=list(analysis.avoid),
    )
    session.add(note)
    session.commit()
    session.refresh(note)
    return note
