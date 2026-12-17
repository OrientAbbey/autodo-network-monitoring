"""Purge par lots : SQL correct pour SQLite (rowid) et MySQL (DELETE … LIMIT)."""
import sqlite3

from core.db import purge_sql


def _sqlite_with_rows():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE metrics_5min (ts TEXT, v INT)")
    conn.executemany("INSERT INTO metrics_5min (ts, v) VALUES (?, ?)",
                     [("2026-01-01 00:00:00", i) for i in range(5)] + [("2026-06-01 00:00:00", i) for i in range(3)])
    return conn


def test_sqlite_purge_sql_runs_and_is_batched():
    sql = purge_sql("metrics_5min", "ts", 3, sqlite=True)
    assert "rowid IN" in sql and "LIMIT 3" in sql
    conn = _sqlite_with_rows()
    deleted = conn.execute(sql, {"v": "2026-03-01 00:00:00"}).rowcount
    assert deleted == 3                                       # un lot au maximum
    assert conn.execute("SELECT COUNT(*) FROM metrics_5min").fetchone()[0] == 5


def test_sqlite_purge_loop_removes_all_old_rows():
    conn = _sqlite_with_rows()
    sql = purge_sql("metrics_5min", "ts", 2, sqlite=True)
    total = 0
    while True:
        n = conn.execute(sql, {"v": "2026-03-01 00:00:00"}).rowcount
        total += n
        if n < 2:
            break
    assert total == 5
    assert conn.execute("SELECT COUNT(*) FROM metrics_5min").fetchone()[0] == 3


def test_mysql_purge_sql_uses_delete_limit():
    sql = purge_sql("daily_users", "`date`", 5000, sqlite=False)
    assert sql == "DELETE FROM daily_users WHERE `date` < :v LIMIT 5000"
