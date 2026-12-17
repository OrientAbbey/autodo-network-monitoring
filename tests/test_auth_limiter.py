"""Limiteur par IP : borné en mémoire et sans création d'entrée pour une IP jamais vue."""
from core.auth import RateLimiter


def test_checking_an_unknown_ip_does_not_store_it():
    limiter = RateLimiter(limit=2, window=900)
    assert limiter.blocked("203.0.113.9") is False
    assert limiter._fails == {}


def test_it_blocks_after_the_limit_and_forgets_once_the_window_expired(monkeypatch):
    limiter = RateLimiter(limit=2, window=10)
    now = [1000.0]
    monkeypatch.setattr("core.auth.time.time", lambda: now[0])
    limiter.fail("203.0.113.9")
    limiter.fail("203.0.113.9")
    assert limiter.blocked("203.0.113.9") is True
    now[0] += 11
    assert limiter.blocked("203.0.113.9") is False and limiter._fails == {}


def test_the_number_of_tracked_ips_is_bounded():
    limiter = RateLimiter(limit=5, window=900, max_ips=20)
    for i in range(200):                                # un attaquant peut varier X-Forwarded-For à l'infini
        limiter.fail(f"198.51.100.{i % 250}.{i}")
    assert len(limiter._fails) <= 20
