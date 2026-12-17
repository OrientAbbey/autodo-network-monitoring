"""Frontière de type de `metrics_5min.ts` : SQLite renvoie du texte, MySQL un datetime."""
from datetime import datetime, timedelta

from core import history


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._rows[0] if self._rows else None


class _Conn:
    """Connexion factice : chaque execute() consomme le jeu de lignes suivant de la file partagée."""

    def __init__(self, results):
        self._results = results

    def execute(self, *args, **kwargs):
        return _Result(self._results.pop(0))


class _Ctx:
    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self._conn

    def __exit__(self, *exc):
        return False


def _patch(monkeypatch, *results):
    queue = list(results)                                  # partagée entre toutes les connexions ouvertes
    monkeypatch.setattr(history, "local_conn", lambda: _Ctx(_Conn(queue)))


def test_instant_accepts_text_and_datetime():
    assert history.instant("2026-01-02 03:04:05") == datetime(2026, 1, 2, 3, 4, 5)
    assert history.instant(datetime(2026, 1, 2, 3, 4, 5)) == datetime(2026, 1, 2, 3, 4, 5)


def test_load_series_returns_datetime_stamps(monkeypatch):
    _patch(monkeypatch, [{"ts": "2026-01-01 00:00:00", "traffic_gbps": 1.0}])
    rows = history.load_series("kribi", datetime(2025, 12, 1), datetime(2026, 1, 1))
    assert rows[0]["ts"] == datetime(2026, 1, 1) and isinstance(rows[0]["ts"], datetime)


def test_values_at_is_indexed_by_datetime(monkeypatch):
    _patch(monkeypatch, [{"ts": "2026-01-01 00:00:00", "traffic_gbps": 2.0}])
    rows = history.values_at("kribi", [datetime(2026, 1, 1)])
    assert list(rows) == [datetime(2026, 1, 1)] and rows[datetime(2026, 1, 1)]["traffic_gbps"] == 2.0


def test_traffic_grid_handles_a_text_max_ts(monkeypatch):
    rows = [{"ts": "2026-01-01 00:00:00", "traffic_gbps": 1.0},
            {"ts": "2026-01-01 00:05:00", "traffic_gbps": 2.0}]
    _patch(monkeypatch, ["2026-01-01 00:05:00"], rows)          # MAX(ts) en texte, puis les relevés
    latest, values = history.traffic_grid("kribi", days=1)
    assert latest == datetime(2026, 1, 1, 0, 5) and values[-1] == 2.0


def test_bucket_means_needs_datetime_instants():
    rows = [(datetime(2026, 1, 1, 0, 1), 1.0), (datetime(2026, 1, 1, 0, 2), 3.0)]
    means = history._bucket_means(rows)
    assert list(means.values()) == [2.0]
    assert datetime(2026, 1, 1) + timedelta(minutes=15) > datetime(2026, 1, 1)
