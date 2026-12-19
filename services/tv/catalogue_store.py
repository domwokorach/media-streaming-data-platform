"""Normalisation and idempotent persistence for catalogue entities (seasons, episodes, people, credits, titles, images).

Every table has a natural primary key (TVmaze's own id, or a deterministic ``credit_key``), and every write is an upsert,
so re-fetching an entity can never create a duplicate. Rows carry ``source`` and ``fetched_at`` for provenance.
"""
import json
import logging
import sqlite3

from pydantic import ValidationError

from . import validate as v
from .models import Show
from .pipeline import plain_text, programme_row
from .timeutil import iso, utcnow

logger = logging.getLogger("tv.catalogue_store")

# table -> (primary key columns, all columns). Column names are constants, never user input.
TABLES = {
    "tv_seasons": (("season_id",), ["season_id", "programme_id", "number", "name", "episode_order", "premiere_date", "end_date",
                                    "network", "streaming_platform", "image", "summary", "source_url", "fetched_at"]),
    "tv_show_episodes": (("episode_id",), ["episode_id", "programme_id", "season", "number", "episode_type", "title", "airdate",
                                           "airtime", "airstamp", "runtime", "rating", "image", "summary", "source_url", "fetched_at"]),
    "tv_people": (("person_id",), ["person_id", "name", "country", "birthday", "deathday", "gender", "image", "source_url",
                                   "source_updated", "first_seen_at", "fetched_at"]),
    "tv_credits": (("credit_key",), ["credit_key", "credit_type", "person_id", "programme_id", "episode_id", "character_id",
                                     "character_name", "crew_role", "is_voice", "is_self", "character_image", "fetched_at"]),
    "tv_akas": (("programme_id", "name", "country_code"), ["programme_id", "name", "country_code", "fetched_at"]),
    "tv_images": (("owner_type", "owner_id", "image_id"), ["owner_type", "owner_id", "image_id", "kind", "is_main", "url_original",
                                                          "url_medium", "width", "height", "fetched_at"]),
}


def _img(obj: dict | None, key: str = "medium") -> str | None:
    return v.safe_image((obj or {}).get(key))


