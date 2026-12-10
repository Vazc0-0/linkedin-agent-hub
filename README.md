<div align="center">

# LinkedIn Agent Hub

**A multi-agent assistant that runs a LinkedIn presence, with a human approving every action.**

[![CI](https://github.com/Vazc0-0/linkedin-agent-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/Vazc0-0/linkedin-agent-hub/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-Claude%20%7C%20Gemini-D97757)
![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230)

<img src="docs/screenshots/profile-audit.png" alt="Approval hub showing a profile audit with a score of 58/100" width="820">

</div>

---

## Overview

Keeping a LinkedIn profile sharp and posting consistently takes time that engineers would rather
spend building. **LinkedIn Agent Hub** delegates that work to a team of AI agents while keeping
the owner fully in control:

- **Agents draft.** Posts about projects and studies, a scored audit of the profile, rewrites of
  weak sections, thoughtful comments and replies to messages.
- **A human decides.** Every draft lands in an approval queue where it can be edited, approved or
  rejected. Nothing is published, sent or applied without an explicit approval.
- **The official API executes.** Approved posts go out through LinkedIn's Posts API. Actions the
  API does not allow become one-click manual steps instead of risky browser automation.

## Features

| | |
|---|---|
| **Profile audit from PDF** | Upload LinkedIn's *Save to PDF* export. The auditor scores the profile 0-100 against seven recruiter criteria and lists prioritized changes. |
| **Agent chaining** | The audit automatically triggers the Profile Optimizer for every weak section, so a diagnosis arrives with ready-to-paste rewrites. |
| **Post drafting** | Turns a project, achievement or study into a structured post: hook, problem, decisions, result and a question that invites comments. |
| **Engagement** | Drafts comments that add an insight instead of "Great post!", and replies to recruiter messages. |
| **Approval hub** | One queue for everything, with status tabs, inline editing, the agent's rationale and the input it worked from. |
| **Grounded in real facts** | Every agent reads a single persona file and is instructed never to invent experience, numbers or employers. |

## Architecture

```mermaid
flowchart LR
    subgraph Inputs
        PDF[Profile PDF]
        SRC[Project / study]
        TXT[Post or DM text]
    end

    subgraph Agents["Agents (Claude, structured output)"]
        AUD[Profile Auditor]
        OPT[Profile Optimizer]
        PW[Post Writer]
        ENG[Engagement]
    end

    PDF --> AUD -- weak sections --> OPT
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
| **Profile Optimizer** | One profile section | Rewrite tuned for recruiter search, list of changes, keywords | Copy + deep link (no public profile API) |
| **Post Writer** | Project, achievement or study | Post with hashtags and the reasoning behind its angle | **Posts API, automatically after approval** |
| **Engagement** | A post, or a message thread | Comment or reply with rationale | Copy + deep link (partner-only APIs) |

## Engineering decisions

- **Structured outputs over free text.** Agents call Claude through
  `client.beta.messages.parse` with Pydantic schemas, so every response is validated before it
  touches the database. Refusals and truncated responses raise a typed `LLMError` that the hub
  shows to the user.
- **Native PDF understanding.** The profile PDF is sent to Claude as a `document` block rather
  than run through a text extractor, which keeps the layout that separates headline, experience
  and skills. Uploads are checked for type, signature and size (10 MB) before any call.
- **Official API only.** Automating the LinkedIn website breaks its User Agreement and can get the
  account restricted. The hub uses OAuth 2.0 with the `w_member_social` scope for posts and turns
  everything else into a fast manual step.
- **LinkedIn "little text".** The `commentary` field of the Posts API uses a markup with reserved
  characters. `to_little_text` escapes them and converts `#tags` into real hashtags, so posts are
  never silently truncated.
- **Pluggable LLM providers.** Agents depend on a small `LLM` protocol with three
  implementations: Claude, Gemini (free tier, for zero-cost runs) and a deterministic fake.
  Both real providers receive the PDF natively and return schema-validated JSON. The Gemini
  client retries overloaded models with backoff and falls back to other free-tier models.
- **Dependency inversion for testability.** Because agents only see the `LLM` protocol, `FakeLLM`
  makes the whole suite deterministic and offline, the Claude request shape is verified against a
  mocked transport, and the LinkedIn client is tested with `httpx.MockTransport`.
- **Server-side fallbacks.** Claude requests opt into server-side refusal fallbacks, so a
  declined request is retried on a fallback model inside the same call.

## Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.12 |
| Web | FastAPI, Jinja2, vanilla JS |
| Persistence | SQLModel on SQLite |
| LLM | Pluggable: Claude Opus 5.5 (Anthropic SDK) or Gemini (google-genai, free tier) |
| Integrations | LinkedIn OAuth 2.0 + Posts API (httpx) |
| Quality | pytest, ruff, GitHub Actions |

## Getting started

### Prerequisites

- Python 3.12+
- An LLM key: a free [Gemini API key](https://aistudio.google.com/apikey), or an Anthropic
  account (`ant auth login` or `ANTHROPIC_API_KEY`)
- Optional: a LinkedIn developer app, for automatic posting

### Install and run

```bash
git clone https://github.com/Vazc0-0/linkedin-agent-hub.git
cd linkedin-agent-hub
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env               # Windows: copy .env.example .env
# in .env: LLM_PROVIDER=gemini + GEMINI_API_KEY (free), or LLM_PROVIDER=claude + ANTHROPIC_API_KEY
uvicorn app.main:app --reload
```

Open <http://localhost:8000>.

**Try it without an API key:** set `LLM_PROVIDER=fake` in `.env` and run
`python -m scripts.seed_demo` to fill the queue with example drafts.

### Personalize the agents

Copy [`config/persona.md`](config/persona.md) to `config/persona.local.md` and fill it with your
positioning, real experience, stack and voice. The local file is git-ignored, so your personal
details stay out of the repository. Agents only use facts that appear there or in the input you
give them.

### Connect LinkedIn (optional)

1. Create an app at <https://www.linkedin.com/developers/apps>.
2. Under **Products**, add **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**.
3. Under **Auth**, add the redirect URL `http://localhost:8000/linkedin/callback`.
4. Put the Client ID and Client Secret in `.env`, restart, and click **Conectar LinkedIn** in the hub.

Access tokens last about 60 days. The hub shows when you need to reconnect.

### Configuration

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | `claude` | `claude`, `gemini` (free tier) or `fake` (offline, deterministic) |
| `GEMINI_API_KEY` | | Free key from Google AI Studio |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Gemini model used by every agent |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.6-flash,gemini-3.5-flash-lite` | Tried in order when the main model is overloaded or out of quota |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Model used by every agent |
| `ANTHROPIC_API_KEY` | | Optional if you used `ant auth login` |
| `LINKEDIN_CLIENT_ID` / `LINKEDIN_CLIENT_SECRET` | | LinkedIn app credentials |
| `LINKEDIN_REDIRECT_URI` | `http://localhost:8000/linkedin/callback` | Must match the app settings |
| `LINKEDIN_API_VERSION` | `202611` | Monthly API version (`YYYYMM`) |
| `DATABASE_URL` | `sqlite:///./hub.db` | Any SQLAlchemy URL |
| `CONTENT_LANGUAGE` | `pt-BR` | Language of generated content (`pt-BR` or `en`) |

## Usage

1. **Audit your profile.** In *Novo rascunho*, upload the PDF from LinkedIn (*More > Save to PDF*).
   The queue receives the audit and one rewrite per weak section.
2. **Review.** Edit any draft inline, then approve or reject it.
3. **Apply.** Approved posts are published automatically. For profile, comment and message drafts,
   click **Copiar texto**, then **Abrir no LinkedIn**, paste, and mark it as applied.

<details>
<summary><b>More screenshots</b></summary>

**Approval queue**

<img src="docs/screenshots/hub.png" alt="Approval queue with drafts from every agent" width="820">

**Creating drafts**

<img src="docs/screenshots/new-draft.png" alt="Forms for each agent, including the PDF upload" width="820">

</details>

## Project structure

```
app/
├── agents/              # one module per agent, plus the shared persona prompt
│   ├── base.py
│   ├── profile_auditor.py
│   ├── profile_optimizer.py
│   ├── post_writer.py
│   └── engagement.py
├── services/
│   ├── approval.py      # state machine: the only path to LinkedIn
│   └── workflows.py     # multi-agent chains (audit -> rewrites)
├── linkedin/client.py   # OAuth 2.0, Posts API, little-text escaping
├── llm.py               # LLM protocol, Claude client, FakeLLM
├── models.py            # SQLModel tables and enums
├── main.py              # FastAPI routes
└── web/                 # Jinja templates and CSS
config/persona.md        # facts and voice every agent reads
scripts/seed_demo.py     # demo data for local runs
tests/                   # unit and HTTP tests, offline
```

## Testing

```bash
pytest -q                 # 26 tests, no network required
ruff check . && ruff format --check .
```

CI runs the same commands on every push and pull request.

## Roadmap

- [ ] Schedule approved posts for the best time of day
- [ ] Image and document posts through the Images API
- [ ] Weekly content plan generated from a backlog of projects and studies
- [ ] Post analytics fed back into the Post Writer
- [ ] Track the audit score over time

## Responsible use

This project only uses LinkedIn's official, documented APIs and keeps a human in the loop for
every action. It does not scrape LinkedIn, automate the website or send messages on its own.
