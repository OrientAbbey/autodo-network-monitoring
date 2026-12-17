"""COUCHE BASE DE DONNÉES — SQLAlchemy 2.x (Core, sans ORM) + PyMySQL.

Choix et justification : voir README § « Décisions techniques ».

* base LOCALE (tickets, visites, journaux)  : un moteur, pool 8+8, transactions explicites
  (``with local_tx() as c`` : COMMIT à la sortie, ROLLBACK sur exception — il n'existe plus de ``commit()`` à oublier).
* bases DIAGNET (≈ 20, LECTURE SEULE)       : un moteur léger par (hôte, port, base), session ``READ ONLY`` imposée,
  délai d'exécution borné côté serveur, mode AUTOCOMMIT (aucune transaction qui traîne), pre-ping + recyclage
  (les pare-feux coupent les connexions inactives entre deux cycles de 5 min).
* schéma : migrations versionnées minimalistes (table ``schema_version``), idempotentes, sans Alembic.
"""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL, Connection, Engine
from sqlalchemy.pool import NullPool

from .config import fmt, now_local, settings
from .logger import get_logger

logger = get_logger(__name__)

_local_engine: Engine | None = None
_diag_engines: dict[tuple, Engine] = {}
_lock = threading.Lock()
# SQLite has no row-level locks, so serialize local write transactions in this single-worker app.
_sqlite_write_lock = threading.RLock()


def is_sqlite() -> bool:
    """La base LOCALE est-elle SQLite (mode démo) plutôt que MySQL (production) ?"""
    return settings.db_backend == "sqlite"


# ----------------------------------------------------------------------------
# Moteurs
# ----------------------------------------------------------------------------
def _sqlite_pragmas(dbapi_conn, _record):
    """Réglages SQLite par connexion : WAL (lecteurs concurrents + 1 écrivain), attente des verrous, synchro modérée."""
    cur = dbapi_conn.cursor()
    try:
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA foreign_keys=ON")
    finally:
        cur.close()


def local_engine() -> Engine:
    """Moteur SQLAlchemy de la base locale (tickets, comptes, historique), créé une seule fois et partagé par tous les threads."""
    global _local_engine
    with _lock:
        if _local_engine is None:
            if is_sqlite():
                path = settings.data_dir / f"{settings.local_db_name}.sqlite"
                path.parent.mkdir(parents=True, exist_ok=True)
                _local_engine = create_engine(
                    f"sqlite+pysqlite:///{path.as_posix()}",
                    connect_args={"check_same_thread": False, "timeout": 30},
                    poolclass=NullPool,
                )
                event.listen(_local_engine, "connect", _sqlite_pragmas)
            else:
                url = URL.create("mysql+pymysql", username=settings.local_db_user, password=settings.local_db_pass,
                                 host=settings.local_db_host, port=settings.local_db_port,
                                 database=settings.local_db_name, query={"charset": "utf8mb4"})
                _local_engine = create_engine(
                    url, pool_size=settings.local_pool_size, max_overflow=settings.local_pool_overflow,
                    pool_timeout=10, pool_pre_ping=True, pool_recycle=1800,
                    connect_args={"connect_timeout": 5, "read_timeout": 30, "write_timeout": 30},
                )
        return _local_engine


def _enforce_read_only(dbapi_conn, _record):
    """Garde-fou : la session DIAGNET ne PEUT PAS écrire, même si le compte en avait le droit."""
    cur = dbapi_conn.cursor()
    try:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        maria = "mariadb" in str(getattr(dbapi_conn, "server_version", "")).lower()
        try:
            if maria:
                cur.execute(f"SET SESSION max_statement_time = {int(settings.diag_statement_timeout)}")
            else:
                cur.execute(f"SET SESSION max_execution_time = {int(settings.diag_statement_timeout) * 1000}")
        except Exception:   # variable absente selon la version/les droits : le read_timeout client reste actif
            logger.debug("Délai d'exécution serveur non appliqué")
    finally:
        cur.close()


