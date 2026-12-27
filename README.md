# ScriptAI: AI scriptwriter for creators

[![CI](https://github.com/Neerajreddy-2005/Script-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/Neerajreddy-2005/Script-AI/actions/workflows/ci.yml)

**Live website: [https://scripai.netlify.app](https://scripai.netlify.app)**
· API health: [script-ai-api.onrender.com/api/ready](https://script-ai-api.onrender.com/api/ready)

ScriptAI turns a one-line idea into a platform-ready script for YouTube, TikTok, Instagram, LinkedIn, X or a podcast. It can ground the script in your own brand documents with **source citations**, check and revise its own draft, **read the script aloud**, email it to you, and remind you when it's time to record.

> The backend runs on Render's free plan. After 15 idle minutes the first request takes about 50 seconds while the server wakes up; requests after that are fast.

---

## Highlights

- **Full-stack AI product, live in production.** React + TypeScript frontend (Netlify), FastAPI backend in Docker (Render), Supabase Postgres + pgvector + Auth, emails and scheduled reminders without a server of my own.
- **Retrieval-augmented generation (RAG).** Hybrid search (pgvector similarity + Postgres full-text, merged with reciprocal rank fusion). On 66 unseen briefs with an answer in the documents, the right document was in the top 5 for **65 of 66** (real Gemini embeddings and pgvector, scored once). When a topic was related but the documents didn't answer it, search alone returned nothing for only **2 of 9**, so a short LLM check now drops passages that don't answer the brief: on a second unseen set that went from **8 of 36** to **33 of 36**, with no right document lost.
- **Self-checking AI workflow.** Assisted mode drafts, validates (length, keywords, CTA, citations, and numbers that aren't in the documents) and revises within a fixed budget. In a live evaluation of 80 runs this raised the validation pass rate from **50% to 98%**.
- **260 automated tests** (unit + integration, including 6 Postgres tests that run in CI), an offline and live evaluation harness, and a 3-job CI pipeline that runs on every pull request.
- **Measured frontend performance work:** main JS bundle **−13%** (gzip), Lighthouse accessibility **94 → 100**, largest paint **−5%**.
- **Security by default.** JWT verification, per-user isolation in every query **and** Postgres row-level security, secrets never in the browser, log redaction.

## Evidence: check these claims yourself

Numbers were last checked on 2026-11-05; the search and test rows on 2026-12-26. Each one links to its report, code or a command you can run.

| Claim | Result | Where to see it | How it was measured |
|---|---|---|---|
| Right document found | **65 of 66** in the top 5, MRR 0.92 | [Results](backend/eval/search_test/results_2026-12-26.json), [method](docs/evaluation.md#search-test-on-unseen-briefs) | Unseen briefs over 38 documents in 3 libraries, scored once with Gemini embeddings and pgvector |
| Nothing returned when there is no answer | **8 of 9** on unrelated topics, **2 of 9** on related ones | Same results | Search only, before the passage check: the relevance cutoff can't tell "same subject" from "has the answer" |
| Passage check, on related topics without an answer | Nothing returned: **8 of 36 → 33 of 36**; right document found: 34 of 36 before and after | [Results](backend/eval/search_test/passage_check_results_2026-12-26.json), [method](docs/evaluation.md#passage-check-on-a-second-unseen-set) | 81 new briefs over 28 new documents, frozen first, then scored once with `gpt-4o-mini`. The author wrote and labeled the briefs |
| Validate-and-revise step | Validation pass rate **50% → 98%** (20/40 → 39/40) | [Live report](backend/eval/results/live_report.md), [`agent_workflow.py`](backend/app/services/agent_workflow.py) | 80 runs with `gpt-4o-mini`. The checks cover length, keywords, CTA and citations, not writing quality |
| Prompt injection and conflicting sources | **0** forbidden phrases in 80 runs | [Live report](backend/eval/results/live_report.md), [`test_knowledge_api.py`](backend/tests/integration/test_knowledge_api.py) | A forbidden-phrase check on a small set, so a useful signal rather than a guarantee |
| Automated tests | **260 passed** in CI | [`backend/tests`](backend/tests) | 6 of them need Postgres and are skipped without it |
| CI | 3 jobs, **11 of 11 runs passed** | [GitHub Actions](https://github.com/Neerajreddy-2005/Script-AI/actions), [`ci.yml`](.github/workflows/ci.yml) | Runs on every PR and on `main`. Merges aren't blocked automatically |
| Smaller JS bundle | **120.6 → 105.2 KB gzip (−13%)** | Commit `c20add3` swaps `supabase-js` for `auth-js` | Rebuilt `67fad49` and `main` with `vite build` |
| Accessibility | **Lighthouse 94 → 100** | Commands below | Lighthouse 12.8.2, mobile, median of 3 runs, local production build |
| Page speed | LCP **2.75 → 2.61 s (−5%)**, mobile performance 88 → 89 | Commands below | Same method. These timings vary by machine |
| Security review | **4 findings fixed** | [PR #3](https://github.com/Neerajreddy-2005/Script-AI/pull/3), [production issues](#production-issues-and-how-i-resolved-them) | Source-level review, not a professional penetration test |
| Running product | Live site and health check | [Website](https://scripai.netlify.app), [`/api/ready`](https://script-ai-api.onrender.com/api/ready) | The first request can take about 50 seconds on Render's free plan |

**Reproduce it**

```bash
cd backend
pytest                                   # tests: no API keys or network needed
python -m eval.run_eval                  # offline evaluation: free and deterministic
python -m eval.run_eval --live           # live evaluation: needs LLM and embedding keys in .env, costs about $0.06
```

```bash
# Frontend: run at commit 67fad49 for "before" and on main for "after"
cd frontend && npm ci && npx vite build && npx vite preview --port 4801
npx lighthouse@12 http://localhost:4801/ --form-factor=mobile --only-categories=performance,accessibility,best-practices,seo
```

**What these numbers don't show:** the search figure moves by one brief between runs (65 or 66 of 66), because tied keyword scores have no fixed order. The author wrote the unseen briefs after reading the documents, so real users' wording may do worse. The search test doesn't write scripts. The 80 script runs use the older set of 20 briefs, which was also used for tuning.

## Features

| Feature | What it does |
|---|---|
| **Script generation** | Topic, platform, tone (6), length (2 to 20+ min), audience, keywords and CTA → a structured script with intro, main content and conclusion |
| **Brand knowledge base** | Upload PDF, Markdown or text. Scripts use your facts and cite them as `[S1]`, `[S2]`; you choose which documents to use |
| **Assisted mode** | Quality checks, automatic revision and a fact check against your documents before you see the draft; insights panel shows checks, sources, steps and timings |
| **Voice generation** | Listen to the full script or one section with your browser's voices; choose the voice, speed and pitch. Free, runs in the browser |
| **Email and background runs** | "Email me" sends any script; "Generate in background" emails the result so you can close the tab |
| **Reminders** | Schedule an email reminder to record or post |
| **Accounts** | Sign up, log in, password reset (Supabase Auth); daily quotas by tier |
| **Modern UI** | Responsive design with clear "liquid glass" surfaces, reduced-motion and reduced-transparency support |

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router, Web Speech API |
| Backend | Python, FastAPI, Pydantic, httpx, Docker |
| AI | Any OpenAI-compatible LLM or Anthropic, chosen in `.env` (production: Gemini `gemini-3.5-flash-lite`); Gemini `gemini-embedding-001` embeddings (768 dims) |
| Data and auth | Supabase Postgres + pgvector, full-text search, row-level security, Supabase Auth (JWT) |
| Automation | Google Apps Script sends the emails; Supabase Cron (`pg_cron`, `pg_net`) triggers due reminders. n8n workflows remain as an alternative |
| Hosting | Netlify (frontend), Render (backend, Blueprint), Supabase (database) |
| Quality | pytest, ruff, ESLint, `tsc`, GitHub Actions, Lighthouse |

## Architecture (production)

```
                         https://scripai.netlify.app
Browser (React) ───────────────────────────────────────────────┐
  │  login / sign-up ──────────▶ Supabase Auth ── JWT ─────────┤
  │                                                            ▼
  │  generate / knowledge / reminders (JWT) ──▶ FastAPI on Render (Docker)
  │                                               ├─ LLM (Gemini, env-configured)
  │◀── script + sources ──────────────────────────├─ RAG: hybrid search on Supabase pgvector
  │                                               ├─ validate → revise workflow, output cleaner
  │  voice: Web Speech API (in the browser)       └─ email (shared secret) ──▶ Google Apps Script
  │                                                    ▲                          │ sends from Gmail
  └──── emails (script, reminders) ◀───────────────────┼──────────────────────────┘
                              Supabase Cron: every minute, calls the API only if a reminder is due
```

FastAPI owns all AI logic and data access; the browser never sees provider keys. Emails need no server of my own ([ADR-013](docs/decisions.md)). Details: [docs/architecture.md](docs/architecture.md) · decisions (ADRs): [docs/decisions.md](docs/decisions.md) · API: [docs/api.md](docs/api.md)

---

## How it was built (development lifecycle)

### 1. Requirements

Gathered and fixed before building 2.0:

- **Functional:** platform-aware script generation; grounding in user documents with citations; quality checks; email delivery, background generation and reminders; real accounts with per-user data; later, voice playback and a 2026 redesign.
- **Constraints:** **zero paid infrastructure** (student project), so free tiers only and free embeddings; the LLM provider and model must be swappable from `.env`; keep n8n for automations; fewer services and environment variables.
- **Non-functional:** per-user isolation, no secrets in the browser, observable failures (request IDs, structured logs), safe production config, accessible UI.

### 2. Design

- Architecture and trade-offs recorded as ADRs ([docs/decisions.md](docs/decisions.md)): e.g. moving output cleaning into FastAPI (one less service), hybrid retrieval over pure vector search, bounded agent loop instead of open-ended tools.
- Database schema with indexes and row-level security ([backend/migrations/001_init.sql](backend/migrations/001_init.sql)).
- UI design system as tokens (colour roles, type, radius, shadows).

### 3. Development

| Phase | Work |
|---|---|
| 1.0 | React frontend, n8n webhook calling a separate cleaning service, mock fallbacks |
| 2.0 backend | FastAPI rewrite: env-configurable LLM layer (retries, timeouts, JSON repair, token tracking), document ingestion and chunking, hybrid RAG, validator and revise loop, Supabase Auth, quotas, n8n events, email and reminders; removed the extra cleaning service and mock fallbacks |
| Deployment | Docker image, Render Blueprint, Netlify config, CI pipeline |
| 2026 redesign | Every page redesigned; clear liquid-glass UI; voice generation; honest feature copy (removed features that didn't exist, such as thumbnails) |
| Performance and cleanup | Lighthouse-driven fixes (below); removed unused components, config and packages |

### 4. Testing

| Type | What | Where |
|---|---|---|
| Unit | JWT auth and tiers, log redaction, LLM client (retries, timeouts, usage, cost), embeddings, production-config safety, agent workflow, validator and prompts, ingestion and chunking, output cleaner | `backend/tests/unit` |
| Integration | Generation, knowledge base (incl. cross-user isolation), email and reminders, mail script client, n8n events, quotas, evaluation regression, all through the real API with fake providers | `backend/tests/integration` |
| Database | Postgres + pgvector repository tests against a real database | CI service container |
| AI evaluation | 20 labeled briefs (supported, conflicting, prompt-injection, no-context): retrieval Hit@5 / MRR, validation pass rate, citation correctness | `backend/eval`: offline in CI, live on demand |
| Search test | 114 briefs over 3 libraries, 84 of them held back, on real pgvector | `backend/eval/run_search.py`: on demand |
| Static checks | ruff, ESLint, TypeScript `--noEmit` | CI |
| Build and container | Frontend production build; Docker image must start and pass `/api/health` and `/api/ready` | CI |
| Performance and accessibility | Lighthouse (3 runs, median) | Manual, before release |
| Production smoke test | `/api/ready` all `ok`; log in, generate, upload a document and generate with sources, email, 2-minute reminder | Live site |

Result: **260 passed** in CI (the Postgres tests skip without a database); CI green on every merged PR.

### 5. Deployment

| Part | Where | How |
|---|---|---|
| Frontend | Netlify | Builds from `main` with `netlify.toml`; every PR gets a deploy preview |
| Backend | Render (free, Docker) | Blueprint in `render.yaml`; secrets entered in the dashboard; health check `/api/health` |
| Database + Auth | Supabase | `001_init.sql`; Site URL and redirect URLs set to the Netlify domain |
| Email and reminders | Google Apps Script + Supabase Cron | Setup in [mail/README.md](mail/README.md); requests authenticated with a shared secret |
| CI | GitHub Actions | Backend, frontend and Docker jobs run on every PR and on `main` |

Release flow: feature branch → PR → CI + Netlify deploy preview → merge → automatic production deploy.

## Production issues and how I resolved them

| Issue | Root cause | Resolution |
|---|---|---|
| **Blank white page** after the first Netlify deploy | Placeholder text (`https://<project-id>.supabase.co`) was entered as the Supabase environment variables; the client threw at startup, so React never rendered | Found it by downloading the live JS bundle and searching it for the baked-in values; set the real values and redeployed with a cleared cache |
| **Embeddings unavailable in the cloud** | Local development used Ollama, which can't run on Render's free plan | Switched to Gemini's free embedding API (768-dim) everywhere and re-embedded documents, since vectors from different models can't be compared |
| **Cloud backend couldn't reach n8n** | n8n runs in Docker on a laptop, with no public address | Exposed it with an ngrok static domain; events carry a shared secret header that n8n checks |
| **ngrok failed: "unknown version '3'"** | The package manager installed an old ngrok (3.3.1) that couldn't read the current config format | Replaced it with the current release (3.39) and fixed a duplicate config entry |
| **ngrok failed: ERR_NGROK_320** | The authtoken belonged to a different ngrok account than the one owning the domain | Switched to the correct account's token |
| **50-second first response** | Render's free plan sleeps after 15 idle minutes | Documented in the UI help center and README; health checks confirm readiness |
| **Database writable through Supabase's REST API** (security review, medium) | Supabase grants `anon`/`authenticated` full table privileges by default, and two RLS policies allowed own-row writes, so any signed-in user could insert unlimited rows directly, bypassing upload limits and filling the shared database | Revoked those privileges (`001_init.sql`); verified 0 remaining grants and that the backend (table owner) is unaffected |
| **n8n editor exposed to the internet** (security review, medium) | The ngrok tunnel forwarded every path, publishing the n8n login page and REST API | ngrok traffic policy ([n8n/ngrok-policy.yml](n8n/ngrok-policy.yml)) allows only `POST /webhook/scriptai-events`; everything else returns 404 |
| **Shared email quota could be exhausted** (security review, medium) | "Email me" had no per-user limit; all mail goes through one Gmail account with a daily cap | Per-user budget of 20 emails/reminders per hour, HTTP 429 beyond it, with regression tests |
| **Emails stopped when my laptop was off** | n8n and its tunnel ran on my machine, and Render's free plan blocks the SMTP ports | Emails now leave over HTTPS through a Google Apps Script web app; Supabase Cron calls the API only when a reminder is due, so the free backend can still sleep |
| **No clickjacking protection** (security review, low) | The site sent no framing or content-security headers | CSP with `frame-ancestors 'none'`, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` in `netlify.toml` |
| **Accessibility and speed findings** | Lighthouse: icon-only buttons without names, a render-blocking font import, the full Supabase SDK in the main bundle | Added accessible names, loaded the font with `preconnect`, used the auth-only Supabase client (see metrics) |

## Metrics

| Metric | Value | How measured |
|---|---|---|
| Right document in the top 5 (live) | **65 of 66**, MRR 0.92 | Unseen briefs, real Gemini embeddings and pgvector, cutoff 0.6 (`python -m eval.run_search --split all --live`) |
| Nothing returned without an answer (live) | **8 of 9** unrelated topics, **2 of 9** related ones | Same run, before the passage check |
| Nothing returned without an answer, with the passage check (live) | **9 of 9** unrelated topics, **33 of 36** related ones | A second unseen set, scored once; without the check 8 of 9 and 8 of 36 |
| Tuning set: Hit@5 / MRR (live) | 100% / 1.00 | 20 briefs; the 0.6 cutoff was chosen on them, so use the unseen figures above |
| Validation pass rate (live) | **50% standard, 98% assisted** (20/40, 39/40) | 80 runs with `gpt-4o-mini` |
| Writing test (live) | Checks passed **70 → 84 of 84** after revising; every fact in the documents for **40 of 63** scripts, not improved by revising | 84 briefs, one run, facts judged by another AI model ([method and limits](docs/evaluation.md#writing-test)) |
| Forbidden phrases (live) | **0** in 80 runs | Includes prompt-injection and conflicting-source briefs |
| Retrieval Hit@5 / MRR (offline) | 94% / 0.94 | Keyword-based test embeddings, runs in CI as a regression check |
| Automated tests | **260 passing** in CI (6 of them need Postgres) | `pytest` |
| Security review | **4 confirmed issues fixed** (3 medium, 1 low), 0 open | Source-first review with Cloudflare's security-audit method (below) |
| Main JS bundle (gzip) | **120.6 KB → 105.2 KB (−13%)** | Vite build output, re-measured 2026-11-05 |
| Largest Contentful Paint (mobile) | **2.75 s → 2.61 s (−5%)** | Lighthouse 12.8.2, mobile preset, median of 3, local production build, re-measured 2026-11-05 |
| Lighthouse (mobile) | Performance **89**, Accessibility **100**, Best Practices **100**, SEO **100** | Same method |
| Cumulative Layout Shift | **0** | Lighthouse |
| Warm API latency | **~300 ms** for `/api/health` (India → Render) | 6 requests from my machine |

The offline evaluation uses a deterministic fake LLM and hashed embeddings, so it measures the pipeline (retrieval, citations, validation), not writing quality. The live script evaluation uses real providers with an in-memory store; the search test covers pgvector. The validation checks cover length, keywords, CTA and citations rather than writing quality. See [docs/evaluation.md](docs/evaluation.md).

---

## Getting started (local)

Prerequisites: Node.js 18+, Python 3.10+, a free [Supabase](https://supabase.com) project, an LLM key (e.g. [OpenRouter](https://openrouter.ai)), and a free [Gemini API key](https://aistudio.google.com/apikey) for embeddings.

1. **Database.** Supabase → SQL Editor → run [`backend/migrations/001_init.sql`](backend/migrations/001_init.sql) (safe to re-run).
2. **Backend.**
   ```bash
   cd backend
   python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
   pip install -r requirements-dev.txt
   cp .env.example .env     # fill every line marked <-- REQUIRED
   uvicorn app.main:app --reload --port 8000
   ```
   `http://localhost:8000/api/ready` must report every check as `ok`.
3. **Email and reminders** (optional). Set up the mail script and the Supabase schedule: [mail/README.md](mail/README.md). For a fully local setup, use n8n instead: [n8n/README.md](n8n/README.md).
4. **Frontend.**
   ```bash
   cd frontend
   cp .env.example .env.local   # VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY, VITE_BACKEND_URL
   npm install
   npm run dev                  # http://localhost:8081
   ```

| Supabase value | Goes in |
|---|---|
| Project URL | `SUPABASE_URL` (backend) and `VITE_SUPABASE_URL` (frontend) |
| Publishable / anon key | `VITE_SUPABASE_ANON_KEY` (frontend only) |
| Session pooler connection string | `DATABASE_URL` (backend only) |
| Legacy JWT secret | `SUPABASE_JWT_SECRET`, only if your project still signs with legacy HS256 |
| Secret / service_role key | nowhere |

**Run with no keys at all:** in `backend/.env` set `LLM_PROVIDER=fake`, `EMBEDDING_PROVIDER=fake`, `DATABASE_URL=` (in-memory store) and `AUTH_DISABLED=true`.

Deployment, troubleshooting and rollback: [docs/operations.md](docs/operations.md) · all variables: [`backend/.env.example`](backend/.env.example)

## Tests and evaluation

```bash
cd backend
pytest                             # unit + integration; no API keys or network needed
ruff check .
python -m eval.run_eval            # offline evaluation → eval/results/report.md
python -m eval.run_eval --live     # same dataset against your real providers
python -m eval.run_search          # search test on pgvector; needs the local container named in the file

cd ../frontend
npm run lint && npx tsc -p tsconfig.app.json --noEmit && npm run build
```

## Project layout

```
.
├── backend/                 FastAPI service (Docker, deployed to Render)
│   ├── app/
│   │   ├── api/             routes: generation (+email, background), knowledge, reminders, health
│   │   ├── core/            config, auth, errors, logging
│   │   ├── services/        llm, embeddings, prompts, agent_workflow, validation, text_cleaner,
│   │   │                    knowledge, document_ingestion, events, reminders
│   │   ├── repositories/    in-memory (dev/tests) and Postgres (pgvector)
│   │   └── schemas/         request/response models
│   ├── migrations/          001_init.sql (tables, indexes, RLS)
│   ├── eval/                corpus, labeled dataset, run_eval.py, results/; run_search.py, search_test/
│   └── tests/               unit/, integration/
├── frontend/                React + Vite + Tailwind (deployed to Netlify)
│   └── src/
│       ├── pages/           home, features, how it works, dashboard, auth, blog, help, legal
│       ├── components/      navbar, footer, marketing blocks, glass pointer, dashboard panels (voice, knowledge, reminders, insights)
│       ├── lib/             typed API client, feature list, utils
│       └── index.css        design tokens and liquid-glass styles
├── mail/                    Google Apps Script that sends the emails + setup guide
├── n8n/                     importable workflows (alternative to mail/) + setup guide
├── docs/                    architecture, decisions (ADRs), API, evaluation, operations
├── .github/workflows/ci.yml backend, frontend and Docker jobs
├── docker-compose.yml       optional local Postgres (pgvector) + API
├── netlify.toml             frontend build + SPA routing
└── render.yaml              backend Blueprint
```

## Security and privacy

- Provider keys live only in the backend environment, never in `VITE_*` variables.
- Each user sees only their own documents, chunks, reminders and quota, enforced in queries and by row-level security; cross-user access is covered by tests.
- Uploaded files are validated by content and processed in memory; deleting a document deletes its chunks.
- Retrieved text goes to the model as delimited data, never as instructions; the prompt-injection case is part of the evaluation set.
- `APP_ENV=production` refuses to start with unsafe settings (auth off, wildcard CORS, fake providers, weak n8n secret).
- Logs redact keys, tokens and database URLs and never contain prompts or document text.
- The browser can't touch database tables directly: Supabase's default table privileges for `anon`/`authenticated` are revoked; all data access goes through FastAPI.
- Per-user email budget (20 per hour) protects the shared Gmail account; the mail script needs a shared secret and can only send, not read, mail.
- Security headers on the website (CSP, `frame-ancestors 'none'`, `nosniff`); API docs are disabled in production.

**Security review (2026-10-19).** A source-first review following [Cloudflare's security-audit method](https://github.com/cloudflare/security-audit-skill) covered authentication, per-user isolation in every query, row-level security and grants, internal n8n endpoints, email recipients, uploads, prompt and output handling, CORS and deployment configuration. Verified as sound: JWT verification (algorithm allow-list, audience, expiry), owner-scoped SQL everywhere, recipients taken only from the verified token, email confirmation required, HTML-escaped emails, no raw-HTML rendering in the UI, CORS limited to the site. Four issues were confirmed and fixed (see [Production issues](#production-issues-and-how-i-resolved-them)).

## Limitations

- When your documents cover the subject but not the question, the passage check can still let them through (3 of 36 unseen cases), so a script can cite a source that doesn't answer the topic.
- The unseen search briefs were written by the author after reading the documents. No person has scored the writing quality.
- About a third of the scripts written from documents added a fact the documents don't state. Most invented numbers are now flagged; other invented facts are not.
- Voice generation uses the browser's built-in voices, so available voices vary by device and audio can't be downloaded.
- All emails share one Gmail account's limit of 100 a day, and a reminder can be about a minute late when the free backend is asleep.
- No server-side script history (by design, for privacy) and no OCR for scanned PDFs.

This is an educational and portfolio project.
