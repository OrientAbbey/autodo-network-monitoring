"""Schéma SQLite : une base antérieure reçoit les colonnes manquantes avant que les migrations soient marquées appliquées."""
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from core import db


def test_missing_columns_are_added_to_an_existing_sqlite_database():
    engine = create_engine("sqlite://", poolclass=NullPool)
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL)"))
            conn.execute(text("CREATE TABLE tickets_tb (id INTEGER PRIMARY KEY, type TEXT NOT NULL)"))
            added = db._sync_sqlite_columns(conn)
            assert "users.password_hash" in added and "tickets_tb.version" in added
            user_columns = {row[1] for row in conn.execute(text("PRAGMA table_info(users)"))}
            assert {"locked_until", "failed_logins", "must_change_password"} <= user_columns
            # idempotent : une deuxième passe n'ajoute rien
            assert db._sync_sqlite_columns(conn) == []
    finally:
        engine.dispose()


def test_tables_absent_from_the_file_are_not_created_by_the_sync():
    engine = create_engine("sqlite://", poolclass=NullPool)
    try:
        with engine.connect() as conn:
            conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL)"))
            db._sync_sqlite_columns(conn)
            tables = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))}
            assert tables == {"users"}
    finally:
        engine.dispose()