def diag_engine(host: str, db_name: str, port: int | None = None) -> Engine:
    """Moteur DIAGNET (lecture seule), partagé par toutes les clés pointant vers la même base."""
    port = port or settings.diag_port
    key = (host, port, db_name)
    with _lock:
        eng = _diag_engines.get(key)
        if eng is None:
            url = URL.create("mysql+pymysql", username=settings.diag_user, password=settings.diag_pass,
                             host=host, port=port, database=db_name, query={"charset": "utf8mb4"})
            eng = create_engine(
                url, pool_size=1, max_overflow=1, pool_timeout=settings.collect_db_timeout,
                pool_pre_ping=True, pool_recycle=240, isolation_level="AUTOCOMMIT",
                connect_args={"connect_timeout": settings.diag_connect_timeout,
                              "read_timeout": settings.diag_read_timeout, "write_timeout": 5},
            )
            event.listen(eng, "connect", _enforce_read_only)
            _diag_engines[key] = eng
        return eng


def dispose_all() -> None:
    global _local_engine
    with _lock:
        for e in _diag_engines.values():
            e.dispose()
        _diag_engines.clear()
        if _local_engine is not None:
            _local_engine.dispose()
            _local_engine = None


# ----------------------------------------------------------------------------
# Accès base locale
# ----------------------------------------------------------------------------
@contextmanager
def local_tx() -> Iterator[Connection]:
    """Transaction d'écriture : COMMIT à la sortie normale, ROLLBACK sur exception."""
    if is_sqlite():
        # SQLite n'a ni SELECT ... FOR UPDATE ni verrous de ligne. Sérialiser les
        # transactions locales pour garder les décisions multi-étapes atomiques.
        with _sqlite_write_lock, local_engine().begin() as conn:
            yield conn
        return
    with local_engine().begin() as conn:
        yield conn


@contextmanager
def local_conn() -> Iterator[Connection]:
    """Connexion de lecture (rien n'est validé ; la connexion est rendue au pool)."""
    with local_engine().connect() as conn:
        yield conn


def fetch_all(conn: Connection, sql: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]


def fetch_one(conn: Connection, sql: str, **params) -> dict | None:
    r = conn.execute(text(sql), params).mappings().first()
    return dict(r) if r else None


def ping_local() -> bool:
    try:
        with local_conn() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def purge_sql(table: str, column: str, batch: int, sqlite: bool) -> str:
    """Requête de purge par lots pour ``table``/``column`` : SQLite n'accepte pas ``DELETE … LIMIT``, on borne par rowid."""
    if sqlite:
        return f"DELETE FROM {table} WHERE rowid IN (SELECT rowid FROM {table} WHERE {column} < :v LIMIT {int(batch)})"
    return f"DELETE FROM {table} WHERE {column} < :v LIMIT {int(batch)}"


def delete_older_than(table: str, column: str, cutoff: str, batch: int) -> int:
    """Supprime au plus ``batch`` lignes plus anciennes que ``cutoff`` ; retourne le nombre supprimé.

    ``table`` et ``column`` sont des constantes internes (jamais une entrée utilisateur) ; la valeur est liée.
    """
    with local_tx() as conn:
        return conn.execute(text(purge_sql(table, column, batch, is_sqlite())), {"v": cutoff}).rowcount


# ----------------------------------------------------------------------------
# Migrations (sans Alembic) — chaque étape est idempotente
# ----------------------------------------------------------------------------
def _col_exists(conn: Connection, table: str, col: str) -> bool:
    return bool(conn.execute(text(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = :t AND column_name = :c"),
        {"t": table, "c": col}).first())


def _idx_exists(conn: Connection, table: str, idx: str) -> bool:
    return bool(conn.execute(text(
        "SELECT 1 FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = :t AND index_name = :i"),
        {"t": table, "i": idx}).first())


def _add_col(conn: Connection, table: str, col: str, ddl: str) -> None:
    if not _col_exists(conn, table, col):
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))


