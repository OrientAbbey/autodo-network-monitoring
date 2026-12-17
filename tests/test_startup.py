"""Préconditions de démarrage : configuration DIAGNET et compte initial ; arrêt borné de l'ordonnanceur."""
import threading
import time

import pytest

from core import accounts, constants
from main import shutdown_scheduler, validate_startup_state


@pytest.fixture
def startup_ok(monkeypatch):
    """État nominal simulé, sans base ni fichier de configuration."""
    monkeypatch.setattr(constants, "reload_database_configurations", lambda force=False: True)
    monkeypatch.setattr(constants, "DB_CONFIGS", {"kribi": {"host": "db.example", "db_name": "diag"}})
    monkeypatch.setattr(accounts, "ensure_initial_admin", lambda: False)   # compte déjà présent
    monkeypatch.setattr(accounts, "list_users", lambda: [{"username": "admin"}])


def test_startup_accepts_a_valid_state(startup_ok):
    validate_startup_state()


def test_startup_refuses_an_unreadable_database_config(monkeypatch, startup_ok):
    monkeypatch.setattr(constants, "reload_database_configurations", lambda force=False: False)
    with pytest.raises(RuntimeError, match="Configuration DIAGNET"):
        validate_startup_state()


def test_startup_refuses_an_empty_database_config(monkeypatch, startup_ok):
    monkeypatch.setattr(constants, "DB_CONFIGS", {})
    with pytest.raises(RuntimeError, match="aucune base ne serait supervisée"):
        validate_startup_state()


def test_startup_refuses_when_no_admin_can_connect(monkeypatch, startup_ok):
    monkeypatch.setattr(accounts, "list_users", lambda: [])
    with pytest.raises(RuntimeError, match="Aucun compte administrateur"):
        validate_startup_state()


def test_startup_warns_when_the_cookie_is_not_secure_on_a_public_listener(startup_ok, monkeypatch, caplog):
    monkeypatch.setenv("APP_HOST", "0.0.0.0")
    monkeypatch.setattr(type(accounts.settings), "cookie_secure", property(lambda self: False), raising=False)
    validate_startup_state()
    assert "COOKIE_SECURE=false" in caplog.text


def test_startup_is_quiet_on_loopback(startup_ok, monkeypatch, caplog):
    monkeypatch.setenv("APP_HOST", "127.0.0.1")
    validate_startup_state()
    assert "COOKIE_SECURE=false" not in caplog.text


def test_startup_creates_the_initial_admin_when_missing(monkeypatch, startup_ok):
    created = []
    monkeypatch.setattr(accounts, "ensure_initial_admin", lambda: created.append(True) or True)
    monkeypatch.setattr(accounts, "list_users", lambda: [{"username": "admin"}])
    validate_startup_state()
    assert created == [True]


class _Scheduler:
    def __init__(self, delay: float):
        self.delay, self.stopped = delay, False

    def shutdown(self, wait=True):
        time.sleep(self.delay)
        self.stopped = True


def test_shutdown_scheduler_waits_for_a_quick_stop():
    scheduler = _Scheduler(0)
    shutdown_scheduler(scheduler, timeout=5)
    assert scheduler.stopped is True


def test_shutdown_scheduler_is_bounded():
    scheduler = _Scheduler(30)
    started = time.monotonic()
    shutdown_scheduler(scheduler, timeout=0.2)
    assert time.monotonic() - started < 5                          # rend la main sans attendre les 30 s
    assert scheduler.stopped is False
    for thread in threading.enumerate():                           # le thread jetable est un daemon
        if thread.name == "scheduler-stop":
            assert thread.daemon
