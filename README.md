# HR Vichar

An employee-facing HR knowledge and support system built around **grounded RAG**.

HR Vichar is not just "chat with PDFs" — it closes the loop:

> Employee asks → system retrieves evidence → answers **with citations** → **escalates** when
> the docs can't answer → HR responds once → **every** employee who asked is notified
> (in-app + email) → recurring gaps surface to HR through **analytics**.

Four roles share one backend and one frontend: **employee**, **manager**, **hr**, **admin**.
The frontend renders a different set of pages per role, driven by the JWT's role claim.

---

## Architecture

```
Streamlit frontend  ──HTTP + JWT──▶  FastAPI backend  ──▶  PostgreSQL + pgvector
   (own image)                         (own image)    │
                                                      ├─▶ OpenAI (chat: gpt-4.1-mini,
                                                      │   embeddings: text-embedding-3-small)
                                                      └─▶ SMTP (Mailhog in dev)
```

The two halves are fully independent images with separate dependency sets; the frontend
reaches the backend only over HTTP.

- **Backend** — FastAPI, SQLAlchemy, synchronous. RAG, escalation de-duplication,
  notifications, email fan-out, PDF highlighting, conflict detection, evaluation, and an
  HR analytics agent.
- **Frontend** — a single Streamlit app.
- **DB** — Postgres with `pgvector`; chunk and escalation embeddings are indexed with HNSW
  (cosine). Chunks also carry a generated `tsvector` for lexical search.

### Key design decisions

| Area | Decision |
|---|---|
| Chunking | Structure-based. `pymupdf4llm` renders the PDF to Markdown, sections are split on headings (so a section survives a page break), then capped to `CHUNK_SIZE_TOKENS`. Each chunk is attributed to the page its text begins on. |
| Retrieval | Hybrid. A dense cosine search and a Postgres full-text search each return a candidate pool; the two scores are normalized to [0, 1] and fused by a convex combination (`RETRIEVAL_FUSION_ALPHA` on the dense side). |
| Answer grounding | Three gates in order: (1) the fused top score must clear `RETRIEVAL_SIMILARITY_FLOOR` or nothing is drafted; (2) the model's own structured `insufficient_evidence` flag; (3) an online **ragas faithfulness** score of the draft against the passages it cited. Anything that fails is escalated, never asserted. Gate 3 fails open — if it cannot score, the answer stands. |
| Escalation de-dup | A new unanswerable question links to an existing **open** escalation when its embedding is ≥ `ESCALATION_DEDUP_THRESHOLD` cosine-similar, so HR answers a recurring question once and everyone who asked is notified. |
| Notifications vs email | The in-app `Notification` row is the source of truth (committed synchronously). Email is sent afterwards via `BackgroundTasks` — best-effort, no Celery. |
| PDF highlight | Bounding boxes are captured at ingestion (PyMuPDF). Highlighted page images are rendered on first request and cached under `data/highlighted/`. Served through an auth-gated endpoint, never a shared volume. |
| Conflict detection | After each upload, a background task compares only the new document's chunks against other active documents, keeps the top few pairs above `CONFLICT_SIMILARITY_FLOOR`, and asks the LLM which genuinely contradict. |
| HR analytics | The LLM is given only a fixed set of **bounded aggregation functions** as tools — never raw SQL — so it cannot run an unsafe or unbounded query. |
| Schema management | **Alembic.** `backend/migrations/` is the only thing that creates or changes tables; the backend runs `upgrade head` at startup. The first revision also installs the `vector` extension. |

---

## Project layout

```
docker-compose.yml    db · mailhog · backend · frontend
.env / .env.example   one env file, read by both services
data/                 pdfs/ (uploaded sources) + highlighted/ (rendered cache)

backend/
  Dockerfile
  requirements.txt
  alembic.ini
  app/
    api/        auth, documents, chat, conversations, escalations, notifications,
                pdf, analytics, conflicts, feedback, eval
    core/       config (settings), security (hash/JWT), deps (get_current_user, require_role)
    db/         base (declarative Base), session (engine, get_db)
    models/     user, document, chunk, query, answer, citation, escalation,
                notification, analytics, conversation, document_conflict, eval_run
    schemas/    Pydantic request/response models
    services/   ingestion, rag, escalation, notification, email, pdf, analytics,
                conversation, document, conflict, eval
    main.py     app wiring + startup (alembic upgrade head)
  migrations/   Alembic env + versions/
  scripts/      seed.py, ingest.py, rechunk.py, generate_golden_set.py
  tests/        test_smoke.py

frontend/
  Dockerfile
  requirements.txt
  .streamlit/config.toml
  streamlit_app.py
```

