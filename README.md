# LinkedIn Agent Hub

A small multi-agent system that manages a LinkedIn presence **with a human in the loop**.
AI agents draft posts, profile improvements, comments and message replies; every draft lands
in an approval hub where the owner edits, approves or rejects it. Nothing reaches LinkedIn
without an explicit approval.

> Built as a portfolio project for Software Engineer / Forward Deployed Engineer roles:
> it shows LLM integration with structured outputs, an OAuth integration with a real
> third-party API, an explicit state machine, and a pragmatic answer to API limits.

![Approval hub](docs/screenshots/hub.png)

## How it works

```
 you (inputs)            agents (Claude)               approval hub                  LinkedIn
 ───────────             ───────────────               ────────────                  ────────
 project / study  ──▶  Post Writer        ─┐
 full profile     ──▶  Profile Auditor ─▶ Optimizer ─┤
 profile section  ──▶  Profile Optimizer  ─┼──▶  PENDING ──edit/approve──▶ APPROVED ──▶ Posts API (auto)
 post / DM text   ──▶  Engagement         ─┘        │                         │
                                                   reject                     └──▶ copy + "open on LinkedIn"
                                                    ▼                              (profile, comments, DMs)
                                                REJECTED                               ▼
                                                                                      DONE
```

| Agent | Produces | How it reaches LinkedIn |
|---|---|---|
| **Post Writer** | Posts about projects, achievements and studies, with hook, story, CTA and hashtags | Published through the official Posts API after approval |
| **Profile Auditor** | Scores the whole profile 0-100 against 7 recruiter criteria, lists prioritized changes, then hands weak sections to the Profile Optimizer | Report in the hub; rewrites follow as separate drafts |
| **Profile Optimizer** | Headline, About, Experience and Skills rewrites tuned for recruiter search | Copy-ready text + link (no public API for profile edits) |
| **Engagement** | Comments on posts and replies to direct messages | Copy-ready text + link (comment and messaging APIs are partner-only) |

Every agent reads [`config/persona.md`](config/persona.md), the single source of truth for
positioning, real facts and voice, and is instructed never to invent experience.

## Design decisions

- **Approval is the only path out.** `app/services/approval.py` is a small state machine
  (`PENDING → APPROVED → DONE`, plus `REJECTED` and a retryable `FAILED`). The web layer can
  only call these transitions; invalid ones return `409`.
- **Official API only.** Browser automation of LinkedIn violates its terms and risks an
  account ban, so actions the API does not allow become one-click manual steps instead.
- **Structured outputs.** Agents ask Claude for Pydantic-validated JSON
  (`client.beta.messages.parse`), so the hub never parses free text. Server-side fallbacks
  are enabled in case a request is declined.
- **Testable by design.** Agents depend on a tiny `LLM` protocol; `FakeLLM` makes the suite
  run offline and deterministic. The LinkedIn client is tested with `httpx.MockTransport`.
- **Little Text.** LinkedIn's `commentary` field uses a markup with reserved characters;
  `to_little_text` escapes them and converts `#tags` into real hashtags.

## Stack

Python 3.12 · FastAPI · SQLModel (SQLite) · Jinja2 · Anthropic SDK (Claude Opus 5.5) · httpx · pytest · ruff · GitHub Actions

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e '.[dev]'
cp .env.example .env            # Windows: copy .env.example .env
ant auth login                  # or set ANTHROPIC_API_KEY in .env
uvicorn app.main:app --reload
```

Open http://localhost:8000. To try it without an API key, set `LLM_PROVIDER=fake`;
`python -m scripts.seed_demo` fills the queue with example drafts.

### Connect LinkedIn (optional, for auto-publishing posts)

1. Create an app at https://www.linkedin.com/developers/apps.
2. Under **Products**, add *Share on LinkedIn* and *Sign In with LinkedIn using OpenID Connect*.
3. Under **Auth**, add the redirect URL `http://localhost:8000/linkedin/callback`.
4. Put the Client ID and Client Secret in `.env`, restart, and click **Conectar LinkedIn** in the hub.

Tokens last about 60 days; reconnect when the hub says so.

## Tests

```bash
pytest -q && ruff check . && ruff format --check .
```

## Roadmap

- Scheduling approved posts for the best time of day
- Image and document posts (Images API)
- Weekly content plan generated from a backlog of projects and studies
- Analytics on published posts to feed back into the Post Writer
