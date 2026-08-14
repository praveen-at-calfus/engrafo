"""Batch-ingest every PDF in a folder (default: <DATA_DIR>/pdfs/policies).

Idempotent: a PDF whose sha256 already matches an active document is skipped, so
re-running only picks up new or changed files.

Run inside the backend container:
    docker compose exec backend python scripts/ingest.py
    docker compose exec backend python scripts/ingest.py /app/data/pdfs/policies
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import app.main  # noqa: F401  -- imports every model, populating the mapper registry
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.document import Document
from app.models.user import User
from app.services import ingestion_service


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else settings.pdf_dir / "policies"
    pdfs = sorted(folder.glob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found in {folder}")
        return

    db = SessionLocal()
    try:
        hr = db.query(User).filter(User.role == "hr").first()
        if hr is None:
            print("No HR user found. Run scripts/seed.py first.")
            return

        ingested = skipped = 0
        for path in pdfs:
            file_bytes = path.read_bytes()
            checksum = hashlib.sha256(file_bytes).hexdigest()
            already = (
                db.query(Document)
                .filter(Document.checksum == checksum, Document.is_active.is_(True))
                .first()
            )
            if already is not None:
                print(f"skip (already ingested): {path.name}")
                skipped += 1
                continue

            print(f"ingesting: {path.name} ...", flush=True)
            document = ingestion_service.ingest_document(
                db=db,
                file_bytes=file_bytes,
                filename=path.name,
                title=path.stem,
                uploaded_by=hr.id,
            )
            print(f"  -> {document.title}: {len(document.chunks)} chunks")
            ingested += 1
    finally:
        db.close()

    print(f"Done. Ingested {ingested}, skipped {skipped}.")


if __name__ == "__main__":
    main()
