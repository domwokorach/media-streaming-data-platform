/* Media Streaming Data Platform dashboard. All data is rendered via DOM text nodes, never as markup. */
(() => {
'use strict';
const SECTIONS = [
  ['overview', 'Platform Overview', 'dashboard'], ['uk-tv', 'UK Television', 'tv'],
  ['streaming', 'Streaming Platforms', 'play_circle'], ['schedule', 'TV Schedule', 'calendar_month'],
  ['catalogue', 'Programme Catalogue', 'video_library'], ['audience', 'Audience Analytics', 'monitoring'],
  ['ingestion', 'Data Ingestion', 'cloud_sync'], ['monitoring', 'API Monitoring', 'speed'],
  ['quality', 'Data Quality', 'fact_check'], ['health', 'System Health', 'health_and_safety'],
];
const REFRESH_SECONDS = 60;
const $ = (s, r = document) => r.querySelector(s);
const COLORS = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)'];
const state = { page: {}, filters: {}, countdown: REFRESH_SECONDS, token: 0 };

/* ---------- helpers ---------- */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style') el.style.cssText = v; // CSSOM is allowed under a strict CSP
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
}
const icon = (name) => h('span', { class: 'material-symbols-outlined', 'aria-hidden': 'true' }, name);
const fmt = (n, d = 0) => (n == null ? '—' : Number(n).toLocaleString('en-GB', { maximumFractionDigits: d }));
const safeUrl = (u) => (typeof u === 'string' && /^https:\/\//.test(u) ? u : null);
function ago(sec) {
  if (sec == null) return 'never';
  if (sec < 90) return `${sec}s ago`;
  if (sec < 5400) return `${Math.round(sec / 60)} min ago`;
  return `${Math.round(sec / 3600)} h ago`;
}
function toast(msg, ok) {
  const t = h('div', { class: 'toast' + (ok ? ' ok' : ''), role: 'alert' }, msg);
  $('#toasts').append(t); setTimeout(() => t.remove(), 6000);
}
async function api(path, opts) {
  const res = await fetch('/api/v1' + path, { headers: { Accept: 'application/json', ...(opts && opts.headers) }, ...opts });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch { /* non-JSON error */ }
    const err = new Error(`${res.status}: ${typeof detail === 'string' ? detail : 'request failed'}`);
    err.status = res.status; throw err;
  }
  return res.json();
}
const qs = (o) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(o)) if (v !== '' && v != null) p.set(k, v); const s = p.toString(); return s ? '?' + s : ''; };
function skeleton(n = 4) { return h('div', { class: 'cards', 'aria-busy': 'true', 'aria-label': 'Loading' }, Array.from({ length: n }, () => h('div', { class: 'skel', style: 'height:84px' }))); }
const empty = (msg, ic = 'inbox') => h('div', { class: 'empty' }, icon(ic), msg);
const metric = (label, value, ic, sub) => h('div', { class: 'card metric' }, h('div', { class: 'label' }, icon(ic), label), h('b', {}, value), sub && h('small', {}, sub));
const note = (text, cls) => h('div', { class: 'notice ' + (cls || '') }, text);
const RATING_NOTE = 'Programme ratings are TVmaze community scores (0–10). They are not audience viewing figures.';

