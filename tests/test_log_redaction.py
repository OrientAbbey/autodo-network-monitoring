"""Rédaction des secrets dans les journaux : la source n'est jamais modifiée."""
from pathlib import Path

from redact_log_secrets import PLACEHOLDER, redact


def test_redact_removes_client_secret_and_basic_auth():
    text = (
        "2026-01-01 | INFO | orange | Client Secret: ABCDEF123456\n"
        "2026-01-01 | DEBUG | orange | Calculated Basic Auth Header: Basic U0VDUkVUMTIz\n"
        "2026-01-01 | INFO | http | Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload\n"
        "2026-01-01 | INFO | main | tâche terminée\n"
    )
    cleaned, count = redact(text)
    assert count == 3
    assert "ABCDEF123456" not in cleaned and "U0VDUkVUMTIz" not in cleaned and "eyJhbGci" not in cleaned
    assert cleaned.count(PLACEHOLDER) == 3
    assert "tâche terminée" in cleaned


def test_redact_is_non_destructive_on_a_copy(tmp_path: Path):
    source = tmp_path / "app.log"
    source.write_text("Client Secret: SUPERSECRET", encoding="utf-8")
    cleaned, count = redact(source.read_text(encoding="utf-8"))
    (tmp_path / "clean.log").write_text(cleaned, encoding="utf-8")
    assert count == 1
    assert "SUPERSECRET" in source.read_text(encoding="utf-8")
    assert "SUPERSECRET" not in (tmp_path / "clean.log").read_text(encoding="utf-8")
