"""Versioned, additive SQLite migrations for the TVmaze catalogue.

Each migration runs once, inside a transaction, and is recorded in ``tv_schema_migrations``. They only ever add tables,
columns and indexes: existing programmes, episodes, ingestion runs and audience data are never rewritten or dropped.
Migration 1 is the pre-existing base schema (created with IF NOT EXISTS by ``store.SCHEMA``), so an old database is
adopted in place and a new one reaches the same state.
"""
import sqlite3

from .timeutil import iso, utcnow

TABLES_V2 = """
CREATE TABLE IF NOT EXISTS tv_channels (
    channel_kind TEXT NOT NULL, channel_id INTEGER NOT NULL, name TEXT NOT NULL, country_code TEXT, country_name TEXT,
    timezone TEXT, official_site TEXT, broadcaster_id TEXT, availability_scope TEXT, source TEXT NOT NULL DEFAULT 'TVmaze',
    first_seen_at TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY (channel_kind, channel_id));
CREATE TABLE IF NOT EXISTS tv_seasons (
    season_id INTEGER PRIMARY KEY, programme_id INTEGER NOT NULL, number INTEGER, name TEXT, episode_order INTEGER,
    premiere_date TEXT, end_date TEXT, network TEXT, streaming_platform TEXT, image TEXT, summary TEXT, source_url TEXT,
    source TEXT NOT NULL DEFAULT 'TVmaze', fetched_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_tv_seasons_prog ON tv_seasons (programme_id, number);
CREATE TABLE IF NOT EXISTS tv_show_episodes (
    episode_id INTEGER PRIMARY KEY, programme_id INTEGER NOT NULL, season INTEGER, number INTEGER, episode_type TEXT,
    title TEXT, airdate TEXT, airtime TEXT, airstamp TEXT, runtime INTEGER, rating REAL, image TEXT, summary TEXT,
    source_url TEXT, source TEXT NOT NULL DEFAULT 'TVmaze', fetched_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_tv_show_episodes_prog ON tv_show_episodes (programme_id, season, number);
CREATE INDEX IF NOT EXISTS ix_tv_show_episodes_air ON tv_show_episodes (airstamp);
CREATE TABLE IF NOT EXISTS tv_people (
    person_id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT, birthday TEXT, deathday TEXT, gender TEXT,
    image TEXT, source_url TEXT, source_updated INTEGER, source TEXT NOT NULL DEFAULT 'TVmaze', first_seen_at TEXT NOT NULL,
    fetched_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_tv_people_name ON tv_people (name COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS tv_credits (
    credit_key TEXT PRIMARY KEY, credit_type TEXT NOT NULL, person_id INTEGER NOT NULL, programme_id INTEGER,
    episode_id INTEGER, character_id INTEGER, character_name TEXT, crew_role TEXT, is_voice INTEGER, is_self INTEGER,
    character_image TEXT, source TEXT NOT NULL DEFAULT 'TVmaze', fetched_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_tv_credits_person ON tv_credits (person_id, credit_type);
CREATE INDEX IF NOT EXISTS ix_tv_credits_prog ON tv_credits (programme_id, credit_type);
CREATE INDEX IF NOT EXISTS ix_tv_credits_ep ON tv_credits (episode_id, credit_type);
CREATE TABLE IF NOT EXISTS tv_akas (
    programme_id INTEGER NOT NULL, name TEXT NOT NULL, country_code TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'TVmaze',
    fetched_at TEXT NOT NULL, PRIMARY KEY (programme_id, name, country_code));
CREATE TABLE IF NOT EXISTS tv_images (
    owner_type TEXT NOT NULL, owner_id INTEGER NOT NULL, image_id INTEGER NOT NULL, kind TEXT, is_main INTEGER,
    url_original TEXT, url_medium TEXT, width INTEGER, height INTEGER, source TEXT NOT NULL DEFAULT 'TVmaze',
    fetched_at TEXT NOT NULL, PRIMARY KEY (owner_type, owner_id, image_id));
CREATE TABLE IF NOT EXISTS tv_schedule_coverage (
    kind TEXT NOT NULL, country TEXT NOT NULL, schedule_date TEXT NOT NULL, status TEXT NOT NULL, items INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL, error TEXT, PRIMARY KEY (kind, country, schedule_date));
CREATE TABLE IF NOT EXISTS tv_sync_state (
    resource TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '', cursor TEXT, status TEXT NOT NULL DEFAULT 'idle',
    updated_at TEXT NOT NULL, details TEXT, PRIMARY KEY (resource, scope));
CREATE TABLE IF NOT EXISTS tv_sync_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT, resource TEXT NOT NULL, mode TEXT,
    status TEXT NOT NULL, examined INTEGER DEFAULT 0, refreshed INTEGER DEFAULT 0, skipped INTEGER DEFAULT 0,
    unchanged INTEGER DEFAULT 0, errors INTEGER DEFAULT 0, detail TEXT);
CREATE TABLE IF NOT EXISTS tv_change_log (
    change_id INTEGER PRIMARY KEY AUTOINCREMENT, changed_at TEXT NOT NULL, entity_type TEXT NOT NULL, entity_id INTEGER NOT NULL,
    change TEXT NOT NULL, source_updated TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_tv_change_log_entity ON tv_change_log (entity_type, entity_id);
"""