/* ---------- tooltip + charts ---------- */
const tip = $('#tip');
function tipOn(el, text) {
  el.addEventListener('mousemove', (e) => { tip.textContent = text; tip.hidden = false; tip.style.left = e.clientX + 12 + 'px'; tip.style.top = e.clientY + 12 + 'px'; });
  el.addEventListener('mouseleave', () => { tip.hidden = true; });
  el.setAttribute('tabindex', '0'); el.setAttribute('aria-label', text);
}
function hbars(rows, label, value, unit = '', onPick) {
  if (!rows || !rows.length) return empty('No data yet', 'bar_chart');
  const top = Math.max(...rows.map((r) => r[value] || 0)) || 1;
  return h('div', {}, rows.map((r, i) => {
    const fill = h('div', { class: 'fill' }); fill.style.width = (100 * (r[value] || 0) / top) + '%'; fill.style.background = COLORS[i % COLORS.length];
    const row = h('div', { class: 'hbar' }, h('span', { class: 'name', title: r[label] }, r[label]), h('div', { class: 'track' }, fill), h('span', { class: 'val' }, fmt(r[value], 1)));
    tipOn(row, `${r[label]}: ${fmt(r[value], 1)}${unit}`);
    if (onPick) { row.style.cursor = 'pointer'; row.addEventListener('click', () => onPick(r)); }
    return row;
  }));
}
function columns(rows, label, value) {
  if (!rows || !rows.length) return empty('No data yet', 'bar_chart');
  const top = Math.max(...rows.map((r) => r[value])) || 1;
  const cols = h('div', { class: 'cols' }, rows.map((r) => { const c = h('div', { class: 'col' }); c.style.height = (100 * r[value] / top) + '%'; tipOn(c, `${r[label]}:00 — ${r[value]} broadcasts`); return c; }));
  return h('div', {}, cols, h('div', { class: 'colax' }, rows.map((r) => h('span', {}, r[label]))));
}
function donut(rows, label, value) {
  if (!rows || !rows.length) return empty('No data yet', 'donut_large');
  const total = rows.reduce((a, r) => a + r[value], 0) || 1;
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('viewBox', '0 0 42 42'); svg.setAttribute('width', '150'); svg.setAttribute('height', '150'); svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', 'Distribution chart');
  let offset = 25;
  rows.forEach((r, i) => {
    const pct = 100 * r[value] / total;
    const c = document.createElementNS(NS, 'circle');
    for (const [k, v] of Object.entries({ cx: 21, cy: 21, r: 15.9155, fill: 'none', 'stroke-width': 7, 'stroke-dasharray': `${pct} ${100 - pct}`, 'stroke-dashoffset': offset })) c.setAttribute(k, v);
    c.style.stroke = COLORS[i % COLORS.length]; offset -= pct;
    tipOn(c, `${r[label]}: ${r[value]} (${pct.toFixed(1)}%)`); svg.append(c);
  });
  return h('div', { class: 'donut-wrap' }, svg, h('div', { class: 'legend' }, rows.map((r, i) => h('div', {}, h('i', { style: '' }), `${r[label]} (${r[value]})`)).map((el, i) => { el.firstChild.style.background = COLORS[i % COLORS.length]; return el; })));
}
const panel = (title, body, sub) => h('div', { class: 'card' }, h('h3', {}, title), sub && h('small', { style: 'color:var(--mute)' }, sub), body);
function table(cols, rows, empt = 'No rows') {
  if (!rows.length) return empty(empt, 'table_rows');
  return h('div', { class: 'table-wrap' }, h('table', {}, h('thead', {}, h('tr', {}, cols.map((c) => h('th', {}, c.h)))), h('tbody', {}, rows.map((r) => h('tr', {}, cols.map((c) => h('td', { class: c.wrap ? 'wrap' : '' }, c.f ? c.f(r) : (r[c.k] ?? '—'))))))));
}
function pager(total, limit, offset, go) {
  const page = Math.floor(offset / limit) + 1, pages = Math.max(1, Math.ceil(total / limit));
  return h('div', { class: 'pg' },
    h('button', { class: 'btn', disabled: offset <= 0, onclick: () => go(Math.max(0, offset - limit)) }, icon('chevron_left'), 'Previous'),
    `Page ${page} of ${pages} · ${fmt(total)} results`,
    h('button', { class: 'btn', disabled: offset + limit >= total, onclick: () => go(offset + limit) }, 'Next', icon('chevron_right')));
}
function field(label, input) { return h('label', {}, label, input); }
function select(name, options, value, onchange) {
  const s = h('select', { 'aria-label': name }, h('option', { value: '' }, 'All'), options.map((o) => h('option', { value: o }, o)));
  s.value = value || ''; s.addEventListener('change', () => onchange(s.value)); return s;
}
function poster(p, open) {
  const src = safeUrl(p.image);
  const img = h('div', { class: 'img' }, src ? h('img', { src, alt: `${p.programme_name} artwork`, loading: 'lazy', referrerpolicy: 'no-referrer' }) : icon('image_not_supported'));
  const b = h('button', { class: 'poster', onclick: () => open(p.programme_id) }, img, h('div', { class: 'body' }, h('b', {}, p.programme_name),
    h('small', {}, p.network || p.streaming_platform || 'Channel not listed'), h('div', {}, (p.genres || []).slice(0, 3).map((g) => h('span', { class: 'badge' }, g)),
      p.programme_rating != null && h('span', { class: 'badge', title: 'TVmaze community rating, not viewing figures' }, `★ ${p.programme_rating}`))));
  return b;
}
async function openProgramme(id) {
  const m = h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Programme detail' }, h('div', { class: 'box' }, skeleton(2)));
  const close = () => { m.remove(); document.removeEventListener('keydown', esc); };
  const esc = (e) => { if (e.key === 'Escape') close(); };
  m.addEventListener('click', (e) => { if (e.target === m) close(); }); document.addEventListener('keydown', esc);
  document.body.append(m);
  try {
    const p = await api(`/tv/programmes/${id}`); const src = safeUrl(p.image); const link = safeUrl(p.source_url);
    const box = $('.box', m); box.replaceChildren(
      h('div', { style: 'display:flex;justify-content:space-between;gap:8px' }, h('h2', { style: 'margin:0' }, p.programme_name), h('button', { class: 'icon-btn', 'aria-label': 'Close', onclick: close }, icon('close'))),
      h('div', { class: 'detail', style: 'margin-top:12px' }, src ? h('img', { src, alt: `${p.programme_name} artwork`, referrerpolicy: 'no-referrer' }) : h('div', {}),
        h('div', {}, h('p', {}, p.description || 'No description supplied by the source.'), h('dl', { class: 'kv' },
          ...[['Network', p.network], ['Streaming platform', p.streaming_platform], ['Country', p.country], ['Language', p.language], ['Status', p.programme_status], ['Genres', (p.genres || []).join(', ') || null], ['Runtime', p.runtime && `${p.runtime} min`], ['Rating (community)', p.programme_rating], ['Premiered', p.premiered], ['Last updated (UTC)', p.last_updated]].flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v ?? '—')])),
          link && h('p', {}, h('a', { href: link, target: '_blank', rel: 'noopener noreferrer' }, 'View on TVmaze')))),
      note(RATING_NOTE, 'info'),
      p.cast && p.cast.length ? h('div', {}, h('h3', {}, 'Cast'), h('div', { class: 'cast' }, p.cast.slice(0, 16).map((c) => h('span', { class: 'badge' }, `${c.person}${c.character ? ' as ' + c.character : ''}`)))) : null,
      h('h3', { style: 'margin-top:14px' }, `Upcoming scheduled broadcasts (${p.scheduled_episodes.length})`),
      table([{ h: 'Date', k: 'broadcast_date' }, { h: 'Time', k: 'broadcast_time' }, { h: 'Channel', k: 'channel' }, { h: 'Episode', f: (r) => r.episode_title || '—' }], p.scheduled_episodes, 'No scheduled broadcasts stored'),
      p.detail_source !== 'live' && note(`Live detail source: ${p.detail_source}. Episode/cast sections may be incomplete.`));
  } catch (e) { $('.box', m).replaceChildren(empty('Programme could not be loaded'), h('button', { class: 'btn', onclick: close }, 'Close')); toast(e.message); }
}

