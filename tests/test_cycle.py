"""Orchestration du cycle : concurrence ignorée, échec compté, verrou toujours libéré."""
from core import monitoring


def _isolate(monkeypatch):
    """Aucune base, aucun calcul de tableau de bord, aucune publication : on ne teste que l'orchestration."""
    monkeypatch.setattr(monitoring.constants, "reload_database_configurations", lambda *a, **k: True)
    monkeypatch.setattr(monitoring.metrics, "build_dashboard", lambda *a, **k: {})
    monkeypatch.setattr(monitoring.constants, "set_dashboard", lambda data: 1)
    monkeypatch.setattr(monitoring, "_process_monitoring", lambda *a, **k: {})
    monkeypatch.setattr(monitoring, "publish_threadsafe", lambda event: None)
    monkeypatch.setattr(monitoring.state, "cycles_ok", 0)
    monkeypatch.setattr(monitoring.state, "cycles_failed", 0)
    monkeypatch.setattr(monitoring.state, "last_error", "")


def test_a_cycle_already_running_is_skipped(monkeypatch):
    _isolate(monkeypatch)
    assert monitoring._cycle_lock.acquire(blocking=False)
    try:
        assert monitoring.run_cycle() == {"skipped": True}
        assert monitoring.state.cycles_ok == 0
    finally:
        monitoring._cycle_lock.release()


def test_a_failed_collection_is_counted_and_the_lock_is_released(monkeypatch):
    _isolate(monkeypatch)

    def boom(*args, **kwargs):
        raise RuntimeError("DIAGNET injoignable")

    monkeypatch.setattr(monitoring.collector, "collect_all", boom)
    assert monitoring.run_cycle() == {}
    assert monitoring.state.cycles_failed == 1 and "DIAGNET injoignable" in monitoring.state.last_error
    assert monitoring._cycle_lock.locked() is False

    monkeypatch.setattr(monitoring.collector, "collect_all", lambda *args, **kwargs: {})     # le cycle suivant repart
    monitoring.run_cycle()
    assert monitoring.state.cycles_ok == 1
