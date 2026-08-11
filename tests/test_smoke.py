"""Self-contained smoke tests (no Postgres or OpenAI required).

Exercises the auth primitives, the RBAC guard, and the PDF highlight service.
"""

from __future__ import annotations

import pytest

from app.core import security
from app.core.config import settings
from app.core.deps import require_role


class _DummyUser:
    def __init__(self, role: str):
        self.role = role


def test_password_hash_round_trip():
    hashed = security.hash_password("s3cret-pw")
    assert hashed != "s3cret-pw"
    assert security.verify_password("s3cret-pw", hashed)
    assert not security.verify_password("wrong", hashed)


def test_access_token_carries_claims():
    token = security.create_access_token("user-123", "hr")
    payload = security.decode_token(token)
    assert payload["sub"] == "user-123"
    assert payload["role"] == "hr"
    assert payload["type"] == "access"


def test_decode_token_rejects_garbage():
    import jwt

    with pytest.raises(jwt.PyJWTError):
        security.decode_token("not-a-real-token")


def test_require_role_allows_and_blocks():
    from fastapi import HTTPException

    guard = require_role("hr")
    assert guard(user=_DummyUser("hr")).role == "hr"

    with pytest.raises(HTTPException) as exc:
        guard(user=_DummyUser("employee"))
    assert exc.value.status_code == 403


def _make_pdf(path: str, text: str) -> None:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=12)
    doc.save(path)
    doc.close()


def test_pdf_bbox_and_highlight(tmp_path, monkeypatch):
    from app.services import pdf_service

    # Point storage at a temp dir (clear any cached path properties first).
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    settings.__dict__.pop("pdf_dir", None)
    settings.__dict__.pop("highlighted_dir", None)

    pdf_path = str(tmp_path / "policy.pdf")
    _make_pdf(pdf_path, "Employees accrue 20 days of paid leave per year.")

    bbox = pdf_service.extract_chunk_bbox(pdf_path, 1, "20 days of paid leave")
    assert bbox is not None
    assert bbox["x1"] > bbox["x0"] and bbox["y1"] > bbox["y0"]

    png_path = pdf_service.render_highlighted_page("docid", "chunkid", pdf_path, 1, bbox)
    assert png_path.endswith(".png")
    from pathlib import Path

    assert Path(png_path).exists() and Path(png_path).stat().st_size > 0


def test_analytics_topics_stay_in_sync():
    from app.services import analytics_service

    # FIXED_TOPICS must mirror the Literal used for classification / tool schemas.
    assert "Other" in analytics_service.FIXED_TOPICS
    assert len(analytics_service.FIXED_TOPICS) == 10