/* ---------- views ---------- */
const views = {};
views.overview = async (root) => {
  const s = await api('/analytics/summary'); const m = s.metrics;
  root.replaceChildren(
    h('div', { class: 'cards' },
      metric('Total TV programmes', fmt(m.total_programmes), 'movie'), metric('Scheduled episodes', fmt(m.scheduled_episodes), 'event', `${fmt(m.tv_episodes)} TV · ${fmt(m.streaming_episodes)} streaming`),
      metric('Active broadcast networks', fmt(m.active_networks), 'cell_tower'), metric('Streaming platforms', fmt(m.streaming_platforms), 'play_circle'),
      metric('Average programme rating', m.average_programme_rating == null ? '—' : `${m.average_programme_rating} / 10`, 'star', `Community score · ${fmt(m.rated_programmes)} rated`),
      metric('Upcoming broadcasts', fmt(m.upcoming_broadcasts), 'upcoming')),
    note(RATING_NOTE, 'info'),
    h('div', { class: 'grid2', style: 'margin-top:16px' },
      panel('Programme genre distribution', donut(s.genre_distribution.slice(0, 8), 'genre', 'programmes'), 'Programmes per genre (a programme may have several)'),
      panel('Broadcasts by hour (Europe/London)', columns(s.broadcasts_by_hour, 'hour', 'broadcasts')),
      panel('Top networks by scheduled episodes', hbars(s.networks.slice(0, 8), 'name', 'episodes')),
      panel('Streaming platforms', hbars(s.platforms.slice(0, 8), 'name', 'episodes'))),
    h('p', { class: 'note', style: 'color:var(--mute)' }, `Metrics calculated ${s.generated_at} (UTC) from stored TVmaze data.`));
};
async function scheduleView(root, kind, key) {
  const f = (state.filters[key] ||= { channel: '', date_from: '', date_to: '', genre: '', q: '', offset: 0 });
  const [networks, genres] = await Promise.all([api('/tv/networks'), api('/tv/genres')]);
  const chans = networks.items.filter((n) => n.kind === (kind === 'tv' ? 'tv' : 'streaming')).map((n) => n.name);
  const data = await api((kind === 'tv' ? '/tv/schedule' : '/tv/streaming') + qs({ [kind === 'tv' ? 'channel' : 'platform']: f.channel, date_from: f.date_from, date_to: f.date_to, genre: f.genre, q: f.q, limit: 25, offset: f.offset }));
  const redo = () => render();
  const set = (k) => (v) => { f[k] = v; f.offset = 0; redo(); };
  const date = (k, label) => { const i = h('input', { type: 'date', value: f[k], 'aria-label': label }); i.addEventListener('change', () => set(k)(i.value)); return field(label, i); };
  const search = h('input', { type: 'search', placeholder: 'Programme or episode', value: f.q, maxlength: 100 }); search.addEventListener('keydown', (e) => { if (e.key === 'Enter') set('q')(search.value.trim()); });
  const bar = h('div', { class: 'filters' }, field(kind === 'tv' ? 'Channel' : 'Platform', select('Channel', chans, f.channel, set('channel'))), date('date_from', 'From'), date('date_to', 'To'), field('Genre', select('Genre', genres.items.map((g) => g.genre), f.genre, set('genre'))), field('Search (Enter)', search),
    h('button', { class: 'btn', onclick: () => { state.filters[key] = null; redo(); } }, icon('filter_alt_off'), 'Reset'));
  const tbl = table([{ h: 'Date', k: 'broadcast_date' }, { h: 'Time', k: 'broadcast_time' }, { h: 'Channel', f: (r) => r.channel || '—' }, { h: 'Programme', wrap: true, f: (r) => h('a', { href: '#', onclick: (e) => { e.preventDefault(); openProgramme(r.programme_id); } }, r.programme_name || '—') },
    { h: 'Episode', wrap: true, f: (r) => [r.season != null && r.number != null ? `S${r.season}E${r.number} ` : '', r.episode_title || ''].join('') || '—' }, { h: 'Runtime', f: (r) => (r.runtime ? `${r.runtime} min` : '—') }, { h: 'Genres', f: (r) => (r.genres.join(', ') || '—') }], data.items, 'No broadcasts match these filters');
  const extra = kind === 'streaming' && data.platforms ? panel('Platforms in stored schedule', hbars(data.platforms.slice(0, 10), 'name', 'episodes')) : kind === 'tv' ? panel('Broadcasts per channel (stored schedule)', hbars(networks.items.filter((n) => n.kind === 'tv').slice(0, 10), 'name', 'episodes')) : null;
  root.replaceChildren(extra, bar, tbl, pager(data.total, 25, f.offset, (o) => { f.offset = o; redo(); }), h('p', { style: 'color:var(--mute);font-size:13px' }, `Times in ${data.timezone}. Source: ${data.source.notice}.`));
}
views['uk-tv'] = (root) => scheduleView(root, 'tv', 'uk');
views.streaming = (root) => scheduleView(root, 'streaming', 'stream');
views.schedule = async (root) => {
  const f = (state.filters.sched ||= { channel: '', date_from: '', date_to: '', genre: '', q: '', offset: 0 });
  const [networks, genres] = await Promise.all([api('/tv/networks'), api('/tv/genres')]);
  const data = await api('/tv/schedule' + qs({ ...f, limit: 30 }));
  const streaming = await api('/tv/streaming' + qs({ ...f, channel: undefined, platform: f.channel, limit: 30 }));
  const merged = [...data.items, ...streaming.items].sort((a, b) => (a.broadcast_utc || '').localeCompare(b.broadcast_utc || ''));
  const redo = () => render(); const set = (k) => (v) => { f[k] = v; f.offset = 0; redo(); };
  const date = (k, label) => { const i = h('input', { type: 'date', value: f[k] }); i.addEventListener('change', () => set(k)(i.value)); return field(label, i); };
  const search = h('input', { type: 'search', placeholder: 'Programme or episode', value: f.q, maxlength: 100 }); search.addEventListener('keydown', (e) => { if (e.key === 'Enter') set('q')(search.value.trim()); });
  root.replaceChildren(
    h('div', { class: 'filters' }, field('Channel / platform', select('Channel', networks.items.map((n) => n.name), f.channel, set('channel'))), date('date_from', 'From'), date('date_to', 'To'), field('Genre', select('Genre', genres.items.map((g) => g.genre), f.genre, set('genre'))), field('Search (Enter)', search), h('button', { class: 'btn', onclick: () => { state.filters.sched = null; redo(); } }, icon('filter_alt_off'), 'Reset')),
    table([{ h: 'Date', k: 'broadcast_date' }, { h: 'Time', k: 'broadcast_time' }, { h: 'Type', f: (r) => (r.schedule_kind === 'tv' ? 'TV' : 'Streaming') }, { h: 'Channel', f: (r) => r.channel || '—' }, { h: 'Programme', wrap: true, f: (r) => h('a', { href: '#', onclick: (e) => { e.preventDefault(); openProgramme(r.programme_id); } }, r.programme_name || '—') }, { h: 'Episode', wrap: true, f: (r) => r.episode_title || '—' }, { h: 'Runtime', f: (r) => (r.runtime ? `${r.runtime} min` : '—') }], merged, 'No broadcasts match these filters'),
    pager(Math.max(data.total, streaming.total), 30, f.offset, (o) => { f.offset = o; redo(); }), h('p', { style: 'color:var(--mute);font-size:13px' }, `Times in ${data.timezone}. Combined TV and streaming view of the stored schedule.`));
};
views.catalogue = async (root) => {
  const f = (state.filters.cat ||= { q: '', genre: '', network: '', status: '', sort: 'name', offset: 0 });
  const [networks, genres] = await Promise.all([api('/tv/networks'), api('/tv/genres')]);
  const data = await api('/tv/programmes' + qs({ ...f, limit: 24 }));
  const redo = () => render(); const set = (k) => (v) => { f[k] = v; f.offset = 0; redo(); };
  const search = h('input', { type: 'search', placeholder: 'Search programmes', value: f.q, maxlength: 100 }); search.addEventListener('keydown', (e) => { if (e.key === 'Enter') set('q')(search.value.trim()); });
  const sort = h('select', { 'aria-label': 'Sort' }, [['name', 'Name'], ['rating', 'Rating'], ['updated', 'Recently updated']].map(([v, l]) => h('option', { value: v }, l))); sort.value = f.sort; sort.addEventListener('change', () => set('sort')(sort.value));
  root.replaceChildren(
    h('div', { class: 'filters' }, field('Search (Enter)', search), field('Genre', select('Genre', genres.items.map((g) => g.genre), f.genre, set('genre'))), field('Network / platform', select('Network', networks.items.map((n) => n.name), f.network, set('network'))), field('Status', select('Status', ['Running', 'Ended', 'To Be Determined', 'In Development'], f.status, set('status'))), field('Sort', sort)),
    data.items.length ? h('div', { class: 'poster-grid' }, data.items.map((p) => poster(p, openProgramme))) : empty('No programmes match these filters', 'search_off'),
    pager(data.total, 24, f.offset, (o) => { f.offset = o; redo(); }), note(RATING_NOTE, 'info'));
};
views.audience = async (root) => {
  const [s, src, cat] = await Promise.all([api('/analytics/summary'), api('/analytics/audience-sources'), api('/tv/programmes?sort=rating&limit=10')]);
  root.replaceChildren(
    note('No audience viewing figures are available from the connected source. TVmaze supplies schedules and metadata only; no estimated or simulated figures are shown.', 'bad'),
    h('div', { class: 'cards' }, metric('Average programme rating', s.metrics.average_programme_rating ?? '—', 'star', 'TVmaze community score (0–10)'), metric('Rated programmes', fmt(s.metrics.rated_programmes), 'rate_review', `of ${fmt(s.metrics.total_programmes)}`), metric('Audience viewing figures', 'Not available', 'visibility_off', 'Needs BARB licence or published datasets')),
    h('h2', {}, 'Top-rated programmes (community rating, not viewers)'),
    table([{ h: 'Programme', wrap: true, f: (r) => h('a', { href: '#', onclick: (e) => { e.preventDefault(); openProgramme(r.programme_id); } }, r.programme_name) }, { h: 'Channel', f: (r) => r.network || r.streaming_platform || '—' }, { h: 'Community rating', f: (r) => (r.programme_rating ?? '—') }], cat.items.filter((p) => p.programme_rating != null), 'No rated programmes yet'),
    h('h2', {}, 'Audience data sources'),
    table([{ h: 'Dataset', wrap: true, k: 'name' }, { h: 'Source', k: 'provider' }, { h: 'Measurement type', wrap: true, k: 'measurement_type' }, { h: 'Refresh', wrap: true, k: 'refresh_frequency' }, { h: 'Classification', wrap: true, k: 'classification' }, { h: 'Viewing figures?', f: (r) => (r.provides_viewing_figures ? 'Yes (when implemented)' : 'No') }, { h: 'Status', f: (r) => r.status.replaceAll('_', ' ') }, { h: 'Licence / attribution', wrap: true, f: (r) => `${r.licence} — ${r.attribution}` }], src.datasets),
    h('p', { style: 'color:var(--mute);font-size:13px' }, src.notice));
};
views.ingestion = async (root) => {
  const [st, runs] = await Promise.all([api('/status'), api('/ingestion/runs?limit=20')]);
  const key = h('input', { type: 'password', placeholder: 'Operator API key', autocomplete: 'off', 'aria-label': 'Operator API key', value: sessionStorage.getItem('opkey') || '' });
  const btn = h('button', { class: 'btn primary' }, icon('cloud_sync'), 'Run refresh');
  btn.addEventListener('click', async () => {
    if (!key.value) return toast('Enter an operator API key. Public visitors have read-only access.');
    sessionStorage.setItem('opkey', key.value); btn.disabled = true;
    try { const r = await api('/ingestion/refresh', { method: 'POST', headers: { 'X-API-Key': key.value } }); toast(`Refresh ${r.status}: ${r.episodes ?? 0} episodes`, true); render(); }
    catch (e) { toast(e.status === 401 || e.status === 403 ? 'Not authorised: invalid or insufficient API key.' : e.message); }
    finally { btn.disabled = false; }
  });
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('Ingestion success rate', runs.success_rate == null ? '—' : `${runs.success_rate}%`, 'task_alt', `${runs.succeeded}/${runs.runs} recent runs`), metric('Last successful sync (UTC)', st.sync.last_successful_sync || 'never', 'sync', ago(st.sync.age_seconds)), metric('Refresh interval', `${Math.round(st.sync.refresh_interval_seconds / 60)} min`, 'schedule', st.sync.stale ? 'Data is stale' : 'Data is fresh')),
    h('h2', {}, 'Manual refresh (operators only)'), h('div', { class: 'filters' }, field('API key (kept in this tab only)', key), btn),
    h('h2', {}, 'Recent runs'),
    table([{ h: 'Run', k: 'run_id' }, { h: 'Started (UTC)', k: 'started_at' }, { h: 'Trigger', k: 'trigger' }, { h: 'Mode', k: 'mode' }, { h: 'Status', f: (r) => r.status }, { h: 'Programmes', k: 'programmes' }, { h: 'Episodes', k: 'episodes' }, { h: 'Rejected', k: 'rejected' }, { h: 'Duplicates skipped', k: 'duplicates' }, { h: 'Served from cache', f: (r) => (r.served_from_cache ? 'Yes' : 'No') }, { h: 'Error', wrap: true, f: (r) => r.error || '—' }], runs.items, 'No ingestion runs yet'));
};
views.monitoring = async (root) => {
  const st = await api('/status'); const u = st.upstream;
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('API availability', u.availability == null ? '—' : `${u.availability}%`, 'cloud_done', `${fmt(u.requests)} requests sampled`), metric('Avg latency', u.avg_latency_ms == null ? '—' : `${fmt(u.avg_latency_ms)} ms`, 'speed'), metric('p95 latency', u.p95_latency_ms == null ? '—' : `${fmt(u.p95_latency_ms)} ms`, 'timer'), metric('Failed requests', fmt(u.failed), 'error', 'Upstream calls to TVmaze'), metric('Cache hit / miss', `${st.cache.hits} / ${st.cache.misses}`, 'cached', `TTL ${st.cache.ttl_seconds}s`)),
    h('h2', {}, 'Recent upstream requests'),
    table([{ h: 'Time (UTC)', k: 'ts' }, { h: 'Endpoint', k: 'endpoint' }, { h: 'Status', f: (r) => r.status ?? r.error ?? '—' }, { h: 'Latency', f: (r) => `${fmt(r.latency_ms)} ms` }, { h: 'OK', f: (r) => (r.ok ? 'Yes' : 'No') }], st.recent_requests, 'No upstream requests recorded yet'),
    panel('Latency of recent requests (ms)', columns(st.recent_requests.slice().reverse().map((r, i) => ({ hour: String(i + 1), broadcasts: Math.round(r.latency_ms) })), 'hour', 'broadcasts')));
};
views.quality = async (root) => {
  const q = await api('/analytics/quality');
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('Programmes', fmt(q.programmes), 'movie'), metric('Episodes', fmt(q.episodes), 'event'), metric('Orphan episodes', fmt(q.orphan_episodes), 'link_off', 'Episodes without a programme'), metric('Episodes without air time', fmt(q.episodes_missing_airstamp), 'schedule'), metric('Possible duplicate names', fmt(q.possible_duplicate_names), 'content_copy')),
    note('Missing values are shown as missing; the platform never fabricates data. Completeness reflects what TVmaze publishes for these programmes.', 'info'),
    h('h2', {}, 'Field completeness (programmes)'), hbars(q.fields.filter((f) => f.completeness != null).map((f) => ({ field: f.field, completeness: f.completeness })), 'field', 'completeness', '%'));
};
views.health = async (root) => {
  const [hl, rd, st] = await Promise.all([api('/health'), api('/ready').catch((e) => ({ ready: false, database: e.message })), api('/status')]);
  const kv = (o) => h('dl', { class: 'kv' }, Object.entries(o).flatMap(([k, v]) => [h('dt', {}, k.replaceAll('_', ' ')), h('dd', {}, String(v))]));
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('Liveness', hl.status === 'ok' ? 'Healthy' : 'Unhealthy', 'favorite'), metric('Readiness', rd.ready ? 'Ready' : 'Not ready', 'database', `Database ${rd.database}`), metric('Overall status', st.status, 'health_and_safety'), metric('Uptime', `${Math.round(st.uptime_seconds / 60)} min`, 'timer', 'Current instance')),
    h('div', { class: 'grid2', style: 'margin-top:16px' }, panel('Configuration (non-secret)', kv(st.config)), panel('Upstream', kv({ provider: st.upstream.provider, state: st.upstream.state, last_request: st.upstream.last_request_at || '—' }))),
    note('Serverless instances are ephemeral: each instance has its own local store and in-memory cache, refreshed from TVmaze on demand and by the scheduled job.', 'info'));
};