Conventions: PEP8, **no `__init__.py`** (PEP 420 namespace packages), **absolute imports**
rooted at `app`.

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
docker compose exec backend python scripts/seed.py   # create the demo accounts
```

The backend applies migrations on startup, and the frontend waits for the backend's
`/health` check, so the first `up` is ready when the frontend port opens.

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

(Use the `*_PORT` values from your `.env` if you changed them.)

### Seeded accounts

`scripts/seed.py` creates 15 accounts. The ones worth knowing:

| Email | Password | Role |
|---|---|---|
| praveen.patil@calfus.com | hr12345 | hr |
| grace@hr-vichar.com | emp12345 | hr |
| admin@hr-vichar.com | admin12345 | admin |
| alex@hr-vichar.com | emp12345 | employee |
| sam@hr-vichar.com | emp12345 | employee |

The rest are employees across departments (`emp12345`), there to give the analytics
numbers something to describe.

### Other scripts

```bash
# Build the curated golden set for the Evaluation page from the indexed chunks.
# Idempotent: only covers chunks that don't have a golden question yet.
docker compose exec backend python scripts/generate_golden_set.py

# Re-chunk every stored document with the current chunker (rebuilds chunks,
# embeddings, bboxes; drops citations/conflicts and regenerates the golden set).
docker compose exec backend python scripts/rechunk.py
```

---

## Typical flow to try

1. Log in as **HR**, upload an HR-policy PDF on the Documents page.
2. Log in as **Alex** (employee), ask something the PDF answers → you get an answer with a
   **citation** button; click it to see the source page with the line highlighted.
3. Ask something the PDF does **not** cover → it is escalated (no hallucinated answer).
4. Log in as **Sam** and ask the *same* unanswered question → it links to the existing
   escalation (HR sees "2 employees asked this").
5. As HR, resolve that escalation → both Alex and Sam get an in-app notification on refresh
   and an email (visible in Mailhog), and can rate HR's answer.
6. As HR, open **Analytics**, and ask e.g. *"What are employees most concerned about?"*
7. As **Admin**, open **Evaluation** and run a scoring pass.

---

## Tests

```bash
docker compose run --rm backend pytest tests/ -v
```

The smoke suite covers password hashing, JWT claims, the RBAC guard, settings validation,
and PDF bbox extraction + highlight rendering — all without needing Postgres or OpenAI.

---

## Configuration

All settings live in `.env` (see `.env.example`, which documents every knob). The ones
that change behaviour most:

- `RETRIEVAL_SIMILARITY_FLOOR` (default `0.55`) — floor on the **fused** score. Below it no
  answer is drafted; the question is screened for being HR-related and then escalated.
  Real-world off-topic text lands around 0.45–0.48 and on-topic text around 0.55–0.85.
- `RETRIEVAL_FUSION_ALPHA` (default `0.8`) — weight on the dense side of the fused score.
- `FAITHFULNESS_GATE_THRESHOLD` (default `0.7`) — below this ragas faithfulness score, a
  drafted answer is withheld and escalated instead. Set `FAITHFULNESS_GATE_ENABLED=false`
  to trade the accuracy for one less LLM call per answer.
- `ESCALATION_DEDUP_THRESHOLD` (default `0.6`) — query-to-query similarity above which a
  question links to an existing open escalation (paraphrases score ~0.67–0.75, distinct
  questions ~0.27).
- `CONFLICT_SIMILARITY_FLOOR` (default `0.75`) — how alike two passages must be before the
  LLM is asked whether they contradict.
- `CHUNK_SIZE_TOKENS` / `CHUNK_OVERLAP_TOKENS` — ingestion chunking. Changing them only
  affects newly ingested documents until `scripts/rechunk.py` is run.
- `SMTP_*` — dev defaults target the bundled Mailhog; point them at Gmail/SES/SendGrid for
  real delivery.
