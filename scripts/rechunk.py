"""Re-chunk every stored document in place with the current (structure-based)
chunker, refreshing chunks + embeddings + bboxes.

Preserves the document catalog, version/supersede chains, users, escalations,
conversations, feedback, and eval history. Chunk-dependent derived data is
rebuilt, since it points at chunk ids that are being replaced:
  - citations (from past answers) and detected document conflicts are deleted;
  - the golden set is cleared and the curated set regenerated (its
    ``expected_chunk_ids`` would otherwise be stale).

Run inside the backend container (needs the DB and OpenAI for embeddings):
    docker compose exec backend python scripts/rechunk.py
"""

from __future__ import annotations

from pathlib import Path

import app.main  # noqa: F401  -- imports every model, populating the mapper registry
from app.db.session import SessionLocal
from app.models.chunk import Chunk
from app.models.citation import Citation
from app.models.document import Document
from app.models.document_conflict import DocumentConflict
from app.models.eval_run import EvalGoldenQuestion
from app.services import eval_service, ingestion_service, pdf_service
from app.services.rag_service import embed_texts


def _rechunk_document(db, document: Document) -> int:
    """Replace one document's chunks (and drop derived refs). Returns new count."""
    path = document.storage_path
    if not path or not Path(path).exists():
        print(f"  skip (missing file): {document.title}")
        return 0

    records = ingestion_service.chunk_document(
        ingestion_service.extract_markdown_pages(path)
    )

    old_ids = [c_id for (c_id,) in db.query(Chunk.id).filter(Chunk.document_id == document.id)]
    if old_ids:
        db.query(Citation).filter(Citation.chunk_id.in_(old_ids)).delete(
            synchronize_session=False
        )
        db.query(DocumentConflict).filter(
            (DocumentConflict.chunk_a_id.in_(old_ids))
            | (DocumentConflict.chunk_b_id.in_(old_ids))
        ).delete(synchronize_session=False)
        db.query(Chunk).filter(Chunk.document_id == document.id).delete(
            synchronize_session=False
        )
        db.flush()

    embeddings = embed_texts([text for _, text in records]) if records else []
    for index, ((page_number, text), embedding) in enumerate(zip(records, embeddings)):
        bbox = pdf_service.extract_chunk_bbox(path, page_number, text)
        db.add(
            Chunk(
                document_id=document.id,
                chunk_index=index,
                page_number=page_number,
                bbox=bbox,
                text=text,
                token_count=ingestion_service._count_tokens(text),
                embedding=embedding,
            )
        )
    db.commit()
    return len(records)


def main() -> None:
    db = SessionLocal()
    try:
        documents = db.query(Document).order_by(Document.uploaded_at).all()
        total_docs = total_chunks = 0
        for document in documents:
            print(f"rechunking: {document.title} (v{document.version}) ...", flush=True)
            count = _rechunk_document(db, document)
            print(f"  -> {count} chunks")
            total_docs += 1
            total_chunks += count

        # Golden set expected_chunk_ids now reference deleted chunks; rebuild.
        removed = db.query(EvalGoldenQuestion).delete(synchronize_session=False)
        db.commit()
        print(f"cleared {removed} golden question(s); regenerating curated set ...", flush=True)
        created = eval_service.generate_curated_golden_set(db)
        print(f"  -> {len(created)} curated golden question(s)")

        print(f"Done. Re-chunked {total_docs} document(s), {total_chunks} chunk(s).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