/* ---------- shell ---------- */
let current = 'overview';
async function render(auto) {
  const id = SECTIONS.some((s) => s[0] === current) ? current : 'overview';
  const root = $('#main'); const token = ++state.token;
  $('#title').textContent = SECTIONS.find((s) => s[0] === id)[1];
  document.title = `${$('#title').textContent} · Media Streaming Data Platform`;
  document.querySelectorAll('#nav a').forEach((a) => (a.getAttribute('href') === '#/' + id ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  if (!auto) root.replaceChildren(skeleton(6), h('div', { class: 'skel', style: 'height:240px;margin-top:16px' }));
  const scroll = window.scrollY; const buf = h('div'); $('#auto').classList.add('spin');
  try { await views[id](buf); if (token === state.token) { root.replaceChildren(...buf.childNodes); if (auto) window.scrollTo(0, scroll); setConn(true); } }
  catch (e) { if (token !== state.token) return; setConn(false); toast(`Could not load data: ${e.message}`); if (!auto || !root.children.length) root.replaceChildren(empty('Data is unavailable right now. Showing nothing rather than guessing.', 'cloud_off'), h('button', { class: 'btn', onclick: () => render() }, icon('refresh'), 'Retry')); }
  finally { $('#auto').classList.remove('spin'); state.countdown = REFRESH_SECONDS; refreshChrome(); }
}
function setConn(ok) { const c = $('#conn'); c.firstChild.className = 'dot ' + (ok ? 'ok' : 'bad'); c.lastChild.textContent = ok ? 'API connected' : 'API unreachable'; }
async function refreshChrome() {
  try {
    const st = await api('/status'); const c = $('#conn'); const map = { connected: ['ok', 'TVmaze connected'], degraded: ['warn', 'TVmaze degraded'], unknown: ['warn', 'No upstream calls yet'], disabled: ['warn', 'TVmaze disabled'] };
    const [cls, txt] = map[st.upstream.state] || map.unknown; c.firstChild.className = 'dot ' + cls; c.lastChild.textContent = txt;
    $('#sync').lastChild.textContent = st.sync.last_successful_sync ? `Synced ${ago(st.sync.age_seconds)}${st.sync.stale ? ' (stale)' : ''}` : 'Never synced';
    $('#sync').title = `Last successful synchronisation (UTC): ${st.sync.last_successful_sync || 'never'}`;
  } catch { setConn(false); }
}
function init() {
  const nav = $('#nav');
  SECTIONS.forEach(([id, label, ic]) => nav.append(h('a', { href: '#/' + id }, icon(ic), label)));
  const route = () => { current = location.hash.replace(/^#\//, '') || 'overview'; $('#sidebar').classList.remove('open'); render(); };
  window.addEventListener('hashchange', route);
  $('#menu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));
  $('#reload').addEventListener('click', () => render());
  const theme = $('#theme');
  const apply = (t) => { document.documentElement.dataset.theme = t; theme.firstChild.textContent = t === 'dark' ? 'light_mode' : 'dark_mode'; };
  apply(localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));
  theme.addEventListener('click', () => { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('theme', t); apply(t); });
  setInterval(() => { if (document.hidden) return; state.countdown -= 1; $('#auto').lastChild.textContent = `${state.countdown}s`; if (state.countdown <= 0) render(true); }, 1000);
  route();
}
init();
})();
