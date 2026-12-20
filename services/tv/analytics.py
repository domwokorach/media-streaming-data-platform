"""Analytics over real schedule data, imported audience measurements and ONS population.

Rules enforced here:
* Schedule metrics (broadcasts, scheduled hours, programmes, channels) come from TVmaze and are real.
* Audience metrics exist only when an audience source has supplied data, or when Demo Mode is explicitly
  requested, in which case every figure is labelled "Synthetic demonstration data".
* Unique viewers / reach are non-additive: they are never summed across days, weeks or months.
* Population reach is never computed from incompatible definitions; it is N/A unless a measured reach
  and a matching ONS population (same nation and age band) both exist.
"""
import hashlib
import logging
import time
from dataclasses import dataclass, replace
from datetime import date, timedelta

from . import periods
from .periods import Range, pct_change
from .providers import audience_reason
from .store_ext import AGE_BANDS, Ext, slug
from .timeutil import iso, utcnow

CLS_OFFICIAL = "Official audience measurement"
CLS_HIST = "Historical viewing data"
CLS_DEMO = "Synthetic demonstration data"
CLS_POP = "Official population statistics"
CLS_META = "Live API metadata"
CLS_RANK = "Streaming popularity rankings"
CLS_NA = "Unavailable data"
REAL_AUDIENCE = {CLS_OFFICIAL, CLS_HIST}
NATIONS = {"england": ("E92000001", "England"), "scotland": ("S92000003", "Scotland"),
           "wales": ("W92000004", "Wales"), "northern-ireland": ("N92000002", "Northern Ireland")}
UK = ("K02000001", "United Kingdom")
log = logging.getLogger("tv.analytics")
NO_SCHEDULE = "No schedule has been fetched for this period yet."


@dataclass(frozen=True)
class Q:
    preset: str = "last_30_days"
    start: date | None = None
    end: date | None = None
    granularity: str = "day"
    channel_id: str | None = None
    region: str | None = None
    age_group: str | None = None
    platform: str | None = None
    metric: str = "broadcasts"
    limit: int = 50
    offset: int = 0
    demo: bool = False
    compare: bool = True
    explicit: bool = True  # False when the caller did not choose a range (endpoint default applies)


def na(note: str) -> dict:
    return {"available": False, "value": None, "note": note}


