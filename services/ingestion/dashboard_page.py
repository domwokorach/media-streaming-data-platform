"""Server-rendered, read-only dashboard page built from a bundled snapshot.

Vercel cannot run Streamlit or keep a SQLite file, so this page renders
dashboard/snapshot.json (see scripts/export_snapshot.py). Data is synthetic
audience events plus TVmaze schedule metadata; TVmaze ratings are not viewing figures.
"""
import json
from html import escape
from pathlib import Path

SNAPSHOT = Path(__file__).resolve().parents[2] / "dashboard" / "snapshot.json"

CSS = """body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#0f1117;color:#e8eaed}
main{max-width:1100px;margin:0 auto;padding:24px}h1{margin:0 0 4px}h2{margin-top:32px}
.sub{color:#9aa0a6}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.card{background:#1a1d27;border-radius:10px;padding:14px}.card b{display:block;font-size:24px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:24px}
.row{display:grid;grid-template-columns:130px 1fr 44px;gap:8px;align-items:center;margin:4px 0}
.bar{background:#4f8cff;height:14px;border-radius:3px}table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #2a2e3a}th{color:#9aa0a6}
.note{color:#9aa0a6;font-size:13px}a{color:#8ab4f8}"""


def _bars(rows: list[dict], label: str, value: str) -> str:
    if not rows:
        return '<p class="note">No data.</p>'
    top = max(r[value] for r in rows) or 1
    return "".join(
        f'<div class="row"><span>{escape(str(r[label]))}</span>'
        f'<div class="bar" style="width:{100 * r[value] / top:.0f}%"></div><span>{r[value]:,}</span></div>'
        for r in rows)


def _table(rows: list[dict], cols: list[str]) -> str:
    head = "".join(f"<th>{escape(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(r.get(c) if r.get(c) is not None else ''))}</td>"
                                    for c in cols) + "</tr>" for r in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def render(path: Path = SNAPSHOT) -> str:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        data = None
    if not data:
        body = '<p class="note">No dashboard snapshot is bundled. Run <code>python -m scripts.export_snapshot</code>.</p>'
        return _page(body)
    a, tv = data["audience"], data["tv"]
    cards = [("Processed events", f"{a['events']:,}"), ("Unique viewers", f"{a['viewers']:,}"),
             ("Watch hours", f"{a['watch_seconds'] / 3600:,.2f}"), ("Playback errors", f"{a['errors']:,}"),
             ("Ad impressions", f"{a['ads']:,}")]
    parts = ['<div class="cards">' + "".join(f'<div class="card">{escape(k)}<b>{escape(v)}</b></div>' for k, v in cards) + "</div>",
             '<p class="note">Synthetic events, not real customer data or concurrent viewers.</p>',
             '<div class="grid"><div><h2>Programme popularity (unique viewers)</h2>' + _bars(a["programmes"], "programme", "viewers")
             + '</div><div><h2>Events by device</h2>' + _bars(a["devices"], "category", "events")
             + '</div><div><h2>Events by region</h2>' + _bars(a["regions"], "category", "events") + "</div></div>",
             "<h2>UK TV schedule (TVmaze)</h2>"]
    if tv["rows"]:
        parts += ['<div class="grid"><div><h3>Broadcasts by channel</h3>' + _bars(tv["channels"], "channel", "broadcasts")
                  + '</div><div><h3>Broadcasts by genre</h3>' + _bars(tv["genres"], "genre", "broadcasts") + "</div></div>",
                  _table(tv["rows"], ["airdate", "airtime", "channel", "programme", "episode", "genres"]),
                  '<p class="note">TVmaze supplies schedules and metadata only. Ratings are not audience viewing figures.</p>']
    else:
        parts.append('<p class="note">No UK schedule in this snapshot.</p>')
    parts.append(f'<p class="note">Snapshot generated {escape(data["generated_at"])} · '
                 '<a href="/docs">API documentation</a></p>')
    return _page("".join(parts))


def _page(body: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>Media Streaming Data Platform</title>'
            f'<style>{CSS}</style></head><body><main><h1>Media Streaming Data Platform</h1>'
            f'<p class="sub">Audience analytics &amp; UK TV schedule · snapshot view</p>{body}</main></body></html>')
