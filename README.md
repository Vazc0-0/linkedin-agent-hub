<div align="center">

# LinkedIn Agent Hub

**A multi-agent assistant that runs a LinkedIn presence, with a human approving every action.**

[![CI](https://github.com/Vazc0-0/linkedin-agent-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/Vazc0-0/linkedin-agent-hub/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Gemini%20(free)%20%7C%20Claude-D97757)
![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

<img src="docs/screenshots/profile-editor.png" alt="Profile editor with a section per LinkedIn field, live scores and tips" width="860">

</div>

---

## Overview

Keeping a LinkedIn profile sharp and posting consistently takes time that engineers would rather
spend building. **LinkedIn Agent Hub** delegates that work to a team of AI agents while keeping
the owner fully in control:

- **Agents draft.** Posts about projects and studies, a scored audit of the profile, rewrites of
  any profile section, comments, replies to messages, and lessons from profiles the owner admires.
- **A human decides.** Every draft lands in an approval queue where it can be edited, approved or
  rejected. Nothing is published, sent or applied without an explicit approval.
- **The official API executes.** Approved posts go out through LinkedIn's Posts API. Actions the
  API does not allow become one-click manual steps instead of risky browser automation.

It runs **at zero cost** on the Gemini API free tier, and switches to Claude with one setting.

## Features

| | |
|---|---|
| **Profile editor** | One card per LinkedIn section (headline, about, experience, education, skills, projects, certifications, featured, languages, custom URL, open to work, photo and banner), with LinkedIn's character limits, autosave and a deep link to edit each section on linkedin.com. |
| **Live quality hints** | While you type, the browser scores every section and the whole profile: length against the limit, target keywords, weak phrases, bullets that start with action verbs, numbers (unless an entry is marked confidential). |
| **Evaluate and adjust any text** | *Avaliar / ajustar com IA* on every section and entry: paste any text, even longer than LinkedIn allows, and get a 0-10 review (what works, prioritized fixes, missing keywords, generic phrases, length check) or a one-click rewrite: shorten to the limit, more technical, big tech focus, banks focus, English version, grammar fix, or your own instruction. The rewrite is shown with a word-level diff. |
| **AI per section** | *Sugerir com IA* on any section, or on one experience or project entry, shows the rewrite side by side with the current text. Use it in the draft or send it to the approval queue. |
| **Profile audit from PDF** | Upload LinkedIn's *Save to PDF* export. The auditor scores the profile 0-100 against seven recruiter criteria, lists prioritized changes and triggers rewrites of the weak sections. |
| **Import** | Fill the editor from the PDF (structured extraction) or from the latest audit. |
| **References** | People-search links for your target roles and companies, a Reference Analyst that learns patterns from a profile you admire without copying it, and a cached benchmark of what strong profiles contain. Matching tips appear next to the section you are editing. |
| **Post drafting** | Turns a project, achievement or study into a structured post: hook, problem, decisions, result and a question that invites comments. |
| **Engagement** | Drafts comments that add an insight instead of "Great post!", and replies to recruiter messages. |
| **Approval hub** | One queue for everything, with status tabs, inline editing, the agent's rationale and the input it worked from. |
| **Grounded in real facts** | Every agent reads a single persona file and is instructed never to invent experience, numbers or employers. |

## Architecture

```mermaid
flowchart LR
    subgraph Inputs
        PDF[Profile PDF]
        ED[Profile editor]
        REF[Reference profile]
        SRC[Project / study]
        TXT[Post or DM text]
    end

    subgraph Agents["Agents (Gemini or Claude, structured output)"]
        AUD[Profile Auditor]
        IMP[Profile Importer]
        OPT[Profile Optimizer]
        REV[Section Reviewer]
        RA[Reference Analyst]
        PW[Post Writer]
        ENG[Engagement]
    end

    PDF --> AUD -- weak sections --> OPT
    PDF --> IMP --> ED
    AUD -- extracted sections --> ED
    ED -- "Sugerir com IA" --> OPT
    ED -- "Avaliar / ajustar" --> REV
    REF --> RA -- patterns and benchmark --> ED
    SRC --> PW
    TXT --> ENG

    AUD & OPT & PW & ENG --> Q[(Approval queue)]
    Q --> HUB{{Owner reviews in the hub}}
    HUB -- post approved --> API[LinkedIn Posts API]
    HUB -- profile / comment / DM approved --> MAN[Copy-ready text + deep link]
```

### Approval workflow

The workflow is an explicit state machine in [`app/services/approval.py`](app/services/approval.py).
It is the only code path that can reach LinkedIn, and the web layer can call nothing else.
Invalid transitions return `409 Conflict`.

```mermaid
stateDiagram-v2
    [*] --> Pending: agent drafts
    Pending --> Pending: edit
    Pending --> Rejected: reject
    Pending --> Approved: approve
    Approved --> Done: post published via API
    Approved --> Done: owner applied it manually
    Approved --> Failed: API error
    Failed --> Approved: retry
    Failed --> Rejected: reject
```

### Agents

| Agent | Input | Output | Reaches LinkedIn via |
|---|---|---|---|
| **Profile Auditor** | Profile PDF or pasted sections | Score 0-100, per-criterion findings, prioritized changes, extracted section text | Report in the hub |
| **Profile Importer** | Profile PDF | Every section as structured fields, copied verbatim | Fills the profile editor |
| **Section Reviewer** | Any text pasted for a section or entry | Score 0-10, strengths, prioritized fixes, keyword gaps, generic phrases; or a targeted rewrite | Profile editor (then draft or queue) |
| **Profile Optimizer** | One section or one entry | Rewrite tuned for recruiter search, list of changes, keywords | Copy + deep link (no public profile API) |
| **Reference Analyst** | A profile the owner admires, plus the owner's draft | Patterns per section and how to apply them; a benchmark of strong profiles | Tips in the profile editor |
| **Post Writer** | Project, achievement or study | Post with hashtags and the reasoning behind its angle | **Posts API, automatically after approval** |
| **Engagement** | A post, or a message thread | Comment or reply with rationale | Copy + deep link (partner-only APIs) |

## The profile editor

Open **Meu perfil** in the top bar. Each section is a card with the fields LinkedIn has, and
the limits are the ones LinkedIn enforces (220 characters for the headline, 2,600 for About,
2,000 per experience description, 100 skills with 3 pinned, and so on). The same spec
([`app/services/profile.py`](app/services/profile.py)) drives the form in the browser and the
validation on the server.

- **Autosave.** Every change is saved through `PUT /api/profile/{section}` after a short pause.
  The draft lives only in the hub's database; nothing changes on LinkedIn until you paste it.
- **Live hints, no LLM.** Scores and hints are computed in the browser as you type, so they are
  instant and free. Keywords come from `PROFILE_KEYWORDS`. An experience marked *números
  confidenciais* is never asked for metrics, and the optimizer is told not to add any.
- **AI suggestions.** The suggestion appears next to the current text and is editable. *Usar no
  rascunho* replaces the draft; *Enviar para a fila* creates a pending profile update in the
  approval queue.
- **Evaluate or adjust pasted text.** *Avaliar / ajustar com IA* opens a panel with the
  current text, or anything you paste, with no length cap (the counter turns red and shows how
  many characters are over the limit). *Avaliar com IA* returns a structured review; the quick
  buttons rewrite the text for a goal, and *Encurtar para o limite* retries once if the model
  misses the limit. Results show before and after with a word-level diff, and can be used in the
  draft, evaluated again or sent to the queue. Open it straight from a link with
  `/profile?avaliar=about` (any section key works).
- **Import.** *Importar do PDF* extracts every section from LinkedIn's PDF export; *Importar da
  última auditoria* reuses the text the auditor already extracted.

<p align="center">
<img src="docs/screenshots/profile-evaluate.png" alt="Evaluate and adjust panel open on the About section, with the character-limit ruler and quick rewrites" width="860">
</p>

### Interface

The front end is server-rendered Jinja, vanilla JS and one CSS file, with no build step and no
external fonts or CDNs. It uses neutral graphite surfaces with one ink-teal accent, system fonts
with a monospaced face for scores and counters, and a 4px spacing grid. Every field with a
LinkedIn limit has a thin ruler under it that fills toward the limit and turns red past it.
Rewrites are shown like proof marks: cuts struck through in red, insertions underlined in teal.
Keyboard focus is always visible, async results are announced to screen readers, and the
layout works down to 375px wide.

## References without scraping

The LinkedIn API does not let an app search members or read other people's profiles, and
automating the website breaks the User Agreement and can get the account restricted. So the
references panel never fetches LinkedIn:

1. **Search links.** Ready-made people-search URLs for each target role and company
   (`TARGET_ROLES`, `TARGET_COMPANIES`, `TARGET_LOCATION`). They open in your own browser,
   under your own session.
2. **Reference Analyst.** Paste the text of a profile you admire, or upload its PDF. The agent
   compares it with your draft and returns patterns per section and how to apply them with your
   own facts. It is instructed never to copy sentences or name the person, and only the
   analysis is stored, never the reference text.
3. **Benchmark.** A summary of what strong profiles for your target roles usually contain, per
   section, with examples clearly labeled as illustrative. It is cached in the database and
   refreshed on demand.

<img src="docs/screenshots/profile-references.png" alt="References panel with people-search links, the reference analysis form and the benchmark" width="860">

## Engineering decisions

- **Structured outputs over free text.** Every agent call is validated against a Pydantic
  schema before it touches the database: `client.beta.messages.parse` on Claude,
  `response_schema` on Gemini. Refusals, safety blocks and truncated responses raise a typed
  `LLMError` that the hub shows to the user.
- **Pluggable LLM providers.** Agents depend on a small `LLM` protocol with three
  implementations: Gemini (free tier, the default for zero-cost runs), Claude, and a
  deterministic fake for tests and offline demos.
- **Resilient on the free tier.** Free Gemini models get overloaded (503) and rate limited
  (429). The client retries with backoff, falls back to other free models, remembers the model
  that answered last so later calls skip an overloaded one, sets a hard per-request timeout and
  a total time budget, and turns every failure into a clear message.
- **Non-blocking agent runs.** LLM calls take from seconds to minutes. Agent routes are plain
  `def` routes (or use `run_in_threadpool`), so they run in FastAPI's threadpool and the rest of
  the hub stays responsive while an agent works. A test asserts the LLM is never called on the
  event loop.
- **Native PDF understanding.** The profile PDF is sent to the model as a document rather than
  run through a text extractor, which keeps the layout that separates headline, experience and
  skills. Uploads are checked for type, signature and size (10 MB) before any call.
- **Official API only.** The hub uses OAuth 2.0 with the `w_member_social` scope for posts and
  turns everything else into a fast manual step.
- **LinkedIn "little text".** The `commentary` field of the Posts API uses a markup with reserved
  characters. `to_little_text` escapes them and converts `#tags` into real hashtags, so posts are
  never silently truncated.
- **Dependency inversion for testability.** Because agents only see the `LLM` protocol, `FakeLLM`
  makes the whole suite deterministic and offline, the Claude request shape is verified against a
  mocked transport, and the LinkedIn client is tested with `httpx.MockTransport`.

## Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.12 |
| Web | FastAPI, Jinja2, vanilla JS (no build step) |
| Persistence | SQLModel on SQLite |
| LLM | Pluggable: Gemini (google-genai, free tier) or Claude Opus 5.5 (Anthropic SDK) |
| Integrations | LinkedIn OAuth 2.0 + Posts API (httpx) |
| Quality | pytest, ruff, GitHub Actions |

## Getting started

### Prerequisites

- Python 3.12+
- An LLM key: a free [Gemini API key](https://aistudio.google.com/apikey) (no credit card), or
  an Anthropic account (`ant auth login` or `ANTHROPIC_API_KEY`)
- Optional: a LinkedIn developer app, for automatic posting

### Install and run

```bash
git clone https://github.com/Vazc0-0/linkedin-agent-hub.git
cd linkedin-agent-hub
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
cp .env.example .env               # Windows: copy .env.example .env
# in .env: GEMINI_API_KEY=<your free key>   (Gemini is the default provider)
python -m uvicorn app.main:app
```

Open <http://localhost:8000>.

> **Windows note.** Run tools as modules (`python -m pip`, `python -m uvicorn`,
> `python -m pytest`) instead of the `.exe` launchers in `.venv\Scripts`. Some Windows
> security policies (App Control, Smart App Control) block those launchers, while `python.exe`
> itself is allowed. Without activating the environment, use `.venv\Scripts\python.exe -m ...`.

**Try it without an API key:** set `LLM_PROVIDER=fake` in `.env` and run
`python -m scripts.seed_demo` to fill the queue, the profile editor and the benchmark with
fictional example data.

### Gemini free tier

The free tier has per-minute and per-day request limits, and Google may use what you send on the
free tier to improve its models. When every model is busy or out of quota, the hub says so and
you can try again a few minutes later.

### Personalize the agents

Copy [`config/persona.md`](config/persona.md) to `config/persona.local.md` and fill it with your
positioning, real experience, stack and voice. The hub reads `persona.local.md` first and falls
back to the public template. The local file is git-ignored, so your personal details stay out of
the repository. Agents only use facts that appear there or in the input you give them.

### Connect LinkedIn (optional)

1. Create an app at <https://www.linkedin.com/developers/apps>.
2. Under **Products**, add **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**.
3. Under **Auth**, add the redirect URL `http://localhost:8000/linkedin/callback`.
4. Put the Client ID and Client Secret in `.env`, restart, and click **Conectar LinkedIn** in the hub.

Access tokens last about 60 days. The hub shows when you need to reconnect.

### Configuration

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini` (free tier), `claude` or `fake` (offline, deterministic) |
| `GEMINI_API_KEY` | | Free key from Google AI Studio |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Main Gemini model |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.6-flash,gemini-3.5-flash-lite,gemini-2.5-flash` | Tried in order when the main model is overloaded, slow or out of quota |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Model used when `LLM_PROVIDER=claude` |
| `ANTHROPIC_API_KEY` | | Optional if you used `ant auth login` |
| `PROFILE_KEYWORDS` | `Software Engineer,Python,Java,...` | Keywords the live hints look for |
| `TARGET_ROLES` | `Software Engineer,Junior Software Engineer,Forward Deployed Engineer` | Roles for search links and the benchmark |
| `TARGET_COMPANIES` | `Google,Microsoft,Amazon,Nubank,Itaú,...` | Companies for search links and the benchmark |
| `TARGET_LOCATION` | `São Paulo` | Added to the role search links |
| `LINKEDIN_CLIENT_ID` / `LINKEDIN_CLIENT_SECRET` | | LinkedIn app credentials |
| `LINKEDIN_REDIRECT_URI` | `http://localhost:8000/linkedin/callback` | Must match the app settings |
| `LINKEDIN_API_VERSION` | `202611` | Monthly API version (`YYYYMM`) |
| `DATABASE_URL` | `sqlite:///./hub.db` | Any SQLAlchemy URL |
| `CONTENT_LANGUAGE` | `pt-BR` | Language of generated content (`pt-BR` or `en`) |

## Usage

1. **Audit your profile.** In *Novo rascunho*, upload the PDF from LinkedIn (*More > Save to PDF*).
   The queue receives the audit and one rewrite per weak section.
2. **Edit section by section.** In *Meu perfil*, import the PDF, follow the live hints, ask the AI
   for suggestions and analyze reference profiles.
3. **Review.** In *Fila de aprovação*, edit any draft inline, then approve or reject it.
4. **Apply.** Approved posts are published automatically. For profile, comment and message drafts,
   click **Copiar texto**, then **Abrir no LinkedIn**, paste, and mark it as applied.

<details>
<summary><b>More screenshots</b></summary>

**Profile audit**

<img src="docs/screenshots/profile-audit.png" alt="Approval hub showing a profile audit with a score of 58/100" width="820">

**Approval queue**

<img src="docs/screenshots/hub.png" alt="Approval queue with drafts from every agent" width="820">

**Creating drafts**

<img src="docs/screenshots/new-draft.png" alt="Forms for each agent, including the PDF upload" width="820">

</details>

## Project structure

```
app/
├── agents/                  # one module per agent, plus the shared persona prompt
│   ├── base.py
│   ├── profile_auditor.py
│   ├── profile_importer.py
│   ├── profile_optimizer.py
│   ├── reference_analyst.py
│   ├── section_reviewer.py
│   ├── post_writer.py
│   └── engagement.py
├── services/
│   ├── approval.py          # state machine: the only path to LinkedIn
│   ├── profile.py           # profile sections spec, validation, imports, search links
│   └── workflows.py         # multi-agent chains (audit -> rewrites)
├── linkedin/client.py       # OAuth 2.0, Posts API, little-text escaping
├── llm.py                   # LLM protocol, Gemini and Claude clients, FakeLLM
├── models.py                # SQLModel tables and enums
├── main.py                  # FastAPI routes (hub, agents, profile and references API)
└── web/
    ├── templates/           # Jinja templates
    └── static/              # CSS and profile.js (the editor)
config/persona.md            # public persona template (persona.local.md is git-ignored)
scripts/seed_demo.py         # fictional demo data for local runs and screenshots
tests/                       # unit and HTTP tests, offline
```

## Testing

```bash
python -m pytest -q       # 91 tests, no network required
python -m ruff check . && python -m ruff format --check .
```

CI runs the same commands on every push and pull request.

## Roadmap

- [ ] Schedule approved posts for the best time of day
- [ ] Image and document posts through the Images API
- [ ] Weekly content plan generated from a backlog of projects and studies
- [ ] Post analytics fed back into the Post Writer
- [ ] Track the audit and editor scores over time

## Responsible use

This project only uses LinkedIn's official, documented APIs and keeps a human in the loop for
every action. It does not scrape LinkedIn, automate the website, read other members' profiles or
send messages on its own. Reference profiles are provided by the owner and only their patterns
are kept.

## License

MIT. See [LICENSE](LICENSE).