class Analytics:
    def __init__(self, service):
        self.svc = service
        self.ext = Ext(service.store)
        self.tz = service.settings.timezone
        self._pcache: tuple[float, list[dict]] | None = None

    # -- meaningful "why is this N/A" messages -----------------------------------------------
    def _providers(self) -> list[dict]:
        if self._pcache and time.monotonic() - self._pcache[0] < 5:
            return self._pcache[1]
        built = self.svc.providers.build(self.svc)
        self._pcache = (time.monotonic(), built)
        return built

    def reason(self, metric_id: str) -> str:
        """Specific, truthful explanation for an unavailable metric, from the live provider states."""
        prov = {p["id"]: p for p in self._providers()}
        if metric_id == "uk_population":
            return f"ONS population: {prov['ons']['message']}"
        if metric_id == "population_reach":
            return "Needs measured reach for the same nation and age band as the ONS population; none is available (no BARB data)."
        if metric_id in ("api_availability", "ingestion_success"):
            return f"TVmaze: {prov['tvmaze']['message']}"
        if metric_id in ("tv_channels", "platforms", "programmes", "broadcasts", "freshness", "top_channel", "top_programme"):
            return f"No schedule data for this selection. TVmaze: {prov['tvmaze']['message']}"
        return audience_reason(list(prov.values()))

    # -- schedule coverage and comparison ---------------------------------------------------
    def states(self, rng: Range) -> dict[str, str]:
        """Per-day state: complete | partial | missing | pending (a future day TVmaze has not published yet).

        A day that was never fetched is *unknown*, not a day with zero broadcasts, so it never contributes a 0.
        """
        raw = self.svc.store.day_states(rng.start.isoformat(), rng.end.isoformat(), country=self.svc.settings.country)
        today = periods.today_in(self.tz)
        return {d: ("pending" if st == "missing" and date.fromisoformat(d) > today else st) for d, st in raw.items()}

    @staticmethod
    def coverage_summary(states: dict[str, str]) -> dict:
        n = {k: sum(1 for v in states.values() if v == k) for k in ("complete", "partial", "missing", "pending")}
        return {"days": len(states), "complete_days": n["complete"], "partial_days": n["partial"],
                "missing_days": n["missing"], "pending_days": n["pending"], "complete": n["complete"] == len(states)}

    def comparison_frame(self, rng: Range, prev: Range) -> dict:
        """The one like-for-like rule behind every previous-period figure.

        Compare the elapsed part of the period (a month in progress is compared with the same number of days of the previous
        month) and only when every day on both sides has a complete schedule fetch. Otherwise there is no comparison, never a
        comparison against zeros or gaps.
        """
        today = periods.today_in(self.tz)
        n = min((min(rng.end, today) - rng.start).days + 1, prev.days)
        if n <= 0:
            return {"available": False, "basis": None, "reason": "This period has not started yet.", "days": 0}
        cur = Range(rng.start, rng.start + timedelta(days=n - 1))
        pri = Range(prev.start, prev.start + timedelta(days=n - 1))
        cs, ps = self.states(cur), self.states(pri)
        gaps_c = sum(1 for v in cs.values() if v != "complete")
        gaps_p = sum(1 for v in ps.values() if v != "complete")
        ok = not gaps_c and not gaps_p
        reason = None
        if not ok:
            where = " and ".join(x for x in ((f"{gaps_c} day{'s' if gaps_c != 1 else ''} of this period" if gaps_c else ""),
                                              (f"{gaps_p} day{'s' if gaps_p != 1 else ''} of the previous period" if gaps_p else "")) if x)
            reason = f"Schedule history is incomplete for {where}, so no comparison is calculated."
        return {"available": ok, "basis": "full" if cur == rng and pri == prev else "elapsed", "days": n,
                "current_range": cur.as_dict(), "previous_range": pri.as_dict(), "reason": reason}

    @staticmethod
    def window_total(rows: list[dict], r: Range, field: str) -> float:
        lo, hi = r.start.isoformat(), r.end.isoformat()
        return sum(x[field] for x in rows if lo <= x["date"] <= hi)

    def fill(self, q: Q, rng: Range, prev: Range) -> dict | None:
        """Bounded read-through backfill of never-fetched dates (shared archive first, TVmaze second)."""
        if not (self.svc.settings.tvmaze_enabled and self.svc.settings.lazy_refresh):
            return None
        try:
            return self.svc.ensure_period(rng, prev if q.compare else None)
        except Exception as exc:   # a backfill problem must never break a read; the response reports the gaps instead
            log.warning("period_backfill_failed", extra={"error": type(exc).__name__})
            return None

    # -- context --------------------------------------------------------------------------
    def frame(self, q: Q) -> tuple[Range, Range]:
        today = periods.today_in(self.tz)
        preset = "custom" if (q.start and q.end) else q.preset
        rng = periods.resolve(preset, today, q.start, q.end)
        return rng, periods.previous(rng)

    def demo_allowed(self, q: Q) -> bool:
        return q.demo and self.svc.settings.demo_mode_enabled

    def envelope(self, q: Q, rng: Range, prev: Range, data: dict, provenance: list[dict]) -> dict:
        return {"range": rng.as_dict(), "previous_range": prev.as_dict() if q.compare else None,
                "granularity": q.granularity, "timezone": self.tz, "demo": self.demo_allowed(q),
                "generated_at": iso(utcnow()), "data": data, "provenance": provenance,
                "notice": ("DEMO MODE: audience figures are synthetic demonstration data, not real measurements."
                           if self.demo_allowed(q) else None)}

    def prov(self, id_, source, measure, freq, cls, updated=None, available=True, note=None) -> dict:
        return {"id": id_, "source": source, "measurement_type": measure, "refresh_frequency": freq,
                "classification": cls, "updated_at": updated, "available": available, "note": note}

    def schedule_prov(self, rng: Range) -> dict:
        t = self.ext.totals(rng)
        return self.prov("tvmaze-schedule", "TVmaze", "Programme schedule and metadata (not audience)",
                         "Hourly", CLS_META, t["updated_at"], t["broadcasts"] > 0,
                         None if t["broadcasts"] else "No schedule stored for this range yet")

    # -- audience data layer -----------------------------------------------------------------
    def channel_names(self, rng: Range, kind=None) -> list[str]:
        return [c["channel"] for c in self.ext.channel_stats(rng, kind)]

    def audience_obs(self, q: Q, rng: Range) -> tuple[list[dict], str, list[dict]]:
        """Return (observations, classification, provenance). Real data wins; demo only when requested."""
        real = [o for o in self.ext.observations(rng, region=q.region, age_group=q.age_group)
                if o["classification"] in REAL_AUDIENCE]
        if q.channel_id:
            real = [o for o in real if slug(o["channel"]) == q.channel_id]
        if real:
            srcs = self.ext.observation_sources()
            prov = [self.prov(f"audience-{slug(s['source'])}", s["source"], s["measurement_type"] or "Measured audience",
                              "As imported", s["classification"], s["updated_at"]) for s in srcs
                    if s["classification"] in REAL_AUDIENCE]
            return real, real[0]["classification"], prov
        if self.demo_allowed(q):
            obs = self.demo_obs(q, rng)
            return obs, CLS_DEMO, [self.prov("demo", "Platform demo generator", "Deterministic synthetic values",
                                             "On request", CLS_DEMO, iso(utcnow()), True,
                                             "Synthetic: not a measurement of any real audience")]
        return [], CLS_NA, [self.prov("audience", "UK audience measurement", "No audience source supplied data", "n/a", CLS_NA,
                                      None, False, audience_reason(self._providers()))]

    def demo_obs(self, q: Q, rng: Range) -> list[dict]:
        """Deterministic synthetic daily audience per discovered channel. Clearly labelled; never real."""
        out = []
        names = self.channel_names(Range(rng.start, rng.end)) or self.channel_names(
            Range(date(2000, 1, 1), date(2100, 1, 1)))
        d = rng.start
        while d <= rng.end:
            for name in names[:20]:
                h = int(hashlib.sha256(f"{d}|{name}".encode()).hexdigest()[:8], 16)
                base = 200_000 + (h % 1_800_000)
                weekend = 1.15 if d.weekday() >= 5 else 1.0
                aud = int(base * weekend)
                out.append({"obs_date": d.isoformat(), "period_type": "day", "channel": name, "programme": "",
                            "region": "", "age_group": "", "measure": "average_audience", "value": float(aud),
                            "classification": CLS_DEMO, "source": "demo", "measurement_type": "synthetic"})
                out.append({"obs_date": d.isoformat(), "period_type": "day", "channel": name, "programme": "",
                            "region": "", "age_group": "", "measure": "viewing_hours",
                            "value": round(aud * (0.6 + (h % 40) / 100), 1), "classification": CLS_DEMO,
                            "source": "demo", "measurement_type": "synthetic"})
            d += timedelta(days=1)
        return out

    @staticmethod
    def agg(obs: list[dict], measure: str, gran: str) -> dict[str, float]:
        """Aggregate per bucket without double counting: sums for additive measures, means for averages,
        and ONLY exact-period rows for non-additive reach."""
        buckets: dict[str, list[float]] = {}
        for o in obs:
            if o["measure"] != measure:
                continue
            if measure == "reach":
                if o["period_type"] != gran:
                    continue  # reach for another period cannot be combined
                key = periods.bucket_key(date.fromisoformat(o["obs_date"]), gran)
            else:
                key = periods.bucket_key(date.fromisoformat(o["obs_date"]), gran)
            buckets.setdefault(key, []).append(o["value"])
        out = {}
        for k, vals in buckets.items():
            if measure in ("viewing_hours", "impressions"):
                out[k] = round(sum(vals), 1)
            else:  # average_audience, reach, concurrent_viewers, video_views
                out[k] = round(sum(vals) / len(vals), 1)
        return out

    @staticmethod
    def channel_totals(obs: list[dict], measure="average_audience") -> dict[str, float]:
        per: dict[str, list[float]] = {}
        for o in obs:
            if o["measure"] == measure and o["channel"]:
                per.setdefault(o["channel"], []).append(o["value"])
        return {c: sum(v) / len(v) for c, v in per.items()}

    # -- overview -----------------------------------------------------------------------------
    def metric(self, id_, label, icon, value, prev, unit, spark, source, cls, updated, note=None,
               available=True, compare=True, basis=None, reason=None) -> dict:
        """``basis`` is the value the previous-period change is measured against (the like-for-like window); it defaults to ``value``."""
        has = available and value is not None
        return {"id": id_, "label": label, "icon": icon, "available": has, "value": value if has else None,
                "previous": prev if has and compare else None,
                "change_pct": pct_change(value if basis is None else basis, prev) if has and compare else None, "unit": unit,
                "sparkline": spark if has else [], "source": source, "classification": cls if has else CLS_NA,
                "updated_at": updated, "tooltip": note or label,
                "display": "N/A" if not has else None,
                "reason": None if has else (reason or self.reason(id_))}

    def operational_cards(self, q: Q, rng: Range) -> list[dict]:
        """UK population (ONS), population reach (only for a matching nation + age band) and platform telemetry."""
        pop_rows = self.ext.population(NATIONS[q.region][0] if q.region in NATIONS else UK[0])
        total = next((r for r in pop_rows if r["age_group"] == "all"), None)
        name = NATIONS[q.region][1] if q.region in NATIONS else UK[1]
        reach = None
        note = self.reach_note(q)
        if note.get("available"):
            reach = next((i for i in note["items"] if i["region"].lower() == name.lower() and i["age_group"] == (q.age_group or "all")), None)
        req, runs = self.svc.store.request_stats(), self.svc.store.run_stats()
        return [
            self.metric("uk_population", f"{name} population", "public", total["value"] if total else None, None, "people", [],
                        "Office for National Statistics", CLS_POP, total["fetched_at"] if total else None,
                        (f"ONS mid-year estimate for {total['year']}; shown for its own reference year only" if total
                         else "ONS population not loaded yet (run the population refresh)"), total is not None, False),
            self.metric("population_reach", "Audience population reach", "donut_large", reach["reach_pct"] if reach else None, None, "%", [],
                        reach["source"] if reach else "none", CLS_OFFICIAL if reach else CLS_NA, None,
                        "Measured reach divided by the ONS population for the SAME nation and age band. N/A when no compatible measured reach exists; never estimated.",
                        reach is not None, False),
            self.metric("api_availability", "API availability", "cloud_done", req["availability"], None, "%", [],
                        "Platform telemetry (TVmaze requests)", CLS_META, req["last_request_at"],
                        "Share of recent upstream TVmaze requests that succeeded", req["availability"] is not None, False),
            self.metric("ingestion_success", "Ingestion success rate", "task_alt", runs["success_rate"], None, "%", [],
                        "Platform telemetry (ingestion runs)", CLS_META, None, "Share of recent ingestion runs that completed successfully",
                        runs["success_rate"] is not None, False),
        ]

    def overview(self, q: Q) -> dict:
        rng, prev = self.frame(q)
        self.fill(q, rng, prev)
        t = self.ext.totals(rng)
        cmp = self.comparison_frame(rng, prev) if q.compare else None
        ok = bool(cmp and cmp["available"])
        # Schedule comparisons use the like-for-like window (see comparison_frame); no window, no previous value.
        ct = self.ext.totals(Range(date.fromisoformat(cmp["current_range"]["start_date"]), date.fromisoformat(cmp["current_range"]["end_date"]))) if ok else None
        pt = self.ext.totals(Range(date.fromisoformat(cmp["previous_range"]["start_date"]), date.fromisoformat(cmp["previous_range"]["end_date"]))) if ok else {
            k: None for k in ("tv_channels", "platforms", "programmes", "broadcasts", "minutes")}
        daily = self.ext.daily_schedule(rng)
        spark_b = [d["broadcasts"] for d in daily]
        fresh = self.svc.sync_info()
        obs, cls, aprov = self.audience_obs(q, rng)
        pobs, _, _ = self.audience_obs(replace(q, start=prev.start, end=prev.end), prev)
        have = bool(obs)
        total_rows = [o for o in obs if o["channel"] == "" and o["programme"] == "" and o["measure"] == "average_audience"]
        # Channels overlap (people watch several), so channel audiences are never summed into a "total viewers" figure:
        # use a source-supplied all-TV series when present, otherwise the mean per-channel daily audience.
        aud_days = self.agg(total_rows or obs, "average_audience", "day")
        paud_days = self.agg([o for o in pobs if o["channel"] == "" and o["programme"] == "" and o["measure"] == "average_audience"] or pobs, "average_audience", "day")
        avg = round(sum(aud_days.values()) / len(aud_days)) if aud_days else None
        pavg = round(sum(paud_days.values()) / len(paud_days)) if paud_days else None
        peak_pool = [o["value"] for o in (total_rows or obs) if o["measure"] == "average_audience"]
        peak = max(peak_pool) if peak_pool else None
        hours = sum(self.agg(obs, "viewing_hours", "day").values()) if have else None
        phours = sum(self.agg(pobs, "viewing_hours", "day").values()) if pobs else None
        reach = self.reach(obs, rng, cls)
        totals = self.channel_totals(obs)
        top_ch = max(totals.items(), key=lambda kv: kv[1]) if totals else None
        share = round(100 * top_ch[1] / sum(totals.values()), 1) if top_ch else None
        asrc = aprov[0]["source"] if aprov else "none"
        upd = aprov[0]["updated_at"] if aprov else None
        spark_a = list(aud_days.values())[-60:]
        c = q.compare
        cards = [
            self.metric("total_viewers", "Total audience viewers", "groups", reach, None, "viewers", [], asrc, cls, upd,
                        "Unique viewers for the whole period (reach). Not the sum of daily audiences.",
                        reach is not None, c),
            self.metric("avg_daily_viewers", "Average daily viewers", "trending_up", avg, pavg, "viewers", spark_a,
                        asrc, cls, upd, "All-TV daily average audience when supplied; otherwise the mean per-channel daily audience (channels overlap, so they are never summed)", avg is not None, c),
            self.metric("peak_viewers", "Peak audience viewers", "bolt", peak, None, "viewers", spark_a, asrc, cls, upd,
                        "Highest single daily average audience in the period (a channel-day when no all-TV series is supplied)", peak is not None, c),
            self.metric("tv_channels", "Total television channels", "tv", t["tv_channels"], pt["tv_channels"], "channels",
                        [], "TVmaze", CLS_META, t["updated_at"], "Distinct broadcast networks in the schedule",
                        t["broadcasts"] > 0, c, basis=ct and ct["tv_channels"], reason=NO_SCHEDULE),
            self.metric("platforms", "Total streaming platforms", "play_circle", t["platforms"], pt["platforms"],
                        "platforms", [], "TVmaze", CLS_META, t["updated_at"], "Distinct streaming platforms scheduled",
                        t["broadcasts"] > 0, c, basis=ct and ct["platforms"], reason=NO_SCHEDULE),
            self.metric("programmes", "Total programmes", "movie", t["programmes"], pt["programmes"], "programmes", [],
                        "TVmaze", CLS_META, t["updated_at"], "Distinct programmes scheduled in the period",
                        t["broadcasts"] > 0, c, basis=ct and ct["programmes"], reason=NO_SCHEDULE),
            self.metric("broadcasts", "Scheduled broadcasts", "event", t["broadcasts"], pt["broadcasts"], "broadcasts",
                        spark_b, "TVmaze", CLS_META, t["updated_at"], "Episodes scheduled in the period",
                        t["broadcasts"] > 0, c, basis=ct and ct["broadcasts"], reason=NO_SCHEDULE),
            self.metric("market_share", "Audience market share (top channel)", "pie_chart", share, None, "%",
                        [], asrc, cls, upd, f"Share of summed average audience: {top_ch[0] if top_ch else ''}",
                        share is not None, c),
            self.metric("top_channel", "Most-watched channel", "emoji_events", top_ch[0] if top_ch else None, None, None,
                        [], asrc, cls, upd, "By mean daily average audience", top_ch is not None, c),
            self.metric("top_programme", "Most-watched programme", "star", self.top_programme(obs), None, None, [],
                        asrc, cls, upd, "Needs programme-level audience data", self.top_programme(obs) is not None, c),
            self.metric("viewing_hours", "Viewing hours", "schedule", hours, phours, "hours", [], asrc, cls, upd,
                        "Total viewing hours. Scheduled hours (airtime) are shown separately.", hours is not None, c),
            self.metric("freshness", "Data freshness", "update", fresh["age_seconds"], None, "seconds", [], "TVmaze",
                        CLS_META, fresh["last_successful_sync"], "Seconds since the last successful sync",
                        fresh["age_seconds"] is not None, False),
            *self.operational_cards(q, rng),
        ]
        extra = {"scheduled_hours": round(t["minutes"] / 60, 1) if t["broadcasts"] else None,
                 "previous_scheduled_hours": round(pt["minutes"] / 60, 1) if pt["minutes"] is not None else None,
                 "comparison": cmp, "schedule_coverage": self.coverage_summary(self.states(rng)),
                 "coverage": self.ext.date_coverage(), "genres": self.ext.genre_counts_range(rng)[:10],
                 "hour_profile": self.ext.hour_profile(rng)}
        return self.envelope(q, rng, prev, {"cards": cards, **extra},
                             [self.schedule_prov(rng), *aprov])

    @staticmethod
    def top_programme(obs):
        per: dict[str, float] = {}
        for o in obs:
            if o["measure"] == "average_audience" and o["programme"]:
                per[o["programme"]] = max(per.get(o["programme"], 0), o["value"])
        return max(per.items(), key=lambda kv: kv[1])[0] if per else None

    def reach(self, obs, rng: Range, cls) -> float | None:
        """Non-additive reach for exactly this period, never a sum of smaller periods."""
        for o in obs:
            if o["measure"] != "reach" or o["region"] or o["age_group"] or o["channel"]:
                continue
            start = date.fromisoformat(o["obs_date"])
            if start == rng.start and periods.buckets(rng, o["period_type"]) == [periods.bucket_key(start, o["period_type"])]:
                return o["value"]
        if cls == CLS_DEMO:
            h = int(hashlib.sha256(f"reach|{rng.start}|{rng.end}".encode()).hexdigest()[:8], 16)
            return float(30_000_000 + h % 20_000_000)
        return None

    # -- time series --------------------------------------------------------------------------
    def series(self, q: Q) -> dict:
        """Schedule counts and (if any) audience per bucket, with the previous aligned period.

        Days with no fetched schedule report ``None`` (unknown) with a ``coverage`` state; only a fetched day with no
        broadcasts reports 0.
        """
        rng, prev = self.frame(q)
        gran = q.granularity
        backfill = self.fill(q, rng, prev)
        sched = self.ext.daily_schedule(rng, kind=None)
        psched = self.ext.daily_schedule(prev)
        keys = periods.buckets(rng, gran)
        states, pstates = self.states(rng), self.states(prev)

        def bucket_states(st: dict[str, str]) -> dict[str, str]:
            groups: dict[str, set] = {}
            for d, v in st.items():
                groups.setdefault(periods.bucket_key(date.fromisoformat(d), gran), set()).add(v)
            out = {}
            for k, vs in groups.items():
                out[k] = ("complete" if vs == {"complete"} else "pending" if vs == {"pending"} else
                          "missing" if vs <= {"missing", "pending"} else "partial")
            return out
        bstate, pbstate = bucket_states(states), bucket_states(pstates)

        def fold(rows):
            out: dict[str, dict] = {}
            for r in rows:
                k = periods.bucket_key(date.fromisoformat(r["date"]), gran)
                b = out.setdefault(k, {"broadcasts": 0, "minutes": 0})
                b["broadcasts"] += r["broadcasts"]
                b["minutes"] += r["minutes"]
            return out
        cur, pri = fold(sched), fold(psched)
        obs, cls, prov = self.audience_obs(q, rng)
        aud = self.agg(obs, "average_audience", gran)
        hrs = self.agg(obs, "viewing_hours", gran)
        pkeys = periods.buckets(prev, gran)
        known = ("complete", "partial")
        points = []
        for i, k in enumerate(keys):
            pk = pkeys[i] if i < len(pkeys) else None
            has = bstate.get(k) in known
            points.append({"bucket": k, "coverage": bstate.get(k, "missing"),
                           "broadcasts": cur.get(k, {}).get("broadcasts", 0) if has else None,
                           "scheduled_hours": round(cur.get(k, {}).get("minutes", 0) / 60, 1) if has else None,
                           "average_audience": aud.get(k), "viewing_hours": hrs.get(k),
                           "previous_bucket": pk,
                           "previous_broadcasts": pri.get(pk, {}).get("broadcasts", 0) if pk and pbstate.get(pk) in known else None})
        by_ch = self.ext.daily_by_channel(rng)
        top = [c["channel"] for c in self.ext.channel_stats(rng)[:6]]
        stacked: dict[str, dict[str, int]] = {n: {} for n in top}
        for r in by_ch:
            if r["channel"] in stacked:
                k = periods.bucket_key(date.fromisoformat(r["date"]), gran)
                stacked[r["channel"]][k] = stacked[r["channel"]].get(k, 0) + r["broadcasts"]
        covered = [p for p in points if p["broadcasts"] is not None]
        total = sum(p["broadcasts"] for p in covered)
        cmp = self.comparison_frame(rng, prev) if q.compare else None
        ok = bool(cmp and cmp["available"])
        cur_cmp = self.window_total(sched, Range(date.fromisoformat(cmp["current_range"]["start_date"]),
                                                 date.fromisoformat(cmp["current_range"]["end_date"])), "broadcasts") if ok else None
        prev_cmp = self.window_total(psched, Range(date.fromisoformat(cmp["previous_range"]["start_date"]),
                                                   date.fromisoformat(cmp["previous_range"]["end_date"])), "broadcasts") if ok else None
        best = max(covered, key=lambda p: p["broadcasts"], default=None)
        aud_peak = max((p for p in points if p["average_audience"] is not None), key=lambda p: p["average_audience"],
                       default=None)
        data = {"points": points, "stacked_channels": [{"channel": n, "values": [stacked[n].get(k, 0) for k in keys]}
                                                      for n in top], "bucket_keys": keys,
                "totals": {"broadcasts": total if covered else None,
                          "previous_broadcasts": prev_cmp,
                          "comparison_current_broadcasts": cur_cmp,
                          "change_pct": pct_change(cur_cmp, prev_cmp) if ok else None,
                          "scheduled_hours": round(sum(p["scheduled_hours"] for p in covered), 1) if covered else None,
                          "viewing_hours": round(sum(hrs.values()), 1) if hrs else None},
                "coverage": self.coverage_summary(states), "comparison": cmp, "backfill": backfill,
                "peak_schedule_bucket": best["bucket"] if best and best["broadcasts"] else None,
                "peak_audience_bucket": aud_peak["bucket"] if aud_peak else None,
                "audience_classification": cls,
                "audience_available": bool(aud)}
        return self.envelope(q, rng, prev, data, [self.schedule_prov(rng), *prov])

    def weekly(self, q: Q) -> dict:
        q = replace(q, granularity="day", preset=q.preset if (q.start or q.explicit) else "this_week")
        res = self.series(q)
        rng = Range(date.fromisoformat(res["range"]["start_date"]), date.fromisoformat(res["range"]["end_date"]))
        wd = [{"weekday": i, "name": n, "broadcasts": None, "scheduled_hours": None} for i, n in
              enumerate(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])]
        for p in res["data"]["points"]:
            i = date.fromisoformat(p["bucket"]).weekday()
            if p["broadcasts"] is not None:      # unknown days stay unknown rather than counting as zero
                wd[i]["broadcasts"] = (wd[i]["broadcasts"] or 0) + p["broadcasts"]
                wd[i]["scheduled_hours"] = round((wd[i]["scheduled_hours"] or 0) + p["scheduled_hours"], 1)
            wd[i]["average_audience"] = p["average_audience"] if p["average_audience"] is not None else wd[i].get("average_audience")
        res["data"]["weekdays"] = wd
        res["data"]["channel_ranking"] = self.ext.channel_stats(rng)[:10]
        return res

    def monthly(self, q: Q) -> dict:
        q = replace(q, preset=q.preset if (q.start or q.explicit) else "this_month", granularity="day")
        res = self.series(q)
        rng = Range(date.fromisoformat(res["range"]["start_date"]), date.fromisoformat(res["range"]["end_date"]))
        weekly = self.series(replace(q, start=rng.start, end=rng.end, granularity="week"))
        res["data"]["weekly"] = weekly["data"]["points"]
        counts = {d["date"]: d["broadcasts"] for d in self.ext.daily_schedule(rng)}
        res["data"]["heatmap"] = [{"date": d, "value": counts.get(d, 0) if st in ("complete", "partial") else None, "coverage": st}
                                  for d, st in self.states(rng).items()]
        res["data"]["popular_programmes"] = self.ext.top_programmes(rng, 10)
        share = self.market_share(replace(q, start=rng.start, end=rng.end))
        res["data"]["market_share"] = share["data"]
        res["data"]["channel_ranking"] = self.ext.channel_stats(rng)[:10]
        return res

    def yearly(self, q: Q, year: int | None = None) -> dict:
        if year:
            q = replace(q, start=date(year, 1, 1), end=date(year, 12, 31))
        elif not (q.start or q.explicit):
            q = replace(q, preset="this_year")
        res = self.series(replace(q, granularity="month"))
        rng = Range(date.fromisoformat(res["range"]["start_date"]), date.fromisoformat(res["range"]["end_date"]))
        months = [{"month": m, "name": n, "broadcasts": None} for m, n in enumerate(
            ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)]
        for p in res["data"]["points"]:
            months[int(p["bucket"][5:7]) - 1].update(broadcasts=p["broadcasts"], coverage=p["coverage"])
        prior_rng = (Range(date(rng.start.year - 1, rng.start.month, 1), date(rng.start.year - 1, 12, 31))
                     if rng.start.month == 1 and rng.end.month == 12
                     else Range(rng.start.replace(year=rng.start.year - 1), rng.end.replace(year=rng.end.year - 1, day=min(rng.end.day, 28))))
        prior_states = self.states(prior_rng)
        month_ok: dict[int, bool] = {}
        for d, st in prior_states.items():
            m = int(d[5:7])
            month_ok[m] = month_ok.get(m, True) and st == "complete"
        prior_counts: dict[int, int] = {}
        for r in self.ext.daily_schedule(prior_rng):
            prior_counts[int(r["date"][5:7])] = prior_counts.get(int(r["date"][5:7]), 0) + r["broadcasts"]
        for m in months:
            # A previous-year month is only offered for comparison when every one of its days was fetched.
            m["previous_year_broadcasts"] = prior_counts.get(m["month"], 0) if month_ok.get(m["month"]) else None
        res["data"]["months"] = months
        res["data"]["channel_ranking"] = self.ext.channel_stats(rng)[:10]
        res["data"]["seasonal_note"] = ("Seasonal patterns need a full year of stored schedule data; use the backfill "
                                        "tool to load history." if self.ext.date_coverage()["days"] < 300 else None)
        return res

    # -- channels / platforms ----------------------------------------------------------------------
    def logo_for(self, name: str) -> dict | None:
        from . import platform
        b = platform.broadcaster_for(name)
        return platform.logo(self.svc.settings, b["domain"]) if b else None

    def broadcasters(self, q: Q) -> dict:
        from . import platform
        rng, prev = self.frame(q)
        lazy = self.svc.settings.tvmaze_enabled and self.svc.settings.lazy_refresh
        fill = None
        if lazy:       # fetch a bounded number of never-ingested dates so a selected period is not left empty
            fill = self.svc.ensure_period(rng, prev if q.compare else None)
        cards = platform.broadcaster_cards(self.svc, q, rng, prev, self)
        return self.envelope(q, rng, prev, {"items": cards, "audience_available": False, "backfill": fill,
                                            "note": "Broadcaster figures group the discovered channels; audience figures are N/A "
                                                    "unless a real measurement source supplies them."},
                             [self.schedule_prov(rng)])

    def channels(self, q: Q, kind="tv", search=None, sort="broadcasts") -> dict:
        rng, prev = self.frame(q)
        stats = self.ext.channel_stats(rng, kind)
        pstats = {c["channel"]: c for c in self.ext.channel_stats(prev, kind)}
        obs, cls, prov = self.audience_obs(q, rng)
        aud = self.channel_totals(obs)
        total_aud = sum(aud.values())
        rows = []
        for c in stats:
            a = aud.get(c["channel"])
            hrs = [o["value"] for o in obs if o["channel"] == c["channel"] and o["measure"] == "viewing_hours"]
            rows.append({"channel_id": slug(c["channel"]), "name": c["channel"], "kind": c["kind"], "country": c["country"],
                         "logo": self.logo_for(c["channel"]), "programmes": c["programmes"], "broadcasts": c["broadcasts"],
                         "previous_broadcasts": pstats.get(c["channel"], {}).get("broadcasts") if q.compare else None,
                         "scheduled_hours": round(c["minutes"] / 60, 1), "avg_runtime_minutes": c["avg_runtime"],
                         "audience_viewers": round(a) if a is not None else None,
                         "audience_share_pct": round(100 * a / total_aud, 1) if a is not None and total_aud else None,
                         "viewing_hours": round(sum(hrs), 1) if hrs else None,
                         "avg_viewing_duration_minutes": None,
                         "peak_hours": [h["hour"] for h in sorted(self.ext.hour_profile(rng, c["channel"], kind),
                                                                   key=lambda h: -h["broadcasts"])[:3]]})
        if search:
            rows = [r for r in rows if search.lower() in r["name"].lower()]
        keyf = {"broadcasts": lambda r: -r["broadcasts"], "name": lambda r: r["name"].lower(),
                "programmes": lambda r: -r["programmes"],
                "audience": lambda r: -(r["audience_viewers"] or -1)}.get(sort, lambda r: -r["broadcasts"])
        rows.sort(key=keyf)
        for i, r in enumerate(rows, 1):
            r["rank"] = i
        total = len(rows)
        page = rows[q.offset:q.offset + q.limit]
        data = {"items": page, "total": total, "limit": q.limit, "offset": q.offset, "audience_available": bool(aud),
                "audience_classification": cls,
                "logo_note": ("Logos are broadcaster-level brand assets from Brandfetch (third-party trademarks), shown only for "
                              "exact broadcaster matches; TVmaze supplies no channel logos." if any(r["logo"] for r in rows)
                              else "No logos shown: TVmaze supplies none and Brandfetch logos are not enabled.")}
        return self.envelope(q, rng, prev, data, [self.schedule_prov(rng), *prov])

    def channel(self, q: Q, channel_id: str) -> dict | None:
        res = self.channels(replace(q, limit=1000, offset=0), kind=None)
        item = next((r for r in res["data"]["items"] if r["channel_id"] == channel_id), None)
        if not item:
            return None
        rng = Range(date.fromisoformat(res["range"]["start_date"]), date.fromisoformat(res["range"]["end_date"]))
        daily = self.ext.daily_schedule(rng, item["name"])
        obs, _, _ = self.audience_obs(replace(q, channel_id=channel_id), rng)
        res["data"] = {"channel": item, "daily": daily, "hour_profile": self.ext.hour_profile(rng, item["name"]),
                       "audience_trend": self.agg(obs, "average_audience", "day") if obs else None,
                       "audience_available": bool(obs)}
        return res

    def market_share(self, q: Q) -> dict:
        rng, prev = self.frame(q)
        obs, cls, prov = self.audience_obs(q, rng)
        totals = self.channel_totals(obs)
        s = sum(totals.values())
        items = sorted(({"channel": c, "channel_id": slug(c), "average_audience": round(v),
                         "share_pct": round(100 * v / s, 1)} for c, v in totals.items()), key=lambda r: -r["share_pct"]) if s else []
        sched = self.ext.channel_stats(rng)
        sb = sum(c["broadcasts"] for c in sched) or 1
        data = {"audience_share": items, "audience_available": bool(items), "audience_classification": cls,
                "schedule_share": [{"channel": c["channel"], "channel_id": slug(c["channel"]), "broadcasts": c["broadcasts"],
                                    "share_pct": round(100 * c["broadcasts"] / sb, 1)} for c in sched[:15]],
                "schedule_share_note": "Share of scheduled broadcasts. This is NOT audience share."}
        return self.envelope(q, rng, prev, data, [self.schedule_prov(rng), *prov])

    # -- population / demographics / regions ------------------------------------------------------------
    def population(self, q: Q) -> dict:
        rows = self.ext.population()
        rng, prev = self.frame(q)
        if not rows:
            return self.envelope(q, rng, prev, {"available": False, "note": "ONS population not loaded yet "
                                 "(run the population refresh)"}, [self.prov("ons-pop", "Office for National Statistics",
                                 "Mid-year population estimates", "Annual", CLS_POP, None, False, "Not loaded")])
        by_geo: dict[str, dict] = {}
        for r in rows:
            g = by_geo.setdefault(r["geography_code"], {"code": r["geography_code"], "name": r["geography"],
                                                        "year": r["year"], "total": None, "age_groups": {}})
            if r["age_group"] == "all":
                g["total"] = r["value"]
            else:
                g["age_groups"][r["age_group"]] = r["value"]
        nations = [by_geo[c] for c, _ in NATIONS.values() if c in by_geo]
        uk = by_geo.get(UK[0])
        if q.age_group:
            for g in [*nations, *([uk] if uk else [])]:
                g["selected_age_group"] = q.age_group
                g["selected_age_population"] = g["age_groups"].get(q.age_group)
        sample = rows[0]
        data = {"available": True, "united_kingdom": uk, "nations": nations, "age_bands": AGE_BANDS,
                "reference": {"year": sample["year"], "dataset": sample["dataset"], "edition": sample["edition"],
                              "note": "ONS mid-year estimate; shown for its own reference year only"},
                "estimated_reach": self.reach_note(q)}
        return self.envelope(q, rng, prev, data, [self.prov("ons-pop", "Office for National Statistics",
                             "Official mid-year population estimates (single year of age, grouped to BARB bands)",
                             "Annual", CLS_POP, sample["fetched_at"], True,
                             "Contains public sector information licensed under the Open Government Licence v3.0")])

    def reach_note(self, q: Q) -> dict:
        """Reach as % of population only with a measured reach for the same nation and age band."""
        rng, _ = self.frame(q)
        real = [o for o in self.ext.observations(rng, measure="reach") if o["classification"] in REAL_AUDIENCE and o["region"]]
        if not real:
            return {"available": False, "note": "No measured reach by nation is available, so population reach is N/A. "
                    "Reach is never estimated from incompatible population and audience definitions."}
        pops = {(r["geography"].lower(), r["age_group"]): r["value"] for r in self.ext.population()}
        out = []
        for o in real:
            pop = pops.get((o["region"].lower(), o["age_group"] or "all"))
            if pop:
                out.append({"region": o["region"], "age_group": o["age_group"] or "all", "reach": o["value"],
                            "population": pop, "reach_pct": round(100 * o["value"] / pop, 1),
                            "period": o["obs_date"], "period_type": o["period_type"], "source": o["source"]})
        return {"available": bool(out), "items": out}

    def demographics(self, q: Q) -> dict:
        rng, prev = self.frame(q)
        obs, cls, prov = self.audience_obs(q, rng)
        pop = self.population(q)
        by_age: dict[str, float] = {}
        for o in obs:
            if o["measure"] == "average_audience" and o["age_group"]:
                by_age.setdefault(o["age_group"], []).append(o["value"])
        audience = [{"age_group": a, "average_audience": round(sum(v) / len(v))} for a, v in by_age.items()] if by_age else []
        if not audience and cls == CLS_DEMO and pop["data"].get("available"):
            uk = pop["data"]["united_kingdom"]["age_groups"]
            tot = sum(uk.values()) or 1
            audience = [{"age_group": a, "average_audience": round(2_000_000 * uk.get(a, 0) / tot)} for a in AGE_BANDS]
        data = {"audience_by_age": audience, "audience_available": bool(audience), "audience_classification": cls,
                "population_by_age": pop["data"].get("united_kingdom", {}).get("age_groups") if pop["data"].get("available") else None,
                "age_bands": AGE_BANDS,
                "note": ("Population and audience use the same age bands (4-15 ... 65+). Under-4s are excluded from both."
                         if audience else "No age-level audience data supplied; population by age is shown separately.")}
        return self.envelope(q, rng, prev, data, [*pop["provenance"], *prov])

    def regions(self, q: Q) -> dict:
        rng, prev = self.frame(q)
        obs, cls, prov = self.audience_obs(q, rng)
        pop = self.population(q)
        per: dict[str, list[float]] = {}
        for o in obs:
            if o["measure"] == "average_audience" and o["region"]:
                per.setdefault(o["region"], []).append(o["value"])
        audience = [{"region": r, "average_audience": round(sum(v) / len(v))} for r, v in per.items()]
        if not audience and cls == CLS_DEMO and pop["data"].get("available"):
            tot = sum(n["total"] for n in pop["data"]["nations"]) or 1
            audience = [{"region": n["name"], "average_audience": round(2_000_000 * n["total"] / tot)}
                        for n in pop["data"]["nations"]]
        data = {"nations": pop["data"].get("nations", []), "audience_by_region": audience,
                "audience_available": bool(audience), "audience_classification": cls,
                "population_available": pop["data"].get("available", False)}
        return self.envelope(q, rng, prev, data, [*pop["provenance"], *prov])

    def audience(self, q: Q) -> dict:
        res = self.series(q)
        rng = Range(date.fromisoformat(res["range"]["start_date"]), date.fromisoformat(res["range"]["end_date"]))
        obs, cls, _ = self.audience_obs(q, rng)
        res["data"]["reach"] = self.reach(obs, rng, cls)
        res["data"]["reach_note"] = "Reach (unique viewers) is non-additive and shown only for the exact selected period."
        res["data"]["datasets"] = self.svc.audience_datasets()
        return res

    # -- streaming ---------------------------------------------------------------------------------------
    def streaming(self, q: Q) -> dict:
        res = self.channels(q, kind="streaming", sort="broadcasts")
        rng = Range(date.fromisoformat(res["range"]["start_date"]), date.fromisoformat(res["range"]["end_date"]))
        rank = self.ext.rankings("Netflix Top 10", weeks=1)
        yt = [o for o in self.ext.observations(Range(date(2000, 1, 1), date(2100, 1, 1)), measure="video_views")]
        res["data"]["platforms"] = res["data"].pop("items")
        res["data"]["rankings"] = {"source": "Netflix Top 10", "available": bool(rank),
                                   "classification": CLS_RANK, "items": rank[:40],
                                   "notice": "Rankings show relative popularity. They are NOT audience viewer counts.",
                                   "refresh_frequency": "Weekly (published by Netflix)"}
        res["data"]["youtube"] = {"available": bool(yt), "classification": CLS_RANK,
                                  "items": yt[-20:], "notice": "Platform-reported views; not UK TV audience."}
        res["provenance"].append(self.prov("netflix-top10", "Netflix", "Weekly Top 10 rankings (not viewer counts)",
                                           "Weekly", CLS_RANK, rank[0]["ingested_at"] if rank else None, bool(rank),
                                           None if rank else "Not loaded yet"))
        res["data"]["schedule_range"] = rng.as_dict()
        return res

    def trends(self, q: Q) -> dict:
        res = self.series(q)
        metric = q.metric if q.metric in ("broadcasts", "scheduled_hours", "average_audience", "viewing_hours") else "broadcasts"
        pts = [{"bucket": p["bucket"], "value": p[metric]} for p in res["data"]["points"]]
        vals = [p["value"] for p in pts if p["value"] is not None]
        half = len(vals) // 2
        direction = None
        if len(vals) >= 4:
            a, b = sum(vals[:half]) / half, sum(vals[half:]) / (len(vals) - half)
            direction = "up" if b > a * 1.05 else "down" if b < a * 0.95 else "flat"
        res["data"] = {"metric": metric, "points": pts, "direction": direction,
                       "audience_classification": res["data"]["audience_classification"]}
        return res

    def export_rows(self, q: Q, dataset: str) -> tuple[list[str], list[dict], dict]:
        """Return (columns, rows, metadata) for CSV/JSON export, including provenance."""
        if dataset == "channels":
            res = self.channels(replace(q, limit=1000, offset=0), kind=None)
            rows = res["data"]["items"]
        elif dataset == "schedule":
            rng, _ = self.frame(q)
            rows = self.ext.daily_by_channel(rng)
            res = self.envelope(q, rng, rng, {}, [self.schedule_prov(rng)])
        elif dataset == "trends":
            res = self.series(q)
            rows = res["data"]["points"]
        else:
            raise ValueError("dataset must be one of: channels, schedule, trends")
        cols = list(rows[0]) if rows else []
        for r in rows:
            for c in r:
                if c not in cols:
                    cols.append(c)
        return cols, rows, {"range": res["range"], "provenance": res["provenance"], "demo": res["demo"]}
