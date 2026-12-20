"""Storage and queries for audience observations, ONS population and streaming rankings.

Audience rows are only ever written by explicit adapters (BARB import, YouTube, ...) and always carry
source, measurement type and classification. Nothing in this module estimates or synthesises values.
"""
import re

from .periods import Range
from .store import Store
from .timeutil import iso, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS audience_observations (
    obs_date TEXT NOT NULL, period_type TEXT NOT NULL, channel TEXT NOT NULL DEFAULT '', programme TEXT NOT NULL DEFAULT '',
    region TEXT NOT NULL DEFAULT '', age_group TEXT NOT NULL DEFAULT '', measure TEXT NOT NULL, value REAL NOT NULL,
    unit TEXT, source TEXT NOT NULL, measurement_type TEXT, classification TEXT NOT NULL, imported_at TEXT NOT NULL,
    PRIMARY KEY (obs_date, period_type, channel, programme, region, age_group, measure, source));
CREATE TABLE IF NOT EXISTS population (
    geography_code TEXT NOT NULL, geography TEXT NOT NULL, age_group TEXT NOT NULL, year INTEGER NOT NULL,
    value INTEGER NOT NULL, source TEXT NOT NULL, dataset TEXT, edition TEXT, fetched_at TEXT NOT NULL,
    PRIMARY KEY (geography_code, age_group, year));
CREATE TABLE IF NOT EXISTS streaming_rankings (
    week TEXT NOT NULL, country TEXT NOT NULL, category TEXT NOT NULL, rank INTEGER NOT NULL, title TEXT NOT NULL,
    season_title TEXT, weeks_in_top10 INTEGER, source TEXT NOT NULL, ingested_at TEXT NOT NULL,
    PRIMARY KEY (week, country, category, rank, source));
"""
SCHEMA += """
CREATE TABLE IF NOT EXISTS provider_status (
    provider_id TEXT PRIMARY KEY, state TEXT NOT NULL, message TEXT NOT NULL DEFAULT '',
    last_attempt_at TEXT, last_success_at TEXT, last_error TEXT, published_at TEXT, details TEXT);
CREATE TABLE IF NOT EXISTS youtube_channels (
    key TEXT PRIMARY KEY, handle TEXT NOT NULL, channel_id TEXT, title TEXT, country TEXT, uploads_playlist TEXT,
    verified INTEGER NOT NULL DEFAULT 0, note TEXT, resolved_at TEXT, last_discovery_at TEXT, last_search_at TEXT);
CREATE TABLE IF NOT EXISTS youtube_streams (
    video_id TEXT PRIMARY KEY, channel_key TEXT NOT NULL, title TEXT, state TEXT NOT NULL, viewers INTEGER,
    started_at TEXT, scheduled_at TEXT, discovered_at TEXT NOT NULL, polled_at TEXT);
CREATE TABLE IF NOT EXISTS youtube_live_samples (
    sampled_at TEXT NOT NULL, channel_key TEXT NOT NULL, video_id TEXT NOT NULL, viewers INTEGER, title TEXT,
    PRIMARY KEY (sampled_at, video_id));
CREATE TABLE IF NOT EXISTS youtube_live_daily (
    day TEXT NOT NULL, channel_key TEXT NOT NULL, peak_total INTEGER NOT NULL, sum_total INTEGER NOT NULL,
    samples INTEGER NOT NULL, peak_at TEXT, PRIMARY KEY (day, channel_key));
