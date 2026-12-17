"""SQLite persistence for TV programmes, episodes, ingestion runs and upstream request stats.

Deduplication is structural: programme_id and episode_id are primary keys and writes are
upserts, so re-ingesting the same data never creates duplicates. Timestamps are stored in UTC;
broadcast_date/broadcast_time are stored pre-converted to the display timezone for querying.
"""
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .timeutil import iso, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS tv_programmes (
    programme_id INTEGER PRIMARY KEY, name TEXT NOT NULL, network TEXT, streaming_platform TEXT,
    country TEXT, genres TEXT NOT NULL DEFAULT '', language TEXT, runtime INTEGER, rating REAL,
    status TEXT, description TEXT, image TEXT, source_url TEXT, premiered TEXT,
    ingested_at TEXT NOT NULL, last_updated TEXT);
CREATE TABLE IF NOT EXISTS tv_episodes (
    episode_id INTEGER PRIMARY KEY, programme_id INTEGER NOT NULL, title TEXT, season INTEGER,
    number INTEGER, network TEXT, streaming_platform TEXT, country TEXT, schedule_kind TEXT NOT NULL,
    airstamp TEXT, broadcast_date TEXT, broadcast_time TEXT, runtime INTEGER, description TEXT,
    image TEXT, source_url TEXT, ingested_at TEXT NOT NULL, last_updated TEXT);
CREATE INDEX IF NOT EXISTS ix_tv_episodes_date ON tv_episodes (broadcast_date, broadcast_time);
CREATE INDEX IF NOT EXISTS ix_tv_episodes_prog ON tv_episodes (programme_id);
CREATE TABLE IF NOT EXISTS tv_ingestion_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT,
    trigger TEXT, status TEXT NOT NULL, mode TEXT, programmes INTEGER DEFAULT 0, episodes INTEGER DEFAULT 0,
    rejected INTEGER DEFAULT 0, duplicates INTEGER DEFAULT 0, error TEXT, served_from_cache INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS tv_api_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, endpoint TEXT, status INTEGER,
    latency_ms REAL, ok INTEGER NOT NULL, error TEXT);
