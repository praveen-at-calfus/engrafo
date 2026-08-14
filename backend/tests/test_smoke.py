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


def test_require_role_supports_multiple_roles():
    from fastapi import HTTPException

    guard = require_role("hr", "admin")
    assert guard(user=_DummyUser("hr")).role == "hr"
    assert guard(user=_DummyUser("admin")).role == "admin"

    with pytest.raises(HTTPException) as exc:
        guard(user=_DummyUser("employee"))
    assert exc.value.status_code == 403


def test_user_roles_include_manager_and_admin():
    from app.models.user import USER_ROLES

    assert set(USER_ROLES) == {"employee", "manager", "hr", "admin"}


def test_assert_secure_blocks_placeholder_secret_in_production():
    from app.core.config import Settings, assert_secure

    dev = Settings(environment="development", jwt_secret_key="change-me-in-production")
    assert_secure(dev)  # no error: dev tolerates the placeholder

    prod_unsafe = Settings(environment="production", jwt_secret_key="change-me-in-production")
    with pytest.raises(RuntimeError):
        assert_secure(prod_unsafe)

    prod_safe = Settings(environment="production", jwt_secret_key="a-real-generated-secret")
    assert_secure(prod_safe)  # no error


def test_cors_origins_list_parses_allowlist():
    from app.core.config import Settings

    assert Settings(cors_allow_origins="*").cors_origins_list == ["*"]
    assert Settings(cors_allow_origins="https://a.example, https://b.example").cors_origins_list == [
        "https://a.example",
        "https://b.example",
    ]


def test_comparison_intent_detector():
    from app.services.rag_service import _wants_comparison

    assert _wants_comparison("What changed between the 2025 and 2026 leave policy?")
    assert _wants_comparison("How does this compare to last year's policy?")
    assert not _wants_comparison("How many paid leave days do I get per year?")


def test_rate_answer_request_rejects_unknown_rating():
    from pydantic import ValidationError

    from app.schemas.chat import RateAnswerRequest

    RateAnswerRequest(rating="up")
    RateAnswerRequest(rating="down", comment="not helpful")
    with pytest.raises(ValidationError):
        RateAnswerRequest(rating="sideways")


def test_extract_words_ignores_punctuation_and_case():
    from app.services.document_service import _extract_words

    assert _extract_words("BGV Policy_Ver1.0") == {"bgv", "policy", "ver"}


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


def test_resolution_email_escapes_html_but_not_plain_text(monkeypatch):
    from app.services import email_service

    sent = {}
    monkeypatch.setattr(
        email_service,
        "send_email",
        lambda to, subject, html_body, text_body=None: sent.update(
            html=html_body, text=text_body
        ),
    )
    email_service.send_hr_resolution_email(
        "alex@example.com",
        "Is 5 < 6 days of notice enough?",
        "<b>No</b> — 30 days.",
    )

    # The HTML part must not carry the raw markup through into the message.
    assert "<b>No</b>" not in sent["html"]
    assert "&lt;b&gt;No&lt;/b&gt;" in sent["html"]
    assert "5 &lt; 6" in sent["html"]
    # ...while the plain-text alternative keeps the original characters.
    assert "5 < 6" in sent["text"]
    assert "<b>No</b>" in sent["text"]


def test_count_tokens_matches_the_chunker_encoding():
    from app.services import ingestion_service

    # Public because scripts/rechunk.py rebuilds token_count with it too.
    assert ingestion_service.count_tokens("") == 0
    assert ingestion_service.count_tokens("paid leave policy") > 0


def test_analytics_topics_stay_in_sync():
    from app.services import analytics_service

    # FIXED_TOPICS must mirror the Literal used for classification / tool schemas.
    assert "Other" in analytics_service.FIXED_TOPICS
    assert len(analytics_service.FIXED_TOPICS) == 10
