# HR Vichar

An employee-facing HR knowledge and support system built around **grounded RAG**.

HR Vichar is not just "chat with PDFs" — it closes the loop:

> Employee asks → system retrieves evidence → answers **with citations** → **escalates** when
> the docs can't answer → HR responds once → **every** employee who asked is notified
> (in-app + email) → recurring gaps surface to HR through **analytics**.

Two roles share one backend and one frontend: **Employee** and **HR**.

---

## Architecture

```
Streamlit frontend  ──HTTP + JWT──▶  FastAPI backend  ──▶  PostgreSQL + pgvector
                                          │
                                          ├─▶ OpenAI (chat: gpt-4.1-mini, embeddings: text-embedding-3-small)
                                          └─▶ SMTP (Mailhog in dev)
```

- **Backend** — FastAPI, SQLAlchemy, synchronous. RAG, escalation de-duplication,
  notifications, email fan-out, PDF highlighting, and an HR analytics agent.
- **Frontend** — a single Streamlit app that renders the Employee or HR views based on the
  JWT's role claim.
- **DB** — Postgres with the `pgvector` extension; chunk and escalation embeddings are indexed
  with HNSW (cosine).

### Key design decisions

| Area | Decision |
|---|---|
| Answer grounding | Structured LLM output with an `insufficient_evidence` flag, plus a cheap cosine-similarity floor that skips the LLM entirely on off-topic questions. |
| Escalation de-dup | A new unanswerable question is linked to an existing **open** escalation if its embedding is ≥ 0.6 cosine-similar, so HR answers a recurring question once and everyone who asked is notified. |
| Notifications vs email | The in-app `Notification` row is the source of truth (committed synchronously). Email is sent afterwards via `BackgroundTasks` — best-effort, no Celery. |
| PDF highlight | Bounding boxes are captured at ingestion (PyMuPDF). Highlighted page images are rendered on first request and cached under `data/highlighted/`. Served through an auth-gated endpoint, never a shared volume. |
| HR analytics | The LLM is given only a fixed set of **bounded aggregation functions** as tools — never raw SQL — so it cannot run an unsafe or unbounded query. |
| Schema management | `Base.metadata.create_all` at startup (MVP). Alembic is a deliberate "later". |

---

## Project layout

```
backend/app/
  api/        auth, documents, chat, escalations, notifications, pdf, analytics
  core/       config (settings), security (hash/JWT), deps (get_current_user, require_role)
  db/         base (declarative Base), session (engine, get_db)
  models/     user, document, chunk, query, answer, citation, escalation, notification, analytics
  schemas/    Pydantic request/response models
  services/   ingestion, rag, escalation, notification, email, pdf, analytics
  main.py     app wiring + startup (pgvector + create_all)
frontend/     streamlit_app.py
data/         pdfs/ (uploaded sources) + highlighted/ (rendered cache)
scripts/      seed.py, ingest.py (batch PDF ingest)
tests/        test_smoke.py
```

Conventions: PEP8, **no `__init__.py`** (PEP 420 namespace packages), **absolute imports** rooted at `app`.

---

## Quick start (Docker)

Requires Docker + an OpenAI API key.

```bash
cp .env.example .env
# then edit .env:
#   - set OPENAI_API_KEY
#   - set JWT_SECRET_KEY   (python -c "import secrets; print(secrets.token_urlsafe(48))")
#   - if any host port is already in use, change DB_PORT / BACKEND_PORT / FRONTEND_PORT / MAILHOG_* 

docker compose up --build            # starts db, backend, frontend, mailhog
docker compose exec backend python scripts/seed.py   # create HR + employee accounts
```

To bulk-index PDFs, drop them in `data/pdfs/<subfolder>/` and run the batch ingester
(idempotent — skips anything already indexed by checksum):

```bash
docker compose exec backend python scripts/ingest.py                     # default: data/pdfs/policies
docker compose exec backend python scripts/ingest.py /app/data/pdfs/policies
```

Then open:

| URL | What |
|---|---|
| http://localhost:8501 | Streamlit app |
| http://localhost:8000/docs | FastAPI Swagger |
| http://localhost:8025 | Mailhog — see the HR-reply emails |

### Seeded accounts

| Email | Password | Role |
|---|---|---|
| hr@hr-vichar.com | hr12345 | hr |
| alex@hr-vichar.com | emp12345 | employee |
| sam@hr-vichar.com | emp12345 | employee |

---

## Typical flow to try

1. Log in as **HR**, upload an HR-policy PDF on the Documents page.
2. Log in as **Alex** (employee), ask something the PDF answers → you get an answer with a
   **citation** button; click it to see the source page with the line highlighted.
3. Ask something the PDF does **not** cover → it is escalated (no hallucinated answer).
4. Log in as **Sam** and ask the *same* unanswered question → it links to the existing
   escalation (HR sees "2 employees asked this").
5. As HR, resolve that escalation → both Alex and Sam get an in-app notification on refresh and
   an email (visible in Mailhog).
6. As HR, open **Analytics**, and ask e.g. *"What are employees most concerned about?"*

---

## Tests

```bash
docker compose run --rm -v "$(pwd)/tests:/app/tests" backend pytest tests/ -v
```

The smoke suite covers password hashing, JWT claims, the RBAC guard, and PDF bbox
extraction + highlight rendering — all without needing Postgres or OpenAI.

---

## Configuration

All settings live in `.env` (see `.env.example`). Notable knobs:

- `RETRIEVAL_SIMILARITY_FLOOR` (default 0.30) — below this top-match similarity, skip the LLM and escalate. Calibrated for `text-embedding-3-small` (relevant matches score ~0.55–0.71, off-topic ~0.15–0.37).
- `ESCALATION_DEDUP_THRESHOLD` (default 0.6) — query-to-query similarity above which a question links to an existing open escalation (paraphrases score ~0.67–0.75, distinct questions ~0.27).
- `CHUNK_SIZE_TOKENS` / `CHUNK_OVERLAP_TOKENS` — ingestion chunking.
- `SMTP_*` — dev defaults target the bundled Mailhog; point them at Gmail/SES/SendGrid for real delivery.