CREATE TABLE IF NOT EXISTS tv_meta (key TEXT PRIMARY KEY, value TEXT);
"""

PROGRAMME_COLS = ["programme_id", "name", "network", "streaming_platform", "country", "genres", "language",
                  "runtime", "rating", "status", "description", "image", "source_url", "premiered",
                  "ingested_at", "last_updated"]
EPISODE_COLS = ["episode_id", "programme_id", "title", "season", "number", "network", "streaming_platform",
                "country", "schedule_kind", "airstamp", "broadcast_date", "broadcast_time", "runtime",
                "description", "image", "source_url", "ingested_at", "last_updated"]


def genres_text(genres: list[str]) -> str:
    return "|" + "|".join(genres) + "|" if genres else ""


def genres_list(text: str | None) -> list[str]:
    return [g for g in (text or "").split("|") if g]


class Store:
    def __init__(self, path: str):
        self.path = path
        self._ready = False

    @contextmanager
    def conn(self):
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            if not self._ready:
                db.executescript(SCHEMA)
                self._ready = True
            yield db

    # -- writes -------------------------------------------------------------------------
    def upsert_programmes(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        placeholders = ",".join("?" * len(PROGRAMME_COLS))
        # Newer non-null values win; existing values are kept when the new payload lacks them.
        updates = ",".join(f"{c}=COALESCE(excluded.{c}, tv_programmes.{c})" for c in PROGRAMME_COLS[1:])
        with self.conn() as db, db:
            db.executemany(
                f"INSERT INTO tv_programmes ({','.join(PROGRAMME_COLS)}) VALUES ({placeholders}) "  # nosec B608 - identifiers are constants/whitelisted; values are bound
                f"ON CONFLICT(programme_id) DO UPDATE SET {updates}",
                [tuple(r.get(c) for c in PROGRAMME_COLS) for r in rows])
        return len(rows)

    def upsert_episodes(self, rows: list[dict]) -> int:
        if not rows:
            return 0
        placeholders = ",".join("?" * len(EPISODE_COLS))
        updates = ",".join(f"{c}=COALESCE(excluded.{c}, tv_episodes.{c})" for c in EPISODE_COLS[1:])
        with self.conn() as db, db:
            db.executemany(
                f"INSERT INTO tv_episodes ({','.join(EPISODE_COLS)}) VALUES ({placeholders}) "  # nosec B608 - identifiers are constants/whitelisted; values are bound
                f"ON CONFLICT(episode_id) DO UPDATE SET {updates}",
                [tuple(r.get(c) for c in EPISODE_COLS) for r in rows])
        return len(rows)

    def start_run(self, trigger: str, mode: str) -> int:
        with self.conn() as db, db:
            return db.execute("INSERT INTO tv_ingestion_runs (started_at, trigger, status, mode) VALUES (?,?,?,?)",
                              (iso(utcnow()), trigger, "running", mode)).lastrowid

    def finish_run(self, run_id: int, status: str, **fields) -> None:
        cols = {"programmes", "episodes", "rejected", "duplicates", "error", "served_from_cache"}
        data = {k: v for k, v in fields.items() if k in cols}
        sets = ",".join(f"{k}=?" for k in data)
        with self.conn() as db, db:
            db.execute(f"UPDATE tv_ingestion_runs SET finished_at=?, status=?{',' if sets else ''}{sets} "  # nosec B608 - identifiers are constants/whitelisted; values are bound
                       "WHERE run_id=?", (iso(utcnow()), status, *data.values(), run_id))

    def record_request(self, record: dict) -> None:
        try:
            with self.conn() as db, db:
                db.execute("INSERT INTO tv_api_requests (ts, endpoint, status, latency_ms, ok, error) "
                           "VALUES (?,?,?,?,?,?)",
                           (iso(utcnow()), record["endpoint"], record["status"], record["latency_ms"],
                            int(record["ok"]), record["error"]))
                db.execute("DELETE FROM tv_api_requests WHERE id <= "
                           "(SELECT MAX(id) FROM tv_api_requests) - 2000")
        except sqlite3.Error:
            pass  # monitoring must never break ingestion

    def set_meta(self, key: str, value) -> None:
        with self.conn() as db, db:
            db.execute("INSERT INTO tv_meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, json.dumps(value)))

    def get_meta(self, key: str, default=None):
        with self.conn() as db:
            row = db.execute("SELECT value FROM tv_meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    # -- reads --------------------------------------------------------------------------
    def counts(self) -> dict:
        with self.conn() as db:
            return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # nosec B608 - identifiers are constants/whitelisted; values are bound
                    for t in ("tv_programmes", "tv_episodes")}

    def last_success(self) -> dict | None:
        with self.conn() as db:
            row = db.execute("SELECT * FROM tv_ingestion_runs WHERE status='success' "
                             "ORDER BY run_id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def runs(self, limit: int = 20) -> list[dict]:
        with self.conn() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM tv_ingestion_runs ORDER BY run_id DESC LIMIT ?", (limit,))]

    def run_stats(self, last: int = 50) -> dict:
        runs = self.runs(last)
        done = [r for r in runs if r["status"] in ("success", "failed", "partial")]
        ok = [r for r in done if r["status"] == "success"]
        return {"runs": len(done), "succeeded": len(ok),
                "success_rate": round(100 * len(ok) / len(done), 1) if done else None}

    def request_stats(self, window: int = 500) -> dict:
        with self.conn() as db:
            rows = db.execute("SELECT ok, latency_ms, ts FROM tv_api_requests ORDER BY id DESC LIMIT ?",
                              (window,)).fetchall()
        if not rows:
            return {"requests": 0, "failed": 0, "availability": None, "avg_latency_ms": None,
                    "p95_latency_ms": None, "last_request_at": None}
        lat = sorted(r["latency_ms"] for r in rows if r["latency_ms"] is not None)
        failed = sum(1 for r in rows if not r["ok"])
        return {"requests": len(rows), "failed": failed,
                "availability": round(100 * (len(rows) - failed) / len(rows), 1),
                "avg_latency_ms": round(sum(lat) / len(lat), 1) if lat else None,
                "p95_latency_ms": lat[min(len(lat) - 1, int(len(lat) * 0.95))] if lat else None,
                "last_request_at": rows[0]["ts"]}

    def recent_requests(self, limit: int = 25) -> list[dict]:
        with self.conn() as db:
            return [dict(r) for r in db.execute(
                "SELECT ts, endpoint, status, latency_ms, ok, error FROM tv_api_requests "
                "ORDER BY id DESC LIMIT ?", (limit,))]

    @staticmethod
    def _episode_filters(kind, channel, date_from, date_to, q, genre):
        where, params = [], []
        if kind:
            where.append("e.schedule_kind=?")
            params.append(kind)
        if channel:
            where.append("COALESCE(e.network, e.streaming_platform)=?")
            params.append(channel)
        if date_from:
            where.append("e.broadcast_date>=?")
            params.append(date_from)
        if date_to:
            where.append("e.broadcast_date<=?")
            params.append(date_to)
        if q:
            where.append("(p.name LIKE ? ESCAPE '\\' OR e.title LIKE ? ESCAPE '\\')")
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            params += [like, like]
        if genre:
            where.append("p.genres LIKE ?")
            params.append(f"%|{genre}|%")
        return (" WHERE " + " AND ".join(where)) if where else "", params

    def schedule(self, *, kind=None, channel=None, date_from=None, date_to=None, q=None, genre=None,
                 limit=50, offset=0) -> tuple[list[dict], int]:
        where, params = self._episode_filters(kind, channel, date_from, date_to, q, genre)
        base = "FROM tv_episodes e LEFT JOIN tv_programmes p ON p.programme_id=e.programme_id" + where
        with self.conn() as db:
            total = db.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
            rows = db.execute(
                "SELECT e.*, p.name AS programme_name, p.genres AS genres, p.language AS language, "
                "p.rating AS rating, p.status AS programme_status, "
                "COALESCE(e.image, p.image) AS programme_image "
                f"{base} ORDER BY e.airstamp, e.network, e.episode_id LIMIT ? OFFSET ?",
                (*params, limit, offset)).fetchall()
        return [dict(r) for r in rows], total

    def programmes(self, *, q=None, genre=None, network=None, status=None, sort="name",
                   limit=24, offset=0) -> tuple[list[dict], int]:
        where, params = [], []
        if q:
            where.append("name LIKE ? ESCAPE '\\'")
            params.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if genre:
            where.append("genres LIKE ?")
            params.append(f"%|{genre}|%")
        if network:
            where.append("COALESCE(network, streaming_platform)=?")
            params.append(network)
        if status:
            where.append("status=?")
            params.append(status)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        order = {"name": "name COLLATE NOCASE", "rating": "rating IS NULL, rating DESC, name",
                 "updated": "last_updated IS NULL, last_updated DESC"}.get(sort, "name COLLATE NOCASE")
        with self.conn() as db:
            total = db.execute(f"SELECT COUNT(*) FROM tv_programmes{clause}", params).fetchone()[0]  # nosec B608 - identifiers are constants/whitelisted; values are bound
            rows = db.execute(f"SELECT * FROM tv_programmes{clause} ORDER BY {order} LIMIT ? OFFSET ?",  # nosec B608 - identifiers are constants/whitelisted; values are bound
                              (*params, limit, offset)).fetchall()
        return [dict(r) for r in rows], total

    def programme(self, programme_id: int) -> dict | None:
        with self.conn() as db:
            row = db.execute("SELECT * FROM tv_programmes WHERE programme_id=?", (programme_id,)).fetchone()
            if not row:
                return None
            eps = db.execute("SELECT * FROM tv_episodes WHERE programme_id=? ORDER BY airstamp LIMIT 100",
                             (programme_id,)).fetchall()
        return {**dict(row), "scheduled_episodes": [dict(e) for e in eps]}

    def networks(self) -> list[dict]:
        with self.conn() as db:
            rows = db.execute(
                "SELECT COALESCE(network, streaming_platform) AS name, "
                "CASE WHEN network IS NOT NULL THEN 'tv' ELSE 'streaming' END AS kind, "
                "COUNT(*) AS episodes, COUNT(DISTINCT programme_id) AS programmes "
                "FROM tv_episodes WHERE COALESCE(network, streaming_platform) IS NOT NULL "
                "GROUP BY 1, 2 ORDER BY episodes DESC, name").fetchall()
        return [dict(r) for r in rows]

    def platforms(self) -> list[dict]:
        with self.conn() as db:
            rows = db.execute(
                "SELECT streaming_platform AS name, country, COUNT(*) AS episodes, "
                "COUNT(DISTINCT programme_id) AS programmes FROM tv_episodes "
                "WHERE streaming_platform IS NOT NULL GROUP BY 1, 2 ORDER BY episodes DESC, name").fetchall()
        return [dict(r) for r in rows]

    def genre_counts(self) -> list[dict]:
        counts: dict[str, int] = {}
        with self.conn() as db:
            for (g,) in db.execute("SELECT genres FROM tv_programmes WHERE genres != ''"):
                for name in genres_list(g):
                    counts[name] = counts.get(name, 0) + 1
        return [{"genre": g, "programmes": n} for g, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def quality(self) -> dict:
        """Completeness of each captured field across programmes and episodes."""
        fields_p = ["network", "streaming_platform", "genres", "language", "runtime", "rating", "status",
                    "description", "image", "source_url"]
        with self.conn() as db:
            total = db.execute("SELECT COUNT(*) FROM tv_programmes").fetchone()[0]
            out = []
            for f in fields_p:
                present = db.execute(f"SELECT COUNT(*) FROM tv_programmes WHERE {f} IS NOT NULL AND {f} != ''"  # nosec B608 - identifiers are constants/whitelisted; values are bound
                                     ).fetchone()[0]
                out.append({"field": f, "present": present, "missing": total - present,
                            "completeness": round(100 * present / total, 1) if total else None})
            ep_total = db.execute("SELECT COUNT(*) FROM tv_episodes").fetchone()[0]
            ep_missing_time = db.execute(
                "SELECT COUNT(*) FROM tv_episodes WHERE airstamp IS NULL").fetchone()[0]
            orphans = db.execute("SELECT COUNT(*) FROM tv_episodes e LEFT JOIN tv_programmes p "
                                 "ON p.programme_id=e.programme_id WHERE p.programme_id IS NULL").fetchone()[0]
            dup_progs = db.execute("SELECT COUNT(*) FROM (SELECT name, COUNT(*) c FROM tv_programmes "
                                   "GROUP BY name, COALESCE(network, streaming_platform) HAVING c>1)").fetchone()[0]
        return {"programmes": total, "episodes": ep_total, "fields": out,
                "episodes_missing_airstamp": ep_missing_time, "orphan_episodes": orphans,
                "possible_duplicate_names": dup_progs}

    def summary(self, now_utc: str) -> dict:
        with self.conn() as db:
            one = lambda sql, *p: db.execute(sql, p).fetchone()[0]  # noqa: E731
            return {
                "programmes": one("SELECT COUNT(*) FROM tv_programmes"),
                "episodes": one("SELECT COUNT(*) FROM tv_episodes"),
                "tv_episodes": one("SELECT COUNT(*) FROM tv_episodes WHERE schedule_kind='tv'"),
                "streaming_episodes": one("SELECT COUNT(*) FROM tv_episodes WHERE schedule_kind='streaming'"),
                "networks": one("SELECT COUNT(DISTINCT network) FROM tv_episodes WHERE network IS NOT NULL"),
                "streaming_platforms": one("SELECT COUNT(DISTINCT streaming_platform) FROM tv_episodes "
                                           "WHERE streaming_platform IS NOT NULL"),
                "average_rating": db.execute("SELECT ROUND(AVG(rating),2) FROM tv_programmes "
                                             "WHERE rating IS NOT NULL").fetchone()[0],
                "rated_programmes": one("SELECT COUNT(*) FROM tv_programmes WHERE rating IS NOT NULL"),
                "upcoming_broadcasts": one("SELECT COUNT(*) FROM tv_episodes WHERE airstamp > ?", now_utc),
            }

    def by_hour(self, date_from=None, date_to=None) -> list[dict]:
        where, params = self._episode_filters(None, None, date_from, date_to, None, None)
        with self.conn() as db:
            rows = db.execute(f"SELECT substr(e.broadcast_time,1,2) AS hour, COUNT(*) AS broadcasts "  # nosec B608 - identifiers are constants/whitelisted; values are bound
                              f"FROM tv_episodes e LEFT JOIN tv_programmes p ON p.programme_id=e.programme_id"
                              f"{where} AND e.broadcast_time IS NOT NULL GROUP BY 1 ORDER BY 1"
                              if where else
                              "SELECT substr(broadcast_time,1,2) AS hour, COUNT(*) AS broadcasts FROM tv_episodes "
                              "WHERE broadcast_time IS NOT NULL GROUP BY 1 ORDER BY 1", params).fetchall()
        return [dict(r) for r in rows]
