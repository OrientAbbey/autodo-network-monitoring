"""Chien de garde : une alerte non délivrée doit être retentée au passage suivant."""
import time

from core import monitoring


class FakeFuture:
    def __init__(self, delivered: bool):
        self.delivered = delivered
        self.callback = None

    def add_done_callback(self, callback):
        self.callback = callback
        return self

    def result(self):
        return self.delivered


def _expired(monkeypatch):
    monkeypatch.setattr(monitoring.state, "last_ok_at", None)
    monkeypatch.setattr(monitoring.state, "started", time.monotonic() - 10**6)      # très ancien
    monkeypatch.setattr(monitoring.state, "watchdog_notified", False)


def test_watchdog_marks_notified_when_delivered(monkeypatch):
    _expired(monkeypatch)
    sent = []
    monkeypatch.setattr(monitoring.notify, "notify_internal", lambda s, m: sent.append(s) or FakeFuture(True))
    monitoring.job_watchdog()
    assert sent and monitoring.state.watchdog_notified is True
    monitoring.job_watchdog()                                       # déjà notifié : pas de doublon
    assert len(sent) == 1


def test_watchdog_retries_when_delivery_fails(monkeypatch):
    _expired(monkeypatch)
    future = FakeFuture(False)
    monkeypatch.setattr(monitoring.notify, "notify_internal", lambda s, m: future)
    monitoring.job_watchdog()
    assert monitoring.state.watchdog_notified is True
    future.callback(future)                                        # l'envoi vient d'échouer
    assert monitoring.state.watchdog_notified is False              # le prochain passage retentera