# (table, column, definition): added only when missing, so re-running is a no-op.
COLUMNS_V3 = (
    ("tv_episodes", "channel_id", "INTEGER"),
    ("tv_episodes", "channel_kind", "TEXT"),
    ("tv_episodes", "availability_scope", "TEXT"),      # uk | other_local | global | unknown (streaming only)
    ("tv_episodes", "broadcaster_id", "TEXT"),
    ("tv_programmes", "source_updated", "INTEGER"),     # TVmaze 'updated' epoch, used for modification comparisons
    ("tv_programmes", "official_site", "TEXT"),
    ("tv_programmes", "imdb_id", "TEXT"),
    ("tv_programmes", "thetvdb_id", "INTEGER"),
    ("tv_programmes", "tvrage_id", "INTEGER"),
    ("tv_programmes", "show_type", "TEXT"),
    ("tv_programmes", "ended", "TEXT"),
    ("tv_programmes", "image_medium", "TEXT"),
    ("tv_programmes", "detail_fetched_at", "TEXT"),
    ("tv_programmes", "channel_id", "INTEGER"),
    ("tv_programmes", "channel_kind", "TEXT"),
)


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}  # nosec B608 - table names are constants in this module


def _v1(db: sqlite3.Connection) -> None:
    """Base schema: created by store.SCHEMA. Recorded so the history is complete."""


def _v2(db: sqlite3.Connection) -> None:
    for statement in TABLES_V2.split(";"):      # executescript() would COMMIT mid-migration and defeat the transaction
        if statement.strip():
            db.execute(statement)


def _v3(db: sqlite3.Connection) -> None:
    for table, column, definition in COLUMNS_V3:
        if column not in _columns(db, table):
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")  # nosec B608 - constants
    db.execute("CREATE INDEX IF NOT EXISTS ix_tv_episodes_scope ON tv_episodes (schedule_kind, availability_scope)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_tv_episodes_bc ON tv_episodes (broadcaster_id)")


MIGRATIONS = ((1, "base_schema", _v1), (2, "catalogue_tables", _v2), (3, "schedule_scope_and_show_columns", _v3))


def applied(db: sqlite3.Connection) -> list[dict]:
    db.execute("CREATE TABLE IF NOT EXISTS tv_schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
    return [dict(zip(("version", "name", "applied_at"), r, strict=True))
            for r in db.execute("SELECT version, name, applied_at FROM tv_schema_migrations ORDER BY version")]


def migrate(db: sqlite3.Connection) -> list[int]:
    """Apply pending migrations in order. Each is atomic; a failure leaves earlier ones in place and raises."""
    done = {m["version"] for m in applied(db)}
    ran: list[int] = []
    for version, name, fn in MIGRATIONS:
        if version in done:
            continue
        try:
            db.execute("BEGIN")
            fn(db)
            db.execute("INSERT INTO tv_schema_migrations VALUES (?,?,?)", (version, name, iso(utcnow())))
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        ran.append(version)
    return ran
