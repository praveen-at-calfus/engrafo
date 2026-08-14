"""Auto-generate curated golden Q&A pairs from active document chunks.

Idempotent: chunks already covered by an existing curated golden question are
skipped, so re-running after new documents are ingested only adds rows for the
new chunks.

Run inside the backend container:
    docker compose exec backend python scripts/generate_golden_set.py
"""

from __future__ import annotations

from app.db.session import SessionLocal
from app.main import init_database
from app.services import eval_service


def main() -> None:
    init_database()
    db = SessionLocal()
    try:
        created = eval_service.generate_curated_golden_set(db)
        for golden in created:
            print(f"created: {golden.question_text!r}")
    finally:
        db.close()
    print(f"Done. Created {len(created)} curated golden question(s).")


if __name__ == "__main__":
    main()
