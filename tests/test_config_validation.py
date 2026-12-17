"""Validation de la configuration CORS : origines explicites uniquement."""
import pytest

from core.config import parse_cors_origins


def test_explicit_origins_are_kept_and_normalised():
    assert parse_cors_origins("https://autodo.example, http://127.0.0.1:8501/ ") == (
        "https://autodo.example", "http://127.0.0.1:8501")


def test_empty_value_means_no_cors():
    assert parse_cors_origins("") == () and parse_cors_origins(" , ") == ()


def test_comment_fragments_from_dotenv_are_ignored():
    assert parse_cors_origins("# vide = même origine uniquement") == ()
    assert parse_cors_origins("https://autodo.example, # note") == ("https://autodo.example",)


@pytest.mark.parametrize("raw", ["*", "autodo.example", "ftp://autodo.example"])
def test_wildcard_or_invalid_origins_are_refused(raw):
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        parse_cors_origins(raw)