def _add_idx(conn: Connection, table: str, idx: str, ddl: str, unique: bool = False) -> None:
    if not _idx_exists(conn, table, idx):
        try:
            conn.execute(text(f"CREATE {'UNIQUE ' if unique else ''}INDEX {idx} ON {table} {ddl}"))
        except Exception as e:   # ex. doublons historiques : on n'échoue pas au démarrage
            logger.warning("Index %s non créé (%s)", idx, str(e)[:120])


def _m1_baseline(conn: Connection) -> None:
    """Migration 1 : crée les tables d'origine (tickets_tb, daily_users, logs, ticket_counters, notification_state) si elles n'existent pas."""
    conn.execute(text("""CREATE TABLE IF NOT EXISTS tickets_tb (
        id BIGINT NOT NULL PRIMARY KEY, type VARCHAR(20) NOT NULL, site VARCHAR(50) NOT NULL,
        database_name VARCHAR(50) NOT NULL, timestamp DATETIME NOT NULL, value DECIMAL(10,3) NOT NULL,
        status VARCHAR(20) NOT NULL DEFAULT 'open', agent VARCHAR(50) NOT NULL DEFAULT 'DIAGNET',
        severity VARCHAR(20) NOT NULL DEFAULT 'critical', closure_timestamp DATETIME DEFAULT NULL,
        closure_pending_timestamp DATETIME DEFAULT NULL, closure_reason TEXT DEFAULT NULL,
        autin_id VARCHAR(50) DEFAULT NULL, external_api_ticket_id VARCHAR(100) DEFAULT NULL,
        ttr_seconds INT DEFAULT NULL, category TINYINT DEFAULT NULL, pertes CHAR(3) NOT NULL DEFAULT 'No',
        last_values JSON DEFAULT NULL, description TEXT NOT NULL, reason TEXT DEFAULT NULL,
        pertes_warnings JSON DEFAULT NULL,
        INDEX idx_ticket_filter (database_name, type, status, category), INDEX idx_timestamp (timestamp)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS daily_users (
        `date` VARCHAR(10) NOT NULL, client_id VARCHAR(255) NOT NULL, last_seen DATETIME NOT NULL,
        visits_count INT NOT NULL DEFAULT 0, last_ip VARCHAR(45), user_agent TEXT,
        PRIMARY KEY (`date`, client_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS logs (
        id INT AUTO_INCREMENT PRIMARY KEY, ip_address VARCHAR(45) NOT NULL,
        access_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP, action VARCHAR(100) NOT NULL DEFAULT 'criteria_access',
        INDEX idx_ip_time (ip_address, access_time), INDEX idx_access_time (access_time), INDEX idx_action (action)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("CREATE TABLE IF NOT EXISTS ticket_counters (day DATE PRIMARY KEY, n INT NOT NULL) ENGINE=InnoDB"))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS notification_state (
        recipient VARCHAR(255) NOT NULL PRIMARY KEY, ticket_ids TEXT, sent_at DATETIME NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))


def _m2_tickets_outbox(conn: Connection) -> None:
    """Version (verrouillage optimiste) + « outbox » Orange (état, tentatives, prochaine échéance)."""
    _add_col(conn, "tickets_tb", "version", "INT NOT NULL DEFAULT 0")
    _add_col(conn, "tickets_tb", "orange_sync_state", "VARCHAR(16) NOT NULL DEFAULT 'pending'")
    _add_col(conn, "tickets_tb", "orange_attempts", "INT NOT NULL DEFAULT 0")
    _add_col(conn, "tickets_tb", "orange_next_retry_at", "DATETIME NULL")
    _add_col(conn, "tickets_tb", "orange_last_error", "VARCHAR(255) NULL")
    # reprise de l'existant
    conn.execute(text("UPDATE tickets_tb SET orange_sync_state = 'synced' WHERE orange_sync_state = 'pending' "
                   "AND external_api_ticket_id IS NOT NULL AND external_api_ticket_id <> '' AND status = 'open'"))
    conn.execute(text("UPDATE tickets_tb SET orange_sync_state = 'closed' WHERE status = 'closed' "
                   "AND orange_sync_state IN ('pending','synced')"))
    _add_idx(conn, "tickets_tb", "idx_status_ts", "(status, timestamp)")
    _add_idx(conn, "tickets_tb", "idx_orange_sync", "(orange_sync_state, orange_next_retry_at)")
    _add_idx(conn, "tickets_tb", "uq_external_ticket", "(external_api_ticket_id)", unique=True)


def _m3_logs_datetime(conn: Connection) -> None:
    """logs.access_time : TIMESTAMP (converti selon le fuseau de session) → DATETIME locale, comme le reste du schéma."""
    row = conn.execute(text("SELECT data_type FROM information_schema.columns WHERE table_schema = DATABASE() "
                         "AND table_name = 'logs' AND column_name = 'access_time'")).first()
    if row and str(row[0]).lower() == "timestamp":
        conn.execute(text("ALTER TABLE logs MODIFY access_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"))


def _m4_comptes_gouvernance(conn: Connection) -> None:
    """Comptes nominatifs, audit, versions de configuration, maintenance, accusés, journal de ticket, pics d'usage."""
    conn.execute(text("""CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY, username VARCHAR(64) NOT NULL, display_name VARCHAR(100) NOT NULL,
        role VARCHAR(16) NOT NULL, password_hash VARCHAR(255) NOT NULL, active TINYINT(1) NOT NULL DEFAULT 1,
        must_change_password TINYINT(1) NOT NULL DEFAULT 1, created_at DATETIME NOT NULL, last_login_at DATETIME NULL,
        failed_logins INT NOT NULL DEFAULT 0, locked_until DATETIME NULL,
        UNIQUE KEY uq_users_username (username)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS audit_log (
        id BIGINT AUTO_INCREMENT PRIMARY KEY, at DATETIME NOT NULL, actor VARCHAR(64) NOT NULL, ip VARCHAR(45) NOT NULL,
        action VARCHAR(64) NOT NULL, target VARCHAR(128) NOT NULL DEFAULT '', details JSON NULL,
        INDEX idx_audit_at (at), INDEX idx_audit_action (action)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS config_versions (
        id INT AUTO_INCREMENT PRIMARY KEY, at DATETIME NOT NULL, actor VARCHAR(64) NOT NULL, comment VARCHAR(200) NOT NULL DEFAULT '',
        config_json LONGTEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS maintenance_windows (
        id INT AUTO_INCREMENT PRIMARY KEY, db_key VARCHAR(50) NOT NULL, starts_at DATETIME NOT NULL, ends_at DATETIME NOT NULL,
        reason VARCHAR(200) NOT NULL DEFAULT '', created_by VARCHAR(64) NOT NULL, auto_silence TINYINT(1) NOT NULL DEFAULT 0,
        INDEX idx_maintenance_db (db_key, ends_at)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS alert_acks (
        ticket_id BIGINT NOT NULL PRIMARY KEY, acked_at DATETIME NOT NULL, acked_by VARCHAR(64) NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS ticket_events (
        id BIGINT AUTO_INCREMENT PRIMARY KEY, ticket_id BIGINT NOT NULL, at DATETIME NOT NULL, kind VARCHAR(32) NOT NULL,
        message TEXT NOT NULL, actor VARCHAR(64) NOT NULL DEFAULT 'système', to_orange TINYINT(1) NOT NULL DEFAULT 0,
        orange_sent TINYINT(1) NOT NULL DEFAULT 0, INDEX idx_events_ticket (ticket_id, at),
        INDEX idx_events_orange (to_orange, orange_sent)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS usage_peaks (
        `day` DATE NOT NULL PRIMARY KEY, peak_viewers INT NOT NULL, peak_at DATETIME NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS ticket_feedback (
        ticket_id BIGINT NOT NULL PRIMARY KEY, label VARCHAR(8) NOT NULL, given_by VARCHAR(64) NOT NULL, given_at DATETIME NOT NULL
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    _add_col(conn, "tickets_tb", "validation_state", "VARCHAR(16) NOT NULL DEFAULT 'auto'")
    _add_col(conn, "tickets_tb", "last_note_value", "DECIMAL(10,3) NULL")
    _add_col(conn, "tickets_tb", "last_note_at", "DATETIME NULL")
    _add_idx(conn, "tickets_tb", "idx_validation", "(validation_state, status)")


def _m5_historique_detecteurs(conn: Connection) -> None:
    """Historique local des métriques (D2), état des détecteurs « futurs » et leurs verdicts en mode ombre."""
    conn.execute(text("""CREATE TABLE IF NOT EXISTS metrics_5min (
        db_key VARCHAR(50) NOT NULL, ts DATETIME NOT NULL, traffic_gbps DOUBLE NULL, loss_pct DOUBLE NULL,
        latency_ms DOUBLE NULL, tcp_no_response_pct DOUBLE NULL, tcp_block_wp_up_pct DOUBLE NULL, dns_malformed_pct DOUBLE NULL,
        PRIMARY KEY (db_key, ts), INDEX idx_metrics_ts (ts)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS detector_settings (
        detector VARCHAR(32) NOT NULL PRIMARY KEY, enabled TINYINT(1) NOT NULL DEFAULT 1, trained_at DATETIME NULL,
        metrics_json TEXT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
    conn.execute(text("""CREATE TABLE IF NOT EXISTS detector_verdicts (
        id BIGINT AUTO_INCREMENT PRIMARY KEY, detector VARCHAR(32) NOT NULL, db_key VARCHAR(50) NOT NULL, ts DATETIME NOT NULL,
        score DOUBLE NULL, explanation TEXT NOT NULL, created_at DATETIME NOT NULL,
        UNIQUE KEY uq_verdict (detector, db_key, ts), INDEX idx_verdict_ts (ts)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))


def _m6_archive_logs(conn: Connection) -> None:
    """L'ancienne table ``logs`` (actions de configuration par IP) est remplacée par ``audit_log`` (qui, quoi, depuis où, avec le détail).

    On la RENOMME en ``logs_archived`` au lieu de la supprimer : aucune donnée n'est détruite par une migration automatique.
    Un administrateur peut la supprimer à la main (``DROP TABLE logs_archived``) après vérification.
    """
    names = {r[0] for r in conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE()"))}
    if "logs" in names and "logs_archived" not in names:
        conn.execute(text("RENAME TABLE logs TO logs_archived"))


MIGRATIONS = [
    (1, "baseline", _m1_baseline),
    (2, "tickets: version + outbox Orange + index", _m2_tickets_outbox),
    (3, "logs.access_time en DATETIME", _m3_logs_datetime),
    (4, "comptes, audit, versions, maintenance, accusés, journal de ticket", _m4_comptes_gouvernance),
    (5, "historique 5 min, détecteurs et verdicts (mode ombre)", _m5_historique_detecteurs),
    (6, "logs → logs_archived (remplacée par audit_log)", _m6_archive_logs),
]

# Schéma SQLite « final » (baseline + toutes les migrations fusionnées) : pas de ALTER/information_schema.
_SQLITE_TABLES = (
    """CREATE TABLE IF NOT EXISTS tickets_tb (
        id INTEGER NOT NULL PRIMARY KEY, type TEXT NOT NULL, site TEXT NOT NULL,
        database_name TEXT NOT NULL, timestamp TEXT NOT NULL, value NUMERIC NOT NULL,
        status TEXT NOT NULL DEFAULT 'open', agent TEXT NOT NULL DEFAULT 'DIAGNET',
        severity TEXT NOT NULL DEFAULT 'critical', closure_timestamp TEXT DEFAULT NULL,
        closure_pending_timestamp TEXT DEFAULT NULL, closure_reason TEXT DEFAULT NULL,
        autin_id TEXT DEFAULT NULL, external_api_ticket_id TEXT DEFAULT NULL,
        ttr_seconds INTEGER DEFAULT NULL, category INTEGER DEFAULT NULL, pertes TEXT NOT NULL DEFAULT 'No',
        last_values TEXT DEFAULT NULL, description TEXT NOT NULL, reason TEXT DEFAULT NULL,
        pertes_warnings TEXT DEFAULT NULL, version INTEGER NOT NULL DEFAULT 0,
        orange_sync_state TEXT NOT NULL DEFAULT 'pending', orange_attempts INTEGER NOT NULL DEFAULT 0,
        orange_next_retry_at TEXT DEFAULT NULL, orange_last_error TEXT DEFAULT NULL,
        validation_state TEXT NOT NULL DEFAULT 'auto', last_note_value NUMERIC DEFAULT NULL, last_note_at TEXT DEFAULT NULL)""",
    """CREATE TABLE IF NOT EXISTS daily_users (
        `date` TEXT NOT NULL, client_id TEXT NOT NULL, last_seen TEXT NOT NULL,
        visits_count INTEGER NOT NULL DEFAULT 0, last_ip TEXT, user_agent TEXT,
        PRIMARY KEY (`date`, client_id))""",
    """CREATE TABLE IF NOT EXISTS logs_archived (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ip_address TEXT NOT NULL,
        access_time TEXT DEFAULT CURRENT_TIMESTAMP, action TEXT NOT NULL DEFAULT 'criteria_access')""",
    "CREATE TABLE IF NOT EXISTS ticket_counters (day TEXT PRIMARY KEY, n INTEGER NOT NULL)",
    """CREATE TABLE IF NOT EXISTS notification_state (
        recipient TEXT NOT NULL PRIMARY KEY, ticket_ids TEXT, sent_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
        role TEXT NOT NULL, password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1,
        must_change_password INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login_at TEXT,
        failed_logins INTEGER NOT NULL DEFAULT 0, locked_until TEXT)""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL, ip TEXT NOT NULL,
        action TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', details TEXT)""",
    """CREATE TABLE IF NOT EXISTS config_versions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor TEXT NOT NULL,
        comment TEXT NOT NULL DEFAULT '', config_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS maintenance_windows (
        id INTEGER PRIMARY KEY AUTOINCREMENT, db_key TEXT NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, auto_silence INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS alert_acks (
        ticket_id INTEGER NOT NULL PRIMARY KEY, acked_at TEXT NOT NULL, acked_by TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ticket_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL, at TEXT NOT NULL,
        kind TEXT NOT NULL, message TEXT NOT NULL, actor TEXT NOT NULL DEFAULT 'système',
        to_orange INTEGER NOT NULL DEFAULT 0, orange_sent INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS usage_peaks (
        day TEXT NOT NULL PRIMARY KEY, peak_viewers INTEGER NOT NULL, peak_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ticket_feedback (
        ticket_id INTEGER NOT NULL PRIMARY KEY, label TEXT NOT NULL, given_by TEXT NOT NULL, given_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS metrics_5min (
        db_key TEXT NOT NULL, ts TEXT NOT NULL, traffic_gbps REAL, loss_pct REAL, latency_ms REAL,
        tcp_no_response_pct REAL, tcp_block_wp_up_pct REAL, dns_malformed_pct REAL, PRIMARY KEY (db_key, ts))""",
    """CREATE TABLE IF NOT EXISTS detector_settings (
        detector TEXT NOT NULL PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, trained_at TEXT, metrics_json TEXT)""",
    """CREATE TABLE IF NOT EXISTS detector_verdicts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, detector TEXT NOT NULL, db_key TEXT NOT NULL, ts TEXT NOT NULL,
        score REAL, explanation TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (detector, db_key, ts))""",
    """CREATE TABLE IF NOT EXISTS schema_version (
        version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)""",
)
_SQLITE_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_ticket_filter ON tickets_tb (database_name, type, status, category)",
    "CREATE INDEX IF NOT EXISTS idx_timestamp ON tickets_tb (timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_status_ts ON tickets_tb (status, timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_orange_sync ON tickets_tb (orange_sync_state, orange_next_retry_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_external_ticket ON tickets_tb (external_api_ticket_id)",
    "CREATE INDEX IF NOT EXISTS idx_ip_time ON logs_archived (ip_address, access_time)",
    "CREATE INDEX IF NOT EXISTS idx_access_time ON logs_archived (access_time)",
    "CREATE INDEX IF NOT EXISTS idx_action ON logs_archived (action)",
    "CREATE INDEX IF NOT EXISTS idx_audit_at ON audit_log (at)",
    "CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_log (action)",
    "CREATE INDEX IF NOT EXISTS idx_maintenance_db ON maintenance_windows (db_key, ends_at)",
    "CREATE INDEX IF NOT EXISTS idx_events_ticket ON ticket_events (ticket_id, at)",
    "CREATE INDEX IF NOT EXISTS idx_events_orange ON ticket_events (to_orange, orange_sent)",
    "CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics_5min (ts)",
    "CREATE INDEX IF NOT EXISTS idx_verdict_ts ON detector_verdicts (ts)",
    "CREATE INDEX IF NOT EXISTS idx_validation ON tickets_tb (validation_state, status)",
)


def _sqlite_table_names() -> list[str]:
    return re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", "\n".join(_SQLITE_TABLES))


def _sqlite_expected_columns() -> dict[str, dict[str, str]]:
    """Colonnes du schéma final : le schéma complet est créé sur une base mémoire neuve puis interrogé."""
    reference = create_engine("sqlite://", poolclass=NullPool)
    try:
        with reference.connect() as conn:
            for statement in _SQLITE_TABLES:
                conn.execute(text(statement))
            return {table: {row[1]: row[2] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
                    for table in _sqlite_table_names()}
    finally:
        reference.dispose()


def _sync_sqlite_columns(conn) -> list[str]:
    """Ajoute les colonnes manquantes d'une base SQLite créée par une version antérieure.

    ``CREATE TABLE IF NOT EXISTS`` ne touche pas une table existante : sans cette synchronisation, une ancienne
    base de démo resterait incomplète alors que toutes les migrations seraient marquées appliquées.
    """
    existing_tables = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))}
    added = []
    for table, columns in _sqlite_expected_columns().items():
        if table not in existing_tables:
            continue
        present = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
        for column, column_type in columns.items():
            if column not in present:
                conn.execute(text(f'ALTER TABLE {table} ADD COLUMN "{column}" {column_type}'))
                added.append(f"{table}.{column}")
    return added


def _ensure_schema_sqlite() -> bool:
    """Crée le schéma SQLite final, complète une base antérieure et marque les migrations appliquées (idempotent)."""
    try:
        with local_tx() as c:
            for stmt in _SQLITE_TABLES:
                c.execute(text(stmt))
            added = _sync_sqlite_columns(c)          # AVANT les index : un index peut référencer une colonne récente
            if added:
                logger.info("SQLite : %d colonne(s) ajoutée(s) à une base existante (%s)", len(added), ", ".join(added[:8]))
            for stmt in _SQLITE_INDEXES:
                c.execute(text(stmt))
            for version, name, _fn in MIGRATIONS:
                c.execute(text("INSERT OR IGNORE INTO schema_version (version, name, applied_at) VALUES (:v, :n, :t)"),
                          {"v": version, "n": name, "t": fmt(now_local().replace(tzinfo=None))})
        return True
    except Exception:
        logger.exception("Initialisation du schéma SQLite impossible")
        return False


def ensure_schema() -> bool:
    """Applique les migrations manquantes. Retourne False si la base est inaccessible."""
    if is_sqlite():
        return _ensure_schema_sqlite()
    try:
        with local_tx() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS schema_version (version INT PRIMARY KEY, "
                           "name VARCHAR(100) NOT NULL, applied_at DATETIME NOT NULL) ENGINE=InnoDB"))
            applied = {r[0] for r in conn.execute(text("SELECT version FROM schema_version"))}
        for version, name, fn in MIGRATIONS:
            if version in applied:
                continue
            with local_tx() as conn:
                fn(conn)
                conn.execute(text("INSERT INTO schema_version (version, name, applied_at) VALUES (:v, :n, :t)"),
                          {"v": version, "n": name, "t": fmt(now_local().replace(tzinfo=None))})
            logger.info("Migration %s appliquée : %s", version, name)
        return True
    except Exception:
        logger.exception("Vérification/migration du schéma impossible")
        return False