def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class CatalogueStore:
    def __init__(self, store):
        self.store = store

    # -- generic upsert (+ change detection) ----------------------------------------------------
    def upsert(self, table: str, rows: list[dict]) -> int:
        if not rows:
            return 0
        pk, cols = TABLES[table]
        update = ",".join(f"{c}=excluded.{c}" for c in cols if c not in pk and c != "first_seen_at")
        with self.store.conn() as db, db:
            db.executemany(
                f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "  # nosec B608 - constants
                f"ON CONFLICT({','.join(pk)}) DO UPDATE SET {update}",
                [tuple(r.get(c) for c in cols) for r in rows])
        return len(rows)

    def log_change(self, entity_type: str, entity_id: int, change: str, source_updated=None, detail: str | None = None) -> None:
        try:
            with self.store.conn() as db, db:
                db.execute("INSERT INTO tv_change_log (changed_at, entity_type, entity_id, change, source_updated, detail) VALUES (?,?,?,?,?,?)",
                           (iso(utcnow()), entity_type, entity_id, change, None if source_updated is None else str(source_updated), detail))
                db.execute("DELETE FROM tv_change_log WHERE change_id <= (SELECT MAX(change_id) FROM tv_change_log) - 5000")
        except sqlite3.Error:
            pass     # change tracking is advisory

    # -- row builders -----------------------------------------------------------------------------
    def show_rows(self, payload: dict, now: str) -> dict | None:
        try:
            show = Show.model_validate(payload)
        except ValidationError:
            return None
        row = programme_row(show, now)
        row.pop("_has_channel", None)
        row["detail_fetched_at"] = now
        return row

    def person_row(self, p: dict, now: str) -> dict | None:
        pid = _int((p or {}).get("id"))
        if pid is None or not p.get("name"):
            return None
        return {"person_id": pid, "name": p["name"], "country": (p.get("country") or {}).get("name"),
                "birthday": p.get("birthday"), "deathday": p.get("deathday"), "gender": p.get("gender"),
                "image": _img(p.get("image"), "original") or _img(p.get("image")), "source_url": p.get("url"),
                "source_updated": _int(p.get("updated")), "first_seen_at": now, "fetched_at": now}

    def episode_row(self, e: dict, programme_id: int, now: str) -> dict | None:
        eid = _int(e.get("id"))
        if eid is None:
            return None
        return {"episode_id": eid, "programme_id": programme_id, "season": _int(e.get("season")), "number": _int(e.get("number")),
                "episode_type": e.get("type"), "title": e.get("name"), "airdate": e.get("airdate") or None,
                "airtime": e.get("airtime") or None, "airstamp": e.get("airstamp"), "runtime": _int(e.get("runtime")),
                "rating": (e.get("rating") or {}).get("average"), "image": _img(e.get("image"), "original") or _img(e.get("image")),
                "summary": plain_text(e.get("summary")), "source_url": e.get("url"), "fetched_at": now}

    @staticmethod
    def credit_key(kind: str, person_id: int, programme_id, episode_id, discriminator) -> str:
        return f"{kind}:{person_id}:{programme_id or ''}:{episode_id or ''}:{discriminator or ''}"

    def _people_and_credits(self, items, kind: str, now: str, programme_id=None, episode_id=None) -> tuple[list[dict], list[dict]]:
        people, credits = {}, {}
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            p = self.person_row(item.get("person"), now)
            if not p:
                continue
            people[p["person_id"]] = p
            ch = item.get("character") or {}
            role = item.get("type")
            key = self.credit_key(kind, p["person_id"], programme_id, episode_id, ch.get("id") or role or ch.get("name"))
            credits[key] = {"credit_key": key, "credit_type": kind, "person_id": p["person_id"], "programme_id": programme_id,
                            "episode_id": episode_id, "character_id": _int(ch.get("id")), "character_name": ch.get("name"),
                            "crew_role": role, "is_voice": int(bool(item.get("voice"))), "is_self": int(bool(item.get("self"))),
                            "character_image": _img(ch.get("image")), "fetched_at": now}
        return list(people.values()), list(credits.values())

    # -- persist hooks (called by Catalogue after a fresh upstream answer) --------------------------
    def persist_show(self, ident, payload, query) -> None:
        now = iso(utcnow())
        row = self.show_rows(payload, now)
        if not row:
            return
        known = self._stored_updated("tv_programmes", "programme_id", row["programme_id"], "source_updated")
        self.store.upsert_programmes([row])
        if known is None:
            self.log_change("show", row["programme_id"], "inserted", row["source_updated"])
        elif row["source_updated"] and row["source_updated"] != known:
            self.log_change("show", row["programme_id"], "updated", row["source_updated"])
        emb = payload.get("_embedded") or {}
        if isinstance(emb.get("seasons"), list):
            self.persist_show_seasons(row["programme_id"], emb["seasons"], {})
        if isinstance(emb.get("episodes"), list):
            self.persist_show_episodes(row["programme_id"], emb["episodes"], {})
        if isinstance(emb.get("cast"), list):
            self.persist_show_cast(row["programme_id"], emb["cast"], {})
        if isinstance(emb.get("crew"), list):
            self.persist_show_crew(row["programme_id"], emb["crew"], {})
        if isinstance(emb.get("akas"), list):
            self.persist_show_akas(row["programme_id"], emb["akas"], {})
        if isinstance(emb.get("images"), list):
            self.persist_show_images(row["programme_id"], emb["images"], {})

    def persist_show_seasons(self, ident, payload, query) -> None:
        now = iso(utcnow())
        rows = []
        for s in payload if isinstance(payload, list) else []:
            sid = _int(s.get("id"))
            if sid is None:
                continue
            rows.append({"season_id": sid, "programme_id": ident, "number": _int(s.get("number")), "name": s.get("name") or None,
                         "episode_order": _int(s.get("episodeOrder")), "premiere_date": s.get("premiereDate"),
                         "end_date": s.get("endDate"), "network": (s.get("network") or {}).get("name"),
                         "streaming_platform": (s.get("webChannel") or {}).get("name"),
                         "image": _img(s.get("image"), "original") or _img(s.get("image")), "summary": plain_text(s.get("summary")),
                         "source_url": s.get("url"), "fetched_at": now})
        self.upsert("tv_seasons", rows)

    def persist_show_episodes(self, ident, payload, query) -> None:
        now = iso(utcnow())
        rows = [r for e in payload if isinstance(e, dict) and (r := self.episode_row(e, ident, now))]
        self.upsert("tv_show_episodes", rows)

    def persist_show_cast(self, ident, payload, query) -> None:
        now = iso(utcnow())
        people, credits = self._people_and_credits(payload, "cast", now, programme_id=ident)
        self.upsert("tv_people", people)
        self.upsert("tv_credits", credits)

    def persist_show_crew(self, ident, payload, query) -> None:
        now = iso(utcnow())
        people, credits = self._people_and_credits(payload, "crew", now, programme_id=ident)
        self.upsert("tv_people", people)
        self.upsert("tv_credits", credits)

    def persist_show_akas(self, ident, payload, query) -> None:
        now = iso(utcnow())
        rows = [{"programme_id": ident, "name": a["name"], "country_code": (a.get("country") or {}).get("code") or "",
                 "fetched_at": now} for a in payload if isinstance(a, dict) and a.get("name")]
        self.upsert("tv_akas", rows)

    def persist_show_images(self, ident, payload, query) -> None:
        now = iso(utcnow())
        rows = []
        for i in payload if isinstance(payload, list) else []:
            iid = _int(i.get("id"))
            res = i.get("resolutions") or {}
            if iid is None:
                continue
            rows.append({"owner_type": "show", "owner_id": ident, "image_id": iid, "kind": i.get("type"), "is_main": int(bool(i.get("main"))),
                         "url_original": v.safe_image((res.get("original") or {}).get("url")),
                         "url_medium": v.safe_image((res.get("medium") or {}).get("url")),
                         "width": _int((res.get("original") or {}).get("width")), "height": _int((res.get("original") or {}).get("height")),
                         "fetched_at": now})
        self.upsert("tv_images", rows)

    def persist_episode(self, ident, payload, query) -> None:
        now = iso(utcnow())
        emb = payload.get("_embedded") or {}
        show_id = href_show_id(payload) or (emb.get("show") or {}).get("id")
        if show_id is None:
            return
        if isinstance(emb.get("show"), dict) and (row := self.show_rows(emb["show"], now)):
            self.store.upsert_programmes([row])
        if (row := self.episode_row(payload, show_id, now)):
            self.upsert("tv_show_episodes", [row])
        if isinstance(emb.get("guestcast"), list):
            self.persist_guestcast(ident, emb["guestcast"], {})
        if isinstance(emb.get("guestcrew"), list):
            self.persist_guestcrew(ident, emb["guestcrew"], {})

    def persist_episodebynumber(self, ident, payload, query) -> None:
        if isinstance(payload, dict):
            now = iso(utcnow())
            if (row := self.episode_row(payload, ident, now)):
                self.upsert("tv_show_episodes", [row])

    def persist_guestcast(self, ident, payload, query) -> None:
        now = iso(utcnow())
        people, credits = self._people_and_credits(payload, "guestcast", now, episode_id=ident)
        self.upsert("tv_people", people)
        self.upsert("tv_credits", credits)

    def persist_guestcrew(self, ident, payload, query) -> None:
        now = iso(utcnow())
        people, credits = self._people_and_credits(payload, "guestcrew", now, episode_id=ident)
        self.upsert("tv_people", people)
        self.upsert("tv_credits", credits)

    def persist_person(self, ident, payload, query) -> None:
        now = iso(utcnow())
        row = self.person_row(payload, now)
        if not row:
            return
        known = self._stored_updated("tv_people", "person_id", row["person_id"], "source_updated")
        self.upsert("tv_people", [row])
        if known is None:
            self.log_change("person", row["person_id"], "inserted", row["source_updated"])
        elif row["source_updated"] and row["source_updated"] != known:
            self.log_change("person", row["person_id"], "updated", row["source_updated"])
        emb = payload.get("_embedded") or {}
        if isinstance(emb.get("castcredits"), list):
            self.persist_castcredits(ident, emb["castcredits"], {})
        if isinstance(emb.get("crewcredits"), list):
            self.persist_crewcredits(ident, emb["crewcredits"], {})
        if isinstance(emb.get("guestcastcredits"), list):
            self.persist_guestcastcredits(ident, emb["guestcastcredits"], {})

    def _person_credits(self, person_id: int, items, kind: str) -> list[dict]:
        now = iso(utcnow())
        rows = {}
        for c in items if isinstance(items, list) else []:
            if not isinstance(c, dict):
                continue
            links = c.get("_links") or {}
            prog = v.href_id(links.get("show"), "shows")
            ep = v.href_id(links.get("episode"), "episodes")
            char = v.href_id(links.get("character"), "characters")
            role = c.get("type")
            key = self.credit_key(kind, person_id, prog, ep, char or role)
            rows[key] = {"credit_key": key, "credit_type": kind, "person_id": person_id, "programme_id": prog, "episode_id": ep,
                         "character_id": char, "character_name": (links.get("character") or {}).get("name"),
                         "crew_role": role, "is_voice": int(bool(c.get("voice"))), "is_self": int(bool(c.get("self"))),
                         "character_image": None, "fetched_at": now}
            if prog is None and ep is None:
                rows.pop(key)
        return list(rows.values())

    def persist_castcredits(self, ident, payload, query) -> None:
        self.upsert("tv_credits", self._person_credits(ident, payload, "cast"))

    def persist_crewcredits(self, ident, payload, query) -> None:
        self.upsert("tv_credits", self._person_credits(ident, payload, "crew"))

    def persist_guestcastcredits(self, ident, payload, query) -> None:
        self.upsert("tv_credits", self._person_credits(ident, payload, "guestcast"))

    def persist_show_index(self, ident, payload, query) -> None:
        now = iso(utcnow())
        rows = [r for s in payload if isinstance(s, dict) and (r := self.show_rows(s, now))]
        self.store.upsert_programmes(rows)

    def persist_people_index(self, ident, payload, query) -> None:
        now = iso(utcnow())
        self.upsert("tv_people", [r for p in payload if isinstance(p, dict) and (r := self.person_row(p, now))])

    def persist_search_shows(self, ident, payload, query) -> None:
        now = iso(utcnow())
        rows = [r for h in payload if isinstance(h, dict) and (r := self.show_rows(h.get("show") or {}, now))]
        for r in rows:
            r["detail_fetched_at"] = None      # a search hit is a summary, not a detail fetch
        self.store.upsert_programmes(rows)

    def persist_search_people(self, ident, payload, query) -> None:
        now = iso(utcnow())
        self.upsert("tv_people", [r for h in payload if isinstance(h, dict) and (r := self.person_row(h.get("person"), now))])

    # -- reads (local store) ----------------------------------------------------------------------
    def _stored_updated(self, table: str, pk_col: str, pk, col: str):
        with self.store.conn() as db:
            row = db.execute(f"SELECT {col} FROM {table} WHERE {pk_col}=?", (pk,)).fetchone()  # nosec B608 - constants
        return row[0] if row else None

    def known_updated(self, resource: str) -> dict[int, int | None]:
        table, pk = ("tv_programmes", "programme_id") if resource == "shows" else ("tv_people", "person_id")
        with self.store.conn() as db:
            return {r[0]: r[1] for r in db.execute(f"SELECT {pk}, source_updated FROM {table}")}  # nosec B608 - constants

    def people(self, q: str | None = None, limit: int = 24, offset: int = 0) -> tuple[list[dict], int]:
        where, params = "", []
        if q:
            where = " WHERE p.name LIKE ? ESCAPE '\\'"
            params.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        with self.store.conn() as db:
            total = db.execute(f"SELECT COUNT(*) FROM tv_people p{where}", params).fetchone()[0]  # nosec B608 - constants
            rows = db.execute(
                "SELECT p.*, (SELECT COUNT(DISTINCT programme_id) FROM tv_credits c WHERE c.person_id=p.person_id "
                "AND c.programme_id IS NOT NULL) AS programmes FROM tv_people p" + where +  # nosec B608 - constants
                " ORDER BY p.name COLLATE NOCASE LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()
        return [dict(r) for r in rows], total

    def person_credits(self, person_id: int) -> list[dict]:
        with self.store.conn() as db:
            rows = db.execute(
                "SELECT c.*, p.name AS programme_name, p.image AS programme_image FROM tv_credits c "
                "LEFT JOIN tv_programmes p ON p.programme_id=c.programme_id WHERE c.person_id=? "
                "ORDER BY c.credit_type, p.name COLLATE NOCASE", (person_id,)).fetchall()
        return [dict(r) for r in rows]

    def counts(self) -> dict:
        tables = ("tv_programmes", "tv_episodes", "tv_show_episodes", "tv_seasons", "tv_people", "tv_credits", "tv_akas",
                  "tv_images", "tv_channels", "tv_schedule_coverage", "tv_change_log", "tv_sync_log")
        with self.store.conn() as db:
            return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}  # nosec B608 - constants

    # -- sync state ---------------------------------------------------------------------------------
    def get_state(self, resource: str, scope: str = "") -> dict:
        with self.store.conn() as db:
            row = db.execute("SELECT * FROM tv_sync_state WHERE resource=? AND scope=?", (resource, scope)).fetchone()
        if not row:
            return {"resource": resource, "scope": scope, "cursor": None, "status": "idle", "details": {}}
        d = dict(row)
        d["cursor"] = json.loads(d["cursor"]) if d["cursor"] else None
        d["details"] = json.loads(d["details"]) if d["details"] else {}
        return d

    def set_state(self, resource: str, scope: str, cursor, status: str, details: dict | None = None) -> None:
        with self.store.conn() as db, db:
            db.execute("INSERT INTO tv_sync_state (resource, scope, cursor, status, updated_at, details) VALUES (?,?,?,?,?,?) "
                       "ON CONFLICT(resource, scope) DO UPDATE SET cursor=excluded.cursor, status=excluded.status, "
                       "updated_at=excluded.updated_at, details=excluded.details",
                       (resource, scope, json.dumps(cursor), status, iso(utcnow()), json.dumps(details or {})))

    def start_sync(self, resource: str, mode: str) -> int:
        with self.store.conn() as db, db:
            return db.execute("INSERT INTO tv_sync_log (started_at, resource, mode, status) VALUES (?,?,?,'running')",
                              (iso(utcnow()), resource, mode)).lastrowid

    def finish_sync(self, log_id: int, status: str, **counts) -> None:
        cols = {"examined", "refreshed", "skipped", "unchanged", "errors", "detail"}
        data = {k: val for k, val in counts.items() if k in cols}
        sets = "".join(f",{k}=?" for k in data)
        with self.store.conn() as db, db:
            db.execute(f"UPDATE tv_sync_log SET finished_at=?, status=?{sets} WHERE log_id=?",  # nosec B608 - constants
                       (iso(utcnow()), status, *data.values(), log_id))

    def sync_logs(self, limit: int = 20) -> list[dict]:
        with self.store.conn() as db:
            return [dict(r) for r in db.execute("SELECT * FROM tv_sync_log ORDER BY log_id DESC LIMIT ?", (limit,))]

    def changes(self, limit: int = 50) -> list[dict]:
        with self.store.conn() as db:
            return [dict(r) for r in db.execute("SELECT * FROM tv_change_log ORDER BY change_id DESC LIMIT ?", (limit,))]


def href_show_id(episode_payload: dict) -> int | None:
    return v.href_id((episode_payload.get("_links") or {}).get("show"), "shows")