CREATE TABLE IF NOT EXISTS youtube_quota (day TEXT PRIMARY KEY, units INTEGER NOT NULL);
"""
AGE_BANDS = ["4-15", "16-24", "25-34", "35-44", "45-54", "55-64", "65+"]
MEASURES = {"average_audience", "viewing_hours", "reach", "impressions", "video_views", "concurrent_viewers"}
PERIODS = {"day", "week", "month", "quarter", "year"}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


class Ext:
    """Thin helper bound to a Store (shares its connection handling)."""

    def __init__(self, store: Store):
        self.store = store
        self._ready = False

    def _conn(self):
        cm = self.store.conn()
        db = cm.__enter__()
        if not self._ready:
            db.executescript(SCHEMA)
            self._migrate(db)
            self._ready = True
        return cm, db

    @staticmethod
    def _migrate(db) -> None:
        """Additive column migrations for tables created by earlier versions (never drops or rewrites data)."""
        have = {r[1] for r in db.execute("PRAGMA table_info(youtube_streams)")}
        for col, typ in (("thumbnail_url", "TEXT"), ("view_count", "INTEGER")):
            if col not in have:
                db.execute(f"ALTER TABLE youtube_streams ADD COLUMN {col} {typ}")  # nosec B608 - fixed column names

    def _ensure_barb(self) -> None:
        from . import barb_weekly
        cm, db = self._conn()
        try:
            db.executescript(barb_weekly.SCHEMA)
        finally:
            cm.__exit__(None, None, None)

    def _run(self, sql: str, params=(), many=False, write=False):
        cm, db = self._conn()
        try:
            if many:
                db.executemany(sql, params)
            else:
                cur = db.execute(sql, params)
                if not write:
                    return [dict(r) for r in cur.fetchall()]
            if write:
                db.commit()
            return None
        finally:
            cm.__exit__(None, None, None)

    # -- audience ------------------------------------------------------------------------
    def upsert_observations(self, rows: list[dict]) -> int:
        now = iso(utcnow())
        for r in rows:
            if r["measure"] not in MEASURES or r["period_type"] not in PERIODS:
                raise ValueError(f"invalid measure/period: {r['measure']}/{r['period_type']}")
            for k in ("source", "classification"):
                if not r.get(k):
                    raise ValueError(f"observation missing {k}")
        cols = ["obs_date", "period_type", "channel", "programme", "region", "age_group", "measure", "value",
                "unit", "source", "measurement_type", "classification", "imported_at"]
        defaults = {"channel": "", "programme": "", "region": "", "age_group": "", "unit": None,
                    "measurement_type": None}
        self._run(f"INSERT OR REPLACE INTO audience_observations ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",  # nosec B608
                  [tuple({**defaults, **r, "imported_at": now}[c] for c in cols) for r in rows], many=True, write=True)
        return len(rows)

    def observations(self, rng: Range, *, measure=None, channel=None, region=None, age_group=None,
                     period_type=None) -> list[dict]:
        where, params = ["obs_date>=?", "obs_date<=?"], [rng.start.isoformat(), rng.end.isoformat()]
        for col, val in (("measure", measure), ("channel", channel), ("region", region),
                         ("age_group", age_group), ("period_type", period_type)):
            if val:
                where.append(f"{col}=?")
                params.append(val)
        return self._run("SELECT * FROM audience_observations WHERE " + " AND ".join(where) + " ORDER BY obs_date",  # nosec B608
                         params)

    def observation_sources(self) -> list[dict]:
        return self._run("SELECT source, classification, measurement_type, COUNT(*) AS rows, MAX(imported_at) AS "
                         "updated_at, MIN(obs_date) AS first_date, MAX(obs_date) AS last_date "
                         "FROM audience_observations GROUP BY 1,2,3")

    # -- population ----------------------------------------------------------------------
    def replace_population(self, rows: list[dict]) -> int:
        cols = ["geography_code", "geography", "age_group", "year", "value", "source", "dataset", "edition", "fetched_at"]
        self._run(f"INSERT OR REPLACE INTO population ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",  # nosec B608
                  [tuple(r[c] for c in cols) for r in rows], many=True, write=True)
        return len(rows)

    def population(self, region_code: str | None = None) -> list[dict]:
        sql = "SELECT * FROM population"
        if region_code:
            return self._run(sql + " WHERE geography_code=? ORDER BY age_group", (region_code,))
        return self._run(sql + " ORDER BY geography_code, age_group")

    def channel_names(self) -> list[str]:
        """Every channel / platform name ever stored (independent of any date window), for broadcaster matching."""
        rows = self._run("SELECT network AS n FROM tv_episodes WHERE network IS NOT NULL UNION "
                         "SELECT streaming_platform FROM tv_episodes WHERE streaming_platform IS NOT NULL UNION "
                         "SELECT network FROM tv_programmes WHERE network IS NOT NULL UNION "
                         "SELECT streaming_platform FROM tv_programmes WHERE streaming_platform IS NOT NULL")
        return sorted({r["n"] for r in rows if r["n"]})

    # -- rankings ------------------------------------------------------------------------
    def replace_rankings(self, rows: list[dict]) -> int:
        cols = ["week", "country", "category", "rank", "title", "season_title", "weeks_in_top10", "source", "ingested_at"]
        self._run(f"INSERT OR REPLACE INTO streaming_rankings ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",  # nosec B608
                  [tuple(r[c] for c in cols) for r in rows], many=True, write=True)
        return len(rows)

    def rankings(self, source: str | None = None, weeks: int = 1) -> list[dict]:
        cond, params = ("WHERE source=?", [source]) if source else ("", [])
        sql = (f"SELECT * FROM streaming_rankings WHERE week IN (SELECT DISTINCT week FROM streaming_rankings {cond} "  # nosec B608
               "ORDER BY week DESC LIMIT ?)" + (" AND source=?" if source else "") + " ORDER BY week DESC, category, rank")
        return self._run(sql, [*params, weeks, *params])

    # -- schedule aggregations (real TVmaze data) -------------------------------------------
    def _cond(self, rng: Range, channel_name: str | None = None, kind: str | None = None):
        where, params = ["e.broadcast_date>=?", "e.broadcast_date<=?"], [rng.start.isoformat(), rng.end.isoformat()]
        if channel_name:
            where.append("COALESCE(e.network, e.streaming_platform)=?")
            params.append(channel_name)
        if kind:
            where.append("e.schedule_kind=?")
            params.append(kind)
        return " AND ".join(where), params

    def daily_schedule(self, rng: Range, channel_name=None, kind=None) -> list[dict]:
        w, p = self._cond(rng, channel_name, kind)
        return self._run("SELECT e.broadcast_date AS date, COUNT(*) AS broadcasts, COUNT(DISTINCT e.programme_id) AS "  # nosec B608
                         "programmes, COALESCE(SUM(e.runtime),0) AS minutes FROM tv_episodes e WHERE " + w +
                         " GROUP BY 1 ORDER BY 1", p)

    def daily_by_channel(self, rng: Range, kind=None) -> list[dict]:
        w, p = self._cond(rng, None, kind)
        return self._run("SELECT e.broadcast_date AS date, COALESCE(e.network, e.streaming_platform) AS channel, "  # nosec B608
                         "COUNT(*) AS broadcasts FROM tv_episodes e WHERE " + w +
                         " AND COALESCE(e.network, e.streaming_platform) IS NOT NULL GROUP BY 1,2", p)

    def channel_stats(self, rng: Range, kind=None) -> list[dict]:
        w, p = self._cond(rng, None, kind)
        return self._run("SELECT COALESCE(e.network, e.streaming_platform) AS channel, "  # nosec B608
                         "MAX(e.schedule_kind) AS kind, COUNT(*) AS broadcasts, COUNT(DISTINCT e.programme_id) AS "
                         "programmes, COALESCE(SUM(e.runtime),0) AS minutes, ROUND(AVG(e.runtime),1) AS avg_runtime, "
                         "MAX(e.country) AS country, MAX(e.broadcaster_id) AS broadcaster_id, MAX(e.availability_scope) AS availability_scope "
                         "FROM tv_episodes e WHERE " + w +
                         " AND COALESCE(e.network, e.streaming_platform) IS NOT NULL GROUP BY 1 "
                         "ORDER BY broadcasts DESC, channel", p)

    def distinct_programmes(self, rng: Range, channel_names: list[str]) -> int:
        w, p = self._cond(rng)
        marks = ",".join("?" for _ in channel_names)
        return self._run("SELECT COUNT(DISTINCT e.programme_id) AS n FROM tv_episodes e WHERE " + w +  # nosec B608
                         f" AND COALESCE(e.network, e.streaming_platform) IN ({marks})", [*p, *channel_names])[0]["n"]

    def genres_for_channels(self, rng: Range, channel_names: list[str]) -> list[dict]:
        """Programme distribution by genre (distinct programmes per genre) for the given channels."""
        if not channel_names:
            return []
        w, p = self._cond(rng)
        marks = ",".join("?" for _ in channel_names)
        rows = self._run("SELECT DISTINCT p.programme_id AS pid, p.genres AS genres FROM tv_episodes e JOIN tv_programmes p "  # nosec B608
                         "ON p.programme_id=e.programme_id WHERE " + w +
                         f" AND COALESCE(e.network, e.streaming_platform) IN ({marks})", [*p, *channel_names])
        counts: dict[str, int] = {}
        for r in rows:
            for g in (r["genres"] or "").split("|"):
                if g:
                    counts[g] = counts.get(g, 0) + 1
        return [{"genre": g, "programmes": n} for g, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def upcoming_for_channels(self, channel_names: list[str], now_utc: str) -> dict:
        if not channel_names:
            return {"programmes": 0, "broadcasts": 0}
        marks = ",".join("?" for _ in channel_names)
        r = self._run("SELECT COUNT(DISTINCT e.programme_id) AS programmes, COUNT(*) AS broadcasts FROM tv_episodes e "  # nosec B608
                      f"WHERE e.airstamp > ? AND COALESCE(e.network, e.streaming_platform) IN ({marks})", [now_utc, *channel_names])[0]
        return {"programmes": r["programmes"], "broadcasts": r["broadcasts"]}

    def hour_profile(self, rng: Range, channel_name=None, kind=None) -> list[dict]:
        w, p = self._cond(rng, channel_name, kind)
        return self._run("SELECT CAST(substr(e.broadcast_time,1,2) AS INTEGER) AS hour, COUNT(*) AS broadcasts "  # nosec B608
                         "FROM tv_episodes e WHERE " + w + " AND e.broadcast_time IS NOT NULL GROUP BY 1 ORDER BY 1", p)

    def weekday_hour(self, rng: Range, kind=None) -> list[dict]:
        w, p = self._cond(rng, None, kind)
        return self._run("SELECT CAST(strftime('%w', e.broadcast_date) AS INTEGER) AS dow, "  # nosec B608
                         "CAST(substr(e.broadcast_time,1,2) AS INTEGER) AS hour, COUNT(*) AS broadcasts FROM tv_episodes e "
                         "WHERE " + w + " AND e.broadcast_time IS NOT NULL GROUP BY 1,2", p)

    def genre_counts_range(self, rng: Range) -> list[dict]:
        w, p = self._cond(rng)
        rows = self._run("SELECT p.genres AS genres FROM tv_episodes e JOIN tv_programmes p ON p.programme_id=e.programme_id "  # nosec B608
                         "WHERE " + w, p)
        counts: dict[str, int] = {}
        for r in rows:
            for g in (r["genres"] or "").split("|"):
                if g:
                    counts[g] = counts.get(g, 0) + 1
        return [{"genre": g, "broadcasts": n} for g, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def totals(self, rng: Range, kind=None) -> dict:
        w, p = self._cond(rng, None, kind)
        row = self._run("SELECT COUNT(*) AS broadcasts, COUNT(DISTINCT e.programme_id) AS programmes, "  # nosec B608
                        "COUNT(DISTINCT CASE WHEN e.schedule_kind='tv' THEN e.network END) AS tv_channels, "
                        "COUNT(DISTINCT e.streaming_platform) AS platforms, COALESCE(SUM(e.runtime),0) AS minutes, "
                        "MAX(e.ingested_at) AS updated_at FROM tv_episodes e WHERE " + w, p)[0]
        return row

    def top_programmes(self, rng: Range, limit=10) -> list[dict]:
        w, p = self._cond(rng)
        return self._run("SELECT p.programme_id, p.name, p.rating, COUNT(*) AS broadcasts FROM tv_episodes e JOIN "  # nosec B608
                         "tv_programmes p ON p.programme_id=e.programme_id WHERE " + w +
                         " GROUP BY 1,2,3 ORDER BY broadcasts DESC, p.name LIMIT ?", [*p, limit])

    def date_coverage(self) -> dict:
        r = self._run("SELECT MIN(broadcast_date) AS first, MAX(broadcast_date) AS last, COUNT(DISTINCT broadcast_date) "
                      "AS days FROM tv_episodes")[0]
        return r
