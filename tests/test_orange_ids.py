"""Identifiants de tickets Orange : validation à la réception et encodage dans l'URL."""
import pytest

from core.orange import ticket_url, valid_orange_id


@pytest.mark.parametrize("value", ["PRD124245259", "TT_2026-01", "abc123"])
def test_realistic_ids_are_valid(value):
    assert valid_orange_id(value) is True


@pytest.mark.parametrize("value", ["", None, "../admin", "id?x=1", "id#frag", "a b", "x" * 129])
def test_ids_that_could_escape_the_api_path_are_refused(value):
    assert valid_orange_id(value) is False


def test_ticket_url_encodes_the_identifier():
    assert ticket_url("https://api.test/tt", "TT-1") == "https://api.test/tt/TT-1"
    assert ticket_url("https://api.test/tt", "../admin?x") == "https://api.test/tt/..%2Fadmin%3Fx"
