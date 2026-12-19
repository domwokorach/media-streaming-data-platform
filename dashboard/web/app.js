/* Media Streaming Data Platform dashboard. All data is rendered via DOM text nodes, never as markup. */
(() => {
'use strict';
const U = window.UI;
const { h, icon, fmt, compact } = U;
let shell = null;
const REFRESH_SECONDS = 30;     // dashboard auto-refresh; the server polls YouTube every 60 s on its own schedule
const $ = (s, r = document) => r.querySelector(s);
const state = { filters: {}, countdown: REFRESH_SECONDS, token: 0, status: null, args: [] };
const RATING_NOTE = 'Programme ratings are TVmaze community scores (0–10). They are not audience viewing figures.';
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/* ---------- global filters (persisted) ---------- */
const F = Object.assign({ preset: 'last_30_days', start: '', end: '', granularity: 'day', compare: true, demo: false, channel: '', region: '' },
  (() => { try { return JSON.parse(localStorage.getItem('filters') || '{}'); } catch { return {}; } })());
const saveF = () => localStorage.setItem('filters', JSON.stringify(F));
const qs = (o) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(o)) if (v !== '' && v != null) p.set(k, v); const s = p.toString(); return s ? '?' + s : ''; };
const fq = (extra) => qs({ preset: F.start && F.end ? 'custom' : F.preset, start_date: F.preset === 'custom' ? F.start : '', end_date: F.preset === 'custom' ? F.end : '',
  granularity: F.granularity, compare: F.compare, demo: F.demo ? 'true' : '', channel_id: F.channel, region: F.region, ...extra });

/* ---------- helpers ---------- */
const safeUrl = (u) => (typeof u === 'string' && /^https:\/\//.test(u) ? u : null);
function ago(sec) { if (sec == null) return 'never'; if (sec < 90) return `${sec}s ago`; if (sec < 5400) return `${Math.round(sec / 60)} min ago`; return `${Math.round(sec / 3600)} h ago`; }
function toast(msg, ok) { U.Toast(msg, ok ? 'ok' : 'err'); }
async function api(path, opts) {
  const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 25000);       // a hung request must end in a visible error, never an endless "Connecting"
  let res;
  try { res = await fetch('/api/v1' + path, { headers: { Accept: 'application/json', ...(opts && opts.headers) }, signal: ctl.signal, ...opts }); }
  catch (e) { throw e.name === 'AbortError' ? new Error('The request timed out') : e; }
  finally { clearTimeout(timer); }
  if (!res.ok) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = Array.isArray(j.detail) ? j.detail.map((d) => d.msg).join('; ') : j.detail || detail; } catch { /* non-JSON error */ }
    const err = new Error(`${res.status}: ${detail}`); err.status = res.status; throw err;
  }
  return res.json();
}
const skeleton = (n) => U.LoadingSkeleton(n);
const empty = (m, i) => U.EmptyState(m, i);
const note = (t, c) => U.Notice(t, c);
const isChart = (b) => b && b.nodeType === 1 && (b.__opts || b.querySelector('svg.chart, svg.map, svg.donut, .hbar, svg'));
function panel(title, body, sub) {
  if (body && body.__opts) { const o = body.__opts; return U.ChartCard({ title, subtitle: sub, labels: o.labels, series: o.series, zoomable: true, build: (l, sr) => U.SeriesChart({ ...o, labels: l, series: sr }) }); }
  if (isChart(body)) return U.ChartCard({ title, subtitle: sub, node: body, csv: body.__csv });
  return h('div', { class: 'card' }, h('h3', {}, title), sub && h('small', { style: 'color:var(--mute)' }, sub), body);
}
const table = (cols, rows, e) => U.DataTable(cols, rows, e);
const pager = (t, l, o, go) => U.Pager(t, l, o, go);
const metric = (label, value, ic, sub) => h('div', { class: 'card metric' }, h('div', { class: 'label' }, icon(ic), label), h('b', {}, value), sub && h('small', {}, sub));
const provRow = (prov) => h('div', { class: 'provs' }, prov.map((p) => U.SourceBadge(p.source, p.classification, p.updated_at)));
function envelopeNotes(res) {
  const out = [];
  if (res.notice) out.push(note(res.notice, 'bad'));
  out.push(h('div', { class: 'meta' }, h('small', { style: 'color:var(--mute)' }, `Range ${res.range.start_date} → ${res.range.end_date} (${res.timezone}, ${res.range.days} days)` +
    (res.previous_range ? ` · compared with ${res.previous_range.start_date} → ${res.previous_range.end_date}` : '')), provRow(res.provenance)));
  return out;
}
const exportBtn = (dataset) => U.ExportButton((fmtName) => `/api/v1/analytics/export${fq({ dataset, format: fmtName })}`);
const pct = (v) => (v == null ? 'N/A' : `${v > 0 ? '+' : ''}${v}%`);
function kpi(label, value, ic, sub) { return metric(label, value, ic, sub); }
function audienceNote(d) {
  return d.audience_available ? null : note('No audience measurement data is available for this selection. Audience figures are shown as N/A rather than estimated. ' +
    'Import BARB data (admin) or, for demonstration only, enable Demo Mode.', 'info');
}

/* ---------- programme dialog ---------- */
async function openProgramme(id) {
  const body = h('div', {}, skeleton(2));
  const dlg = U.Modal({ title: 'Programme details', content: body });
  try {
    const p = await api(`/tv/programmes/${id}`); const src = safeUrl(p.image); const link = safeUrl(p.source_url);
    dlg.root.querySelector('h2').textContent = p.programme_name;
    body.replaceChildren(
      (p.network || p.streaming_platform) && h('p', { style: 'margin:0 0 8px' }, U.WithLogo(p.network || p.streaming_platform, { size: 'rank', kind: p.streaming_platform ? 'streaming' : 'tv' })),
      h('div', { class: 'detail', style: 'margin-top:12px' }, src ? h('img', { src, alt: `${p.programme_name} artwork`, referrerpolicy: 'no-referrer' }) : h('div', {}),
        h('div', {}, h('p', {}, p.description || 'No description supplied by the source.'), h('dl', { class: 'kv' },
          ...[['Network', p.network], ['Streaming platform', p.streaming_platform], ['Country', p.country], ['Language', p.language], ['Status', p.programme_status], ['Genres', (p.genres || []).join(', ') || null], ['Runtime', p.runtime && `${p.runtime} min`], ['Rating (community)', p.programme_rating], ['Premiered', p.premiered], ['Last updated (UTC)', p.last_updated]].flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v ?? 'N/A')])),
          h('p', { class: 'toolbar' }, h('a', { class: 'btn primary', href: `#/programme/${id}`, onclick: () => dlg.close && dlg.close() }, icon('open_in_full'), 'Open full programme page'), link && h('a', { class: 'btn', href: link, target: '_blank', rel: 'noopener noreferrer' }, 'View on TVmaze')))),
      note(RATING_NOTE, 'info'),
      p.cast && p.cast.length ? h('div', {}, h('h3', {}, 'Cast'), h('div', { class: 'cast' }, p.cast.slice(0, 16).map((c) => h('span', { class: 'badge' }, `${c.person}${c.character ? ' as ' + c.character : ''}`)))) : null,
      h('h3', { style: 'margin-top:14px' }, `Scheduled broadcasts (${p.scheduled_episodes.length})`),
      table([{ h: 'Date', k: 'broadcast_date' }, { h: 'Time', k: 'broadcast_time' }, { h: 'Channel', k: 'channel' }, { h: 'Episode', f: (r) => r.episode_title || 'N/A' }], p.scheduled_episodes, 'No scheduled broadcasts stored'),
      p.detail_source !== 'live' && note(`Live detail source: ${p.detail_source}. Episode/cast sections may be incomplete.`));
  } catch (e) { body.replaceChildren(U.ErrorState({ title: 'Programme could not be loaded', message: e.message })); }
}
const poster = (p) => U.ProgrammeCard(p, openProgramme);
const link = (r) => h('a', { href: '#', onclick: (e) => { e.preventDefault(); openProgramme(r.programme_id); } }, r.programme_name || r.name || 'N/A');

/* ---------- views ---------- */
const views = {};
const seriesLabels = (pts) => pts.map((p) => p.bucket);
function trendChart(res, key, name, unit) {
  const d = res.data, pts = d.points;
  const series = [{ name, values: pts.map((p) => p[key]) }];
  if (res.previous_range && key === 'broadcasts') series.push({ name: 'Previous period', values: pts.map((p) => p.previous_broadcasts) });
  return U.AudienceLineChart(seriesLabels(pts), series, unit);
}

views.overview = async (root) => {
  const res = await api('/analytics/overview' + fq());
  const d = res.data, trend = await api('/analytics/trends' + fq());
  const ch = await api('/analytics/channels' + fq({ limit: 8 }));
  const pv = await api('/providers');
  const PRIMARY = ['total_viewers', 'avg_daily_viewers', 'peak_viewers', 'uk_population', 'population_reach', 'tv_channels', 'platforms', 'broadcasts', 'viewing_hours', 'freshness', 'api_availability', 'ingestion_success'];
  const byId = Object.fromEntries(d.cards.map((m) => [m.id, m]));
  const cards = PRIMARY.filter((id) => byId[id]).map((id) => U.MetricCard(byId[id], F.compare));
  const more = d.cards.filter((m) => !PRIMARY.includes(m.id)).map((m) => U.MetricCard(m, F.compare));
  root.replaceChildren(h('div', { class: 'page-head' }, h('div', {}, h('h2', {}, 'UK television and streaming overview'),
    h('p', {}, 'Schedules, channels and population from real sources. Audience measurements appear only when a measurement source supplies them; otherwise they show N/A.')),
    h('div', { class: 'toolbar' }, h('button', { class: 'btn', onclick: () => render() }, icon('refresh'), 'Refresh'), exportBtn('trends'))),
    ...envelopeNotes(res), h('div', { class: 'cards' }, cards), U.ProvidersStrip(pv.providers),
    more.length ? h('details', { class: 'more-metrics' }, h('summary', {}, `Additional metrics (${more.length})`), h('div', { class: 'cards', style: 'margin-top:12px' }, more)) : null,
    note(RATING_NOTE, 'info'), audienceNote({ audience_available: d.cards.some((c) => c.id === 'avg_daily_viewers' && c.available) }),
    h('div', { class: 'grid2', style: 'margin-top:16px' },
      panel('Scheduled broadcasts over time', U.SeriesChart({ type: 'area', labels: trend.data.points.map((p) => p.bucket), series: [{ name: 'Broadcasts', values: trend.data.points.map((p) => p.value) }], label: 'Broadcast trend' }), `By ${F.granularity}`),
      panel('Programme genre distribution', U.Doughnut(d.genres, 'genre', 'broadcasts'), 'Broadcasts per genre in the selected period'),
      panel('Broadcasts by hour (Europe/London)', U.SeriesChart({ type: 'bar', labels: d.hour_profile.map((x) => String(x.hour).padStart(2, '0')), series: [{ name: 'Broadcasts', values: d.hour_profile.map((x) => x.broadcasts) }], label: 'Hourly profile' })),
      panel('Top TV channels by scheduled broadcasts', U.ChannelBarChart(ch.data.items, 'name', 'broadcasts', '', (r) => { location.hash = '#/channels'; }))),
    h('p', { class: 'note', style: 'color:var(--mute)' }, `Scheduled hours (airtime, not viewing): ${fmt(d.scheduled_hours, 1)}${F.compare ? ` · previous ${fmt(d.previous_scheduled_hours, 1)}` : ''} · stored schedule covers ${d.coverage.first || 'N/A'} to ${d.coverage.last || 'N/A'}.`),
    exportBtn('trends'));
};

views.channels = async (root) => {
  const f = (state.filters.ch ||= { search: '', sort: 'broadcasts', selected: [], offset: 0, broadcaster: '' });
  const [res0, all, bc] = await Promise.all([api('/analytics/channels' + fq({ search: f.search, sort: f.sort, limit: 12, offset: f.offset })), api('/analytics/channels' + fq({ limit: 500 })), api('/analytics/broadcasters' + fq())]);
  // Broadcaster filter: group membership comes from the server's brand map (one source of truth).
  const inGroup = (c) => !f.broadcaster || U.brandState.channels[c.name] === f.broadcaster;
  let res = res0;
  if (f.broadcaster) { const fl = all.data.items.filter((c) => inGroup(c) && (!f.search || c.name.toLowerCase().includes(f.search.toLowerCase()))); res = { ...res0, data: { ...res0.data, items: fl.slice(f.offset, f.offset + 12), total: fl.length } }; }
  const redo = () => render();
  const sel = f.selected;
  const sort = h('select', { 'aria-label': 'Sort channels' }, [['broadcasts', 'Scheduled broadcasts'], ['programmes', 'Programmes'], ['name', 'Name'], ['audience', 'Audience']].map(([v, l]) => h('option', { value: v }, l)));
  sort.value = f.sort; sort.addEventListener('change', () => { f.sort = sort.value; f.offset = 0; redo(); });
  const noSchedule = (bc.provenance || []).some((p) => p.id === 'tvmaze-schedule' && p.available === false);      // period has no stored schedule: show N/A, not zero
  const bcards = h('div', { class: 'broadcaster-grid' }, bc.data.items.map((b) => U.BroadcasterCard(b, (x) => { f.broadcaster = f.broadcaster === x.id ? '' : x.id; f.offset = 0; redo(); }, f.broadcaster === b.id, { noData: noSchedule })));
  const sourceOnce = h('small', { class: 'attr' }, 'Source: TVmaze (live API metadata). Audience figures are N/A unless a real measurement source supplies them.');
  const scatter = panel('Programmes vs scheduled broadcasts (per channel)', U.Scatter({ points: all.data.items.map((c) => ({ x: c.programmes, y: c.broadcasts, label: c.name })), xLabel: 'Programmes', yLabel: 'Scheduled broadcasts', label: 'Channels' }), 'Schedule relationship: how many broadcasts each distinct programme gets. Not an audience measure.');
  const parts = [h('h2', { style: 'margin-top:0' }, 'Broadcasters'), bcards, sourceOnce, bc.data.note && h('small', { style: 'color:var(--mute)' }, bc.data.note), U.brandState.enabled && h('small', { class: 'attr' }, U.brandState.attribution + ' ' + (U.brandState.scope_note || '')),
    h('h2', {}, 'Channels'), U.BroadcasterSelector(bc.data.items, f.broadcaster, (v) => { f.broadcaster = v; f.offset = 0; redo(); }, 'Filter channels by broadcaster'),
    ...envelopeNotes(res), U.FilterPanel(U.SearchInput(f.search, 'Search channels', (v) => { f.search = v; f.offset = 0; redo(); }), h('label', { class: 'fgroup' }, icon('sort'), sort), exportBtn('channels')),
    res.data.logo_note && h('small', { style: 'color:var(--mute)' }, res.data.logo_note),
    note(`Channels are discovered from the schedule (${all.data.total} found). Names are never taken from a fixed list.`, 'info'),
    audienceNote(res.data),
    U.ChannelSelector(all.data.items.filter(inGroup).slice(0, 40), sel, (next) => { f.selected = next; redo(); }),
  ];
  if (sel.length >= 2) {
    const details = await Promise.all(sel.map((id) => api(`/analytics/channels/${id}` + fq({ granularity: 'day' })).catch(() => null)));
    const ok = details.filter(Boolean);
    const dates = [...new Set(ok.flatMap((d) => d.data.daily.map((x) => x.date)))].sort();
    parts.push(panel('Channel comparison — scheduled broadcasts per day', U.SeriesChart({ type: 'line', labels: dates, series: ok.map((d) => ({ name: d.data.channel.name, values: dates.map((dt) => (d.data.daily.find((x) => x.date === dt) || {}).broadcasts ?? 0) })), label: 'Channel comparison' })),
      table([{ h: 'Channel', sort: (r) => r.name, f: (r) => U.WithLogo(r.name, { size: 'table', kind: r.kind }) }, { h: 'Broadcasts', f: (r) => fmt(r.broadcasts) }, { h: 'Programmes', f: (r) => fmt(r.programmes) }, { h: 'Scheduled hours', f: (r) => fmt(r.scheduled_hours, 1) }, { h: 'Audience share', f: (r) => (r.audience_share_pct == null ? 'N/A' : r.audience_share_pct + '%') }], ok.map((d) => d.data.channel)));
  } else parts.push(note('Select two or more channels above to compare them.'));
  parts.push(scatter, res.data.items.length ? h('div', { class: 'chgrid' }, res.data.items.map((c) => U.ChannelCard(c, openChannel, sel.includes(c.channel_id)))) : empty('No channels match these filters', 'live_tv'),
    pager(res.data.total, 12, f.offset, (o) => { f.offset = o; redo(); }),
    h('h2', {}, 'Channel ranking'), table([{ h: '#', f: (r) => r.rank, sort: (r) => r.rank }, { h: 'Channel', f: (r) => U.WithLogo(r.name, { kind: r.kind }), sort: (r) => r.name }, { h: 'Broadcasts', f: (r) => fmt(r.broadcasts), sort: (r) => r.broadcasts },
      { h: 'Change', f: (r) => (r.previous_broadcasts ? pct(Math.round(1000 * (r.broadcasts - r.previous_broadcasts) / r.previous_broadcasts) / 10) : 'N/A') },
      { h: 'Programmes', f: (r) => fmt(r.programmes), sort: (r) => r.programmes }, { h: 'Avg runtime (min)', f: (r) => fmt(r.avg_runtime_minutes, 1) },
      { h: 'Audience viewers', f: (r) => fmt(r.audience_viewers) }, { h: 'Audience share', f: (r) => (r.audience_share_pct == null ? 'N/A' : r.audience_share_pct + '%') }], all.data.items, 'No channels'));
  root.replaceChildren(...parts.filter(Boolean));
};
async function openChannel(c) {
  const res = await api(`/analytics/channels/${c.channel_id}` + fq({ granularity: 'day' })).catch((e) => { toast(e.message); return null; });
  if (!res) return;
  const d = res.data;
  U.Drawer({ title: c.name, content: h('div', {}, h('p', { style: 'margin:0 0 8px' }, U.WithLogo(c.name, { size: 'rank', kind: c.kind })),
    ...envelopeNotes(res),
    h('div', { class: 'grid2' }, panel('Daily scheduled broadcasts', U.SeriesChart({ type: 'bar', labels: d.daily.map((x) => x.date), series: [{ name: 'Broadcasts', values: d.daily.map((x) => x.broadcasts) }] })),
      panel('Peak viewing periods (scheduled hour)', U.SeriesChart({ type: 'bar', labels: d.hour_profile.map((x) => String(x.hour).padStart(2, '0')), series: [{ name: 'Broadcasts', values: d.hour_profile.map((x) => x.broadcasts) }] }))),
    d.audience_available ? null : note('No audience measurement supplied for this channel: audience, share and viewing duration are N/A.', 'info')) });
}

views.weekly = async (root) => {
  const res = await api('/analytics/weekly' + fq({ granularity: 'day' }));
  const d = res.data, wd = d.weekdays, peakDay = [...wd].sort((a, b) => b.broadcasts - a.broadcasts)[0];
  const stacked = d.stacked_channels;
  root.replaceChildren(...envelopeNotes(res), audienceNote(d),
    h('div', { class: 'cards' }, kpi('Scheduled broadcasts', fmt(d.totals.broadcasts), 'event', F.compare ? `Week-over-week ${pct(d.totals.change_pct)}` : null),
      kpi('Scheduled hours', fmt(d.totals.scheduled_hours, 1), 'schedule', 'Airtime, not viewing'), kpi('Weekly viewing hours', d.totals.viewing_hours == null ? 'N/A' : fmt(d.totals.viewing_hours, 1), 'visibility', 'From an audience source only'),
      kpi('Peak day (schedule)', peakDay && peakDay.broadcasts ? peakDay.name : 'N/A', 'bolt', peakDay ? `${fmt(peakDay.broadcasts)} broadcasts` : null), kpi('Peak audience day', d.peak_audience_bucket || 'N/A', 'groups')),
    h('div', { class: 'grid2', style: 'margin-top:16px' },
      panel('Daily broadcasts vs previous week (line)', trendChart(res, 'broadcasts', 'This week', '')),
      panel('Scheduled hours by weekday (vertical bar)', U.SeriesChart({ type: 'bar', labels: wd.map((x) => x.name.slice(0, 3)), series: [{ name: 'Scheduled hours', values: wd.map((x) => x.scheduled_hours) }], unit: ' h' })),
      panel('Broadcasts by channel and day (stacked bar)', U.SeriesChart({ type: 'stacked-bar', labels: d.bucket_keys.map((k) => k.slice(5)), series: stacked.map((s) => ({ name: s.channel, values: s.values })) })),
      panel('Daily viewing activity (area)', d.audience_available ? U.ViewingAreaChart(seriesLabels(d.points), [{ name: 'Average audience', values: d.points.map((p) => p.average_audience) }]) : U.ViewingAreaChart(seriesLabels(d.points), [{ name: 'Scheduled hours', values: d.points.map((p) => p.scheduled_hours) }], ' h'), d.audience_available ? 'Audience source: ' + d.audience_classification : 'Scheduled hours shown because no audience data is available')),
    h('h2', {}, 'Weekly channel rankings'), table([{ h: 'Channel', k: 'channel' }, { h: 'Broadcasts', f: (r) => fmt(r.broadcasts) }, { h: 'Programmes', f: (r) => fmt(r.programmes) }, { h: 'Scheduled hours', f: (r) => fmt(r.minutes / 60, 1) }], d.channel_ranking), exportBtn('trends'));
};

function monthNav(year, month, set) {
  return h('div', { class: 'months', role: 'group', 'aria-label': 'Month' }, h('button', { class: 'btn', onclick: () => set(year - 1, month) }, icon('chevron_left'), String(year - 1)),
    MONTHS.map((m, i) => h('button', { class: 'chip' + (i + 1 === month ? ' on' : ''), 'aria-pressed': String(i + 1 === month), onclick: () => set(year, i + 1) }, m)),
    h('button', { class: 'btn', onclick: () => set(year + 1, month) }, String(year + 1), icon('chevron_right')));
}
function setMonth(y, m) { const last = new Date(Date.UTC(y, m, 0)).getUTCDate(); const p = (n) => String(n).padStart(2, '0'); Object.assign(F, { preset: 'custom', start: `${y}-${p(m)}-01`, end: `${y}-${p(m)}-${p(last)}` }); saveF(); drawFilters(); render(); }
views.monthly = async (root) => {
  const res = await api('/analytics/monthly' + fq({ granularity: 'day' }));
  const d = res.data, start = res.range.start_date, y = +start.slice(0, 4), mo = +start.slice(5, 7);
  const wk = d.weekly;
  root.replaceChildren(h('p', { style: 'color:var(--mute)' }, 'Choose a month (January–December) or use the global date range.'), monthNav(y, mo, setMonth), ...envelopeNotes(res), audienceNote(d),
    h('div', { class: 'cards' }, kpi('Scheduled broadcasts', fmt(d.totals.broadcasts), 'event', F.compare ? `Month-over-month ${pct(d.totals.change_pct)}` : null), kpi('Scheduled hours', fmt(d.totals.scheduled_hours, 1), 'schedule'),
      kpi('Monthly viewing hours', d.totals.viewing_hours == null ? 'N/A' : fmt(d.totals.viewing_hours, 1), 'visibility')),
    h('div', { class: 'grid2', style: 'margin-top:16px' },
      panel('Daily activity (area)', U.ViewingAreaChart(seriesLabels(d.points), [{ name: d.audience_available ? 'Average audience' : 'Broadcasts', values: d.points.map((p) => (d.audience_available ? p.average_audience : p.broadcasts)) }])),
      panel('Top channels by day (multi-series line)', U.AudienceLineChart(d.bucket_keys.map((k) => k.slice(5)), d.stacked_channels.map((s) => ({ name: s.channel, values: s.values })))),
      panel('Weekly aggregation: this vs previous period (grouped bar)', U.SeriesChart({ type: 'grouped-bar', labels: wk.map((p) => p.bucket.slice(5)), series: [{ name: 'This period', values: wk.map((p) => p.broadcasts) }, { name: 'Previous', values: wk.map((p) => p.previous_broadcasts) }] })),
      panel('Calendar heatmap — scheduled broadcasts', U.CalendarHeatmap(d.heatmap))),
    h('div', { class: 'grid2' }, panel('Channel share of scheduled broadcasts', U.MarketShareChart(d.market_share.schedule_share.slice(0, 8), 'channel', 'broadcasts'), d.market_share.schedule_share_note),
      panel('Channel market share (audience)', d.market_share.audience_available ? U.MarketShareChart(d.market_share.audience_share, 'channel', 'average_audience') : empty('Audience share is N/A: no measurement source', 'pie_chart'))),
    h('h2', {}, 'Most-scheduled programmes'), table([{ h: 'Programme', f: link }, { h: 'Broadcasts', f: (r) => fmt(r.broadcasts) }, { h: 'Community rating', f: (r) => r.rating ?? 'N/A' }], d.popular_programmes, 'No programmes in this month'),
    h('small', { style: 'color:var(--mute)' }, 'Ranked by scheduled broadcasts. Programme performance by audience needs an audience source.'), exportBtn('trends'));
};

views.yearly = async (root) => {
  const yr = +(F.preset === 'custom' && F.start ? F.start.slice(0, 4) : new Date().getFullYear());
  const setYear = (y) => { Object.assign(F, { preset: 'custom', start: `${y}-01-01`, end: `${y}-12-31`, granularity: 'month' }); saveF(); drawFilters(); render(); };
  const res = await api('/analytics/yearly' + fq({ granularity: 'month', year: F.preset === 'custom' ? yr : '' }));
  const d = res.data, year = +res.range.start_date.slice(0, 4);
  const sel = h('select', { 'aria-label': 'Year' }, Array.from({ length: 8 }, (_, i) => new Date().getFullYear() - i).map((y) => h('option', { value: y }, y))); sel.value = year; sel.addEventListener('change', () => setYear(+sel.value));
  root.replaceChildren(h('label', { class: 'fgroup' }, icon('event'), 'Year ', sel), ...envelopeNotes(res), audienceNote(d), d.seasonal_note && note(d.seasonal_note, 'info'),
    h('div', { class: 'cards' }, kpi('Scheduled broadcasts', fmt(d.totals.broadcasts), 'event', F.compare ? `Year-over-year ${pct(d.totals.change_pct)}` : null), kpi('Scheduled hours', fmt(d.totals.scheduled_hours, 1), 'schedule'),
      kpi('Annual viewing hours', d.totals.viewing_hours == null ? 'N/A' : fmt(d.totals.viewing_hours, 1), 'visibility'), kpi('Busiest month', d.peak_schedule_bucket || 'N/A', 'bolt')),
    h('div', { class: 'grid2', style: 'margin-top:16px' },
      panel('Annual trend (line)', U.AudienceLineChart(d.months.map((m) => m.name), [{ name: String(year), values: d.months.map((m) => m.broadcasts) }])),
      panel('Monthly broadcasts (bar)', U.SeriesChart({ type: 'bar', labels: d.months.map((m) => m.name), series: [{ name: String(year), values: d.months.map((m) => m.broadcasts) }] })),
      panel('Channels by month (stacked area)', U.ViewingAreaChart(d.bucket_keys.map((k) => MONTHS[+k.slice(5, 7) - 1] || k), d.stacked_channels.map((s) => ({ name: s.channel, values: s.values })), '', true)),
      panel('Year-over-year comparison', U.SeriesChart({ type: 'grouped-bar', labels: d.months.map((m) => m.name), series: [{ name: String(year), values: d.months.map((m) => m.broadcasts) }, { name: String(year - 1), values: d.months.map((m) => m.previous_year_broadcasts ?? null) }] }))),
    h('h2', {}, 'Annual channel performance'), table([{ h: 'Channel', k: 'channel' }, { h: 'Broadcasts', f: (r) => fmt(r.broadcasts) }, { h: 'Programmes', f: (r) => fmt(r.programmes) }, { h: 'Scheduled hours', f: (r) => fmt(r.minutes / 60, 1) }], d.channel_ranking), exportBtn('trends'));
};

views.population = async (root) => {
  const f = (state.filters.pop ||= { age: '', nation: '' });
  const age = f.age ? { age_group: f.age } : {};
  const [pop, dem, reg, geo] = await Promise.all([api('/analytics/population' + fq(age)), api('/analytics/demographics' + fq(age)), api('/analytics/regions' + fq(age)), fetch('/assets/uk-countries.geojson').then((r) => r.json())]);
  const ageSel = h('select', { 'aria-label': 'Age group' }, h('option', { value: '' }, 'All ages (4+)'), ['4-15', '16-24', '25-34', '35-44', '45-54', '55-64', '65+'].map((a) => h('option', { value: a }, a)));
  ageSel.value = f.age; ageSel.addEventListener('change', () => { f.age = ageSel.value; render(); });
  if (!pop.data.available) { root.replaceChildren(...envelopeNotes(pop), note(pop.data.note, 'info')); return; }
  const nations = pop.data.nations, uk = pop.data.united_kingdom;
  const val = (n) => (f.age ? n.age_groups[f.age] : n.total);
  const byCode = Object.fromEntries(nations.map((n) => [n.code, val(n)]));
  const reach = pop.data.estimated_reach;
  root.replaceChildren(...envelopeNotes(pop), h('div', { class: 'filters' }, h('label', { class: 'fgroup' }, icon('group'), ageSel)),
    h('div', { class: 'cards' }, kpi('Total UK population', fmt(uk && uk.total), 'public', `ONS mid-${pop.data.reference.year} estimate`), kpi(f.age ? `Population aged ${f.age}` : 'Population (all ages)', fmt(uk && (f.age ? uk.age_groups[f.age] : uk.total)), 'groups'),
      kpi('Estimated television audience reach', reach.available ? 'See below' : 'N/A', 'tv', 'Needs measured reach by nation. Published minutes of viewing are on Reported UK Viewing'), kpi('Unique viewers', 'N/A', 'person', 'Not additive; needs an audience source'),
      kpi('Average daily audience', dem.data.audience_available ? 'See demographics' : 'N/A', 'trending_up')),
    note(reach.available ? 'Reach percentages use only a measured reach and the ONS population for the same nation and age band.' : reach.note, 'info'),
    h('div', { class: 'grid2', style: 'margin-top:16px' },
      panel('Population by nation (choropleth)', U.PopulationMap(geo, byCode, 'people', (p) => toast(`${p.name}: ${fmt(byCode[p.code])} people`, true)), 'Shaded by population; source ONS'),
      panel('Population distribution (bar)', U.ChannelBarChart(nations.map((n) => ({ name: n.name, value: val(n) })), 'name', 'value', ' people')),
      panel('Age profile of the UK population (doughnut)', U.Doughnut(Object.entries(uk.age_groups).map(([k, v]) => ({ age: k, value: v })), 'age', 'value')),
      panel('Audience demographics by age group', dem.data.audience_available ? U.DemographicsChart(dem.data.audience_by_age, 'age_group', 'average_audience') : empty('Audience by age is N/A: no source supplied it', 'diversity_3'), dem.data.note)),
    h('div', { class: 'grid2' }, panel('Regional audience distribution', reg.data.audience_available ? U.ChannelBarChart(reg.data.audience_by_region, 'region', 'average_audience') : empty('Regional audience is N/A: no source supplied it', 'map')),
      panel('Population reach', reach.available ? U.ProgressBars(reach.items.map((i) => ({ label: `${i.region} ${i.age_group}`, v: i.reach_pct })), 'label', 'v', 100) : empty('Reach % is N/A: no comparable measured reach', 'percent'))),
    h('h2', {}, 'Population by nation and age band'), table([{ h: 'Nation', k: 'name' }, { h: 'Total', f: (n) => fmt(n.total) }, ...['4-15', '16-24', '25-34', '35-44', '45-54', '55-64', '65+'].map((a) => ({ h: a, f: (n) => fmt(n.age_groups[a]) }))], [uk, ...nations]),
    h('small', { style: 'color:var(--mute)' }, `Source: ${pop.data.reference.dataset} (${pop.data.reference.edition}). ${pop.data.reference.note}. Under-4s are excluded from age bands to match the BARB 4+ universe.`));
};

async function scheduleView(root, kind) {
  const f = (state.filters[kind] ||= { channel: '', genre: '', q: '', offset: 0 });
  const rng = await api('/analytics/range' + fq());
  const r = rng.range;
  const [networks, genres, chans] = await Promise.all([api('/tv/networks'), api('/tv/genres'), api('/analytics/channels' + fq({ limit: 15 }))]);
  const inBroadcaster = (n) => !f.broadcaster || U.brandState.channels[n] === f.broadcaster;
  const names = networks.items.filter((n) => n.kind === (kind === 'uk-tv' ? 'tv' : 'streaming')).map((n) => n.name).filter(inBroadcaster);
  const data = await api((kind === 'uk-tv' ? '/tv/schedule' : '/tv/streaming') + qs({ [kind === 'uk-tv' ? 'channel' : 'platform']: f.channel, date_from: r.start_date, date_to: r.end_date, genre: f.genre, q: f.q, limit: 25, offset: f.offset }));
  const redo = () => render(); const set = (k) => (v) => { f[k] = v; f.offset = 0; redo(); };
  const setBroadcaster = (id) => { f.broadcaster = id; if (f.channel && id && U.brandState.channels[f.channel] !== id) f.channel = ''; f.offset = 0; redo(); };   // a channel from another broadcaster is dropped
  const sel = (label, opts, val, cb) => { const s = h('select', { 'aria-label': label }, h('option', { value: '' }, 'All'), opts.map((o) => h('option', { value: o }, o))); s.value = val || ''; s.addEventListener('change', () => cb(s.value)); return h('label', { class: 'fgroup' }, label, s); };
  const streaming = kind === 'streaming' ? await api('/analytics/streaming' + fq()) : null;
  const extra = kind === 'uk-tv' ? panel('Broadcasts per TV channel (selected period)', U.ChannelBarChart(chans.data.items, 'name', 'broadcasts')) :
    panel('Platforms in selected period', U.ChannelBarChart(streaming.data.platforms.slice(0, 12), 'name', 'broadcasts'));
  const rank = streaming && streaming.data.rankings;
  root.replaceChildren(h('small', { style: 'color:var(--mute)' }, `Selected range: ${r.start_date} → ${r.end_date} (${rng.timezone})`), extra,
    rank && panel('Netflix UK Top 10 (popularity ranking — not viewer counts)', rank.available ? table([{ h: 'Week', k: 'week' }, { h: 'Category', k: 'category' }, { h: 'Rank', k: 'rank' }, { h: 'Title', k: 'title' }, { h: 'Season', f: (r) => (r.season_title || '').split(': ').slice(1).join(': ') || '—' }, { h: 'Weeks in Top 10', k: 'weeks_in_top10' }], rank.items.slice(0, 20)) : empty('Rankings not loaded yet (operator: refresh rankings)', 'leaderboard'), rank.notice),
    kind === 'uk-tv' ? U.BroadcasterSelector(Object.values(U.brandState.broadcasters), f.broadcaster, setBroadcaster, 'Filter channels by broadcaster') : '',
    U.FilterPanel(sel(kind === 'uk-tv' ? 'Channel' : 'Platform', names, f.channel, set('channel')), sel('Genre', genres.items.map((g) => g.genre), f.genre, set('genre')), U.SearchInput(f.q, 'Programme or episode', (v) => set('q')(v)),
      h('button', { class: 'btn', onclick: () => { state.filters[kind] = null; redo(); } }, icon('filter_alt_off'), 'Reset')),
    table([{ h: 'Date', k: 'broadcast_date' }, { h: 'Time', k: 'broadcast_time' }, { h: 'Channel', sort: (x) => x.channel || '', f: (x) => (x.channel ? U.WithLogo(x.channel, { size: 'table', kind: x.schedule_kind === 'streaming' ? 'streaming' : 'tv' }) : 'N/A') }, { h: 'Programme', wrap: true, f: link }, { h: 'Episode', wrap: true, f: (x) => [x.season != null && x.number != null ? `S${x.season}E${x.number} ` : '', x.episode_title || ''].join('') || 'N/A' },
      { h: 'Runtime', f: (x) => (x.runtime ? `${x.runtime} min` : 'N/A') }, { h: 'Genres', f: (x) => x.genres.join(', ') || 'N/A' }], data.items, 'No broadcasts in this range. Try a wider date range or backfill history.'),
    pager(data.total, 25, f.offset, (o) => { f.offset = o; redo(); }), h('p', { style: 'color:var(--mute);font-size:13px' }, `Times in ${data.timezone}. ${data.source.notice}.`));
}
views['uk-tv'] = (root) => scheduleView(root, 'uk-tv');
views.streaming = (root) => scheduleView(root, 'streaming');
views.schedule = async (root) => {
  const f = (state.filters.sched ||= { channel: '', genre: '', q: '', offset: 0 });
  const rng = await api('/analytics/range' + fq()); const r = rng.range;
  const [networks, genres, cov] = await Promise.all([api('/tv/networks'), api('/tv/genres'), api(`/tvmaze/schedule/coverage?start=${r.start_date}&end=${r.end_date}`).catch(() => null)]);
  const base = { date_from: r.start_date, date_to: r.end_date, genre: f.genre, q: f.q, limit: 30, offset: f.offset };
  const [tv, st] = await Promise.all([api('/tv/schedule' + qs({ ...base, channel: f.channel })), api('/tv/streaming' + qs({ ...base, platform: f.channel }))]);
  const merged = [...tv.items, ...st.items].sort((a, b) => (a.broadcast_utc || '').localeCompare(b.broadcast_utc || ''));
  const redo = () => render(); const set = (k) => (v) => { f[k] = v; f.offset = 0; redo(); };
  const sel = (label, opts, val, cb) => { const s = h('select', { 'aria-label': label }, h('option', { value: '' }, 'All'), opts.map((o) => h('option', { value: o }, o))); s.value = val || ''; s.addEventListener('change', () => cb(s.value)); return h('label', { class: 'fgroup' }, label, s); };
  root.replaceChildren(h('small', { style: 'color:var(--mute)' }, `Selected range: ${r.start_date} → ${r.end_date} (${rng.timezone})`), cov && cov.data.state !== 'complete' ? state.covNote(cov.data, cov.meta) : null,
    U.FilterPanel(sel('Channel / platform', networks.items.map((n) => n.name), f.channel, set('channel')), sel('Genre', genres.items.map((g) => g.genre), f.genre, set('genre')), U.SearchInput(f.q, 'Programme or episode', set('q')),
      h('button', { class: 'btn', onclick: () => { state.filters.sched = null; redo(); } }, icon('filter_alt_off'), 'Reset'), exportBtn('schedule')),
    table([{ h: 'Date', k: 'broadcast_date' }, { h: 'Time', k: 'broadcast_time' }, { h: 'Type', f: (x) => (x.schedule_kind === 'tv' ? 'TV' : 'Streaming') }, { h: 'Channel', sort: (x) => x.channel || '', f: (x) => (x.channel ? U.WithLogo(x.channel, { size: 'table', kind: x.schedule_kind === 'streaming' ? 'streaming' : 'tv' }) : 'N/A') }, { h: 'Programme', wrap: true, f: link }, { h: 'Episode', wrap: true, f: (x) => x.episode_title || 'N/A' }, { h: 'Runtime', f: (x) => (x.runtime ? `${x.runtime} min` : 'N/A') }], merged, 'No broadcasts in this range'),
    pager(Math.max(tv.total, st.total), 30, f.offset, (o) => { f.offset = o; redo(); }), h('p', { style: 'color:var(--mute);font-size:13px' }, `Times in ${tv.timezone}. Combined TV and streaming view of the stored schedule.`));
};
views.catalogue = async (root) => {
  const f = (state.filters.cat ||= { q: '', genre: '', network: '', status: '', sort: 'name', offset: 0 });
  const [networks, genres] = await Promise.all([api('/tv/networks'), api('/tv/genres')]);
  const data = await api('/tv/programmes' + qs({ ...f, limit: 24 }));
  const redo = () => render(); const set = (k) => (v) => { f[k] = v; f.offset = 0; redo(); };
  const sel = (label, opts, val, cb) => { const s = h('select', { 'aria-label': label }, h('option', { value: '' }, 'All'), opts.map((o) => h('option', { value: o }, o))); s.value = val || ''; s.addEventListener('change', () => cb(s.value)); return h('label', { class: 'fgroup' }, label, s); };
  const sort = h('select', { 'aria-label': 'Sort' }, [['name', 'Name'], ['rating', 'Rating'], ['updated', 'Recently updated']].map(([v, l]) => h('option', { value: v }, l))); sort.value = f.sort; sort.addEventListener('change', () => set('sort')(sort.value));
  root.replaceChildren(U.FilterPanel(U.SearchInput(f.q, 'Search programmes', set('q')), sel('Genre', genres.items.map((g) => g.genre), f.genre, set('genre')), sel('Network', networks.items.map((n) => n.name), f.network, set('network')),
    sel('Status', ['Running', 'Ended', 'To Be Determined', 'In Development'], f.status, set('status')), h('label', { class: 'fgroup' }, 'Sort', sort)),
    data.items.length ? h('div', { class: 'poster-grid' }, data.items.map(poster)) : empty('No programmes match these filters', 'search_off'),
    pager(data.total, 24, f.offset, (o) => { f.offset = o; redo(); }), note(RATING_NOTE + ' The catalogue is not date-filtered.', 'info'));
};
views.audience = async (root) => {
  const [res, src] = await Promise.all([api('/analytics/audience' + fq()), api('/analytics/audience-sources')]);
  const d = res.data;
  root.replaceChildren(...envelopeNotes(res),
    note('TVmaze supplies schedules and metadata only. Real audience figures need BARB (public datasets imported by an administrator, or a licensed API). Nothing is estimated.', 'bad'),
    h('div', { class: 'cards' }, kpi('Reach (unique viewers)', d.reach == null ? 'N/A' : compact(d.reach), 'groups', d.reach_note), kpi('Viewing hours', d.totals.viewing_hours == null ? 'N/A' : fmt(d.totals.viewing_hours, 1), 'visibility'), kpi('Scheduled hours (airtime)', fmt(d.totals.scheduled_hours, 1), 'schedule', 'Not viewing')),
    audienceNote(d),
    d.audience_available ? h('div', { class: 'grid2' }, panel('Average audience trend', U.AudienceLineChart(seriesLabels(d.points), [{ name: 'Average audience', values: d.points.map((p) => p.average_audience) }])),
      panel('Viewing hours', U.ViewingAreaChart(seriesLabels(d.points), [{ name: 'Viewing hours', values: d.points.map((p) => p.viewing_hours) }], ' h'))) : null,
    h('h2', {}, 'Audience data sources'),
    table([{ h: 'Dataset', wrap: true, k: 'name' }, { h: 'Source', k: 'provider' }, { h: 'Measurement type', wrap: true, k: 'measurement_type' }, { h: 'Refresh', wrap: true, k: 'refresh_frequency' }, { h: 'Classification', wrap: true, k: 'classification' },
      { h: 'Viewing figures?', f: (r) => (r.provides_viewing_figures ? 'Yes (when data supplied)' : 'No') }, { h: 'Status', f: (r) => r.status.replaceAll('_', ' ') }, { h: 'Rows loaded', f: (r) => fmt(r.rows_loaded) }, { h: 'Licence / attribution', wrap: true, f: (r) => `${r.licence} — ${r.attribution}` }], d.datasets),
    h('p', { style: 'color:var(--mute);font-size:13px' }, src.notice), note(RATING_NOTE, 'info'));
};
const ID_BY_NAME = { BBC: 'bbc', ITV: 'itv', 'Channel 4': 'channel4', 'Channel 5': 'channel5', Sky: 'sky' };   // 'Others' is not a broadcaster: no logo
views['reported-audience'] = async (root) => {
  const year = state.filters.reportedAudienceYear || 2025;
  const data = await api('/audience/reported' + qs({ year }));
  const select = h('select', { 'aria-label': 'Reporting year' }, data.available_years.map((y) => h('option', { value: String(y) }, String(y))));
  select.value = String(data.period.year);
  select.addEventListener('change', () => { state.filters.reportedAudienceYear = Number(select.value); render(); });
  const source = h('a', { href: data.source.url, target: '_blank', rel: 'noopener' }, 'Ofcom Media Nations 2026');
  root.replaceChildren(
    note('Official published statistics — not live viewer counts. No provider credentials or demo mode required.', 'info'),
    U.FilterPanel(h('label', { class: 'fgroup' }, 'Reporting year', select)),
    h('p', { class: 'sub' }, data.geography, ' · ', data.population, ' · ', data.scope,
      ' · Report published ', data.source.published_date),
    h('div', { class: 'cards' },
      metric('Reporting period', String(data.period.year), 'calendar_month', 'Full calendar year'),
      metric('Measurement provider', data.source.measurement_provider, 'fact_check', 'Published by Ofcom'),
      metric('Measurement unit', 'Minutes/day', 'schedule', 'Per person, annual average')),
    panel('Viewing time by broadcaster', U.SeriesChart({ type: 'grouped-bar',
      labels: data.broadcasters.map((b) => ({ 'Channel 4': 'Ch 4', 'Channel 5': 'Ch 5', 'Others': 'Other' }[b.name] || b.name)),
      series: [{ name: 'Linear (live + recorded)', values: data.broadcasters.map((b) => b.linear_minutes) },
        { name: 'BVoD (on-demand)', values: data.broadcasters.map((b) => b.bvod_minutes) }],
      unit: ' min/day' }), 'Average daily minutes per person, ages 4+'),
    table([{ h: 'Broadcaster group', sort: (b) => b.name, f: (b) => (U.brandState.broadcasters[ID_BY_NAME[b.name]] ? U.WithLogo(b.name, { size: 'table' }) : b.name) }, { h: 'Linear (min/day)', k: 'linear_minutes' },
      { h: 'BVoD (min/day)', k: 'bvod_minutes' }], data.broadcasters),
    data.categories ? panel('UK viewing by service type', U.ChannelBarChart(data.categories, 'name', 'minutes', ' min/day'),
      '2025 published averages, not concurrent viewers') : note('Service-type breakdown is included for 2025 only.', 'info'),
    data.categories ? table([{ h: 'Service type', k: 'name', wrap: true }, { h: 'Minutes per day', k: 'minutes' }], data.categories) : null,
    h('section', { class: 'card' }, h('h3', {}, 'Source and methodology'),
      h('p', {}, 'Source: ', data.source.measurement_provider, ' as-viewed; ', source, ', figures 11 and 21.'),
      h('p', {}, h('a', { href: data.source.figures.broadcasters, target: '_blank', rel: 'noopener' }, 'Broadcaster data (figure 21)'), ' · ',
        h('a', { href: data.source.figures.categories, target: '_blank', rel: 'noopener' }, 'Service type data (figure 11)')),
      h('ul', {}, data.notes.map((n) => h('li', {}, n))),
      h('p', {}, 'Snapshot update: manually checked when new reports are published.')));
};
views.ingestion = async (root) => {
  const [st, runs] = await Promise.all([api('/status'), api('/ingestion/runs?limit=20')]);
  const key = h('input', { type: 'password', placeholder: 'Operator API key', autocomplete: 'off', 'aria-label': 'Operator API key', value: U.Auth.key() });
  const act = (label, path, ic) => { const b = h('button', { class: 'btn primary' }, icon(ic), label);
    b.addEventListener('click', async () => {
      if (!key.value) return toast('Enter an operator API key. Public visitors have read-only access.');
      U.Auth.set(key.value); b.disabled = true;
      try { const r = await api(path, { method: 'POST', headers: { 'X-API-Key': key.value } }); toast(`${label}: ${r.status}${r.episodes != null ? ` (${r.episodes} episodes)` : r.rows != null ? ` (${r.rows} rows)` : ''}`, true); render(); }
      catch (e) { toast(e.status === 401 || e.status === 403 ? 'Not authorised: invalid or insufficient API key.' : e.message); } finally { b.disabled = false; } });
    return b; };
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('Ingestion success rate', runs.success_rate == null ? 'N/A' : `${runs.success_rate}%`, 'task_alt', `${runs.succeeded}/${runs.runs} recent runs`), metric('Last successful sync (London)', st.sync.last_successful_sync ? U.londonDateTime(st.sync.last_successful_sync) : 'never', 'sync', ago(st.sync.age_seconds)), metric('Refresh interval', `${Math.round(st.sync.refresh_interval_seconds / 60)} min`, 'schedule', st.sync.stale ? 'Data is stale' : 'Data is fresh')),
    h('h2', {}, 'Manual refresh (operators only)'), h('div', { class: 'filters' }, h('label', {}, 'API key (kept in this tab only)', key), act('Run refresh', '/ingestion/refresh', 'cloud_sync'), act('Load ONS population', '/ingestion/population/refresh', 'groups'), act('Load Netflix rankings', '/ingestion/rankings/refresh', 'leaderboard')),
    h('h2', {}, 'Recent runs'),
    table([{ h: 'Run', k: 'run_id' }, { h: 'Started (London)', f: (r) => U.londonDateTime(r.started_at) }, { h: 'Trigger', k: 'trigger' }, { h: 'Mode', k: 'mode' }, { h: 'Status', f: (r) => r.status }, { h: 'Programmes', k: 'programmes' }, { h: 'Episodes', k: 'episodes' }, { h: 'Rejected', k: 'rejected' }, { h: 'Duplicates skipped', k: 'duplicates' }, { h: 'Served from cache', f: (r) => (r.served_from_cache ? 'Yes' : 'No') }, { h: 'Error', wrap: true, f: (r) => r.error || 'N/A' }], runs.items, 'No ingestion runs yet'));
};
views.monitoring = async (root) => {
  const st = await api('/status'); const u = st.upstream;
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('API availability', u.availability == null ? 'N/A' : `${u.availability}%`, 'cloud_done', `${fmt(u.requests)} requests sampled`), metric('Avg latency', u.avg_latency_ms == null ? 'N/A' : `${fmt(u.avg_latency_ms)} ms`, 'speed'), metric('p95 latency', u.p95_latency_ms == null ? 'N/A' : `${fmt(u.p95_latency_ms)} ms`, 'timer'), metric('Failed requests', fmt(u.failed), 'error', 'Upstream calls to TVmaze'), metric('Cache hit / miss', `${st.cache.hits} / ${st.cache.misses}`, 'cached', `TTL ${st.cache.ttl_seconds}s`)),
    h('h2', {}, 'Recent upstream requests'),
    table([{ h: 'Time (UTC)', k: 'ts' }, { h: 'Endpoint', k: 'endpoint' }, { h: 'Status', f: (r) => r.status ?? r.error ?? 'N/A' }, { h: 'Latency', f: (r) => `${fmt(r.latency_ms)} ms` }, { h: 'OK', f: (r) => (r.ok ? 'Yes' : 'No') }], st.recent_requests, 'No upstream requests recorded yet'),
    panel('Latency of recent requests (ms)', U.SeriesChart({ type: 'bar', labels: st.recent_requests.slice().reverse().map((_, i) => String(i + 1)), series: [{ name: 'Latency', values: st.recent_requests.slice().reverse().map((r) => Math.round(r.latency_ms)) }], unit: ' ms' })));
};
views.quality = async (root) => {
  const q = await api('/analytics/quality');
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('Programmes', fmt(q.programmes), 'movie'), metric('Episodes', fmt(q.episodes), 'event'), metric('Orphan episodes', fmt(q.orphan_episodes), 'link_off', 'Episodes without a programme'), metric('Episodes without air time', fmt(q.episodes_missing_airstamp), 'schedule'), metric('Possible duplicate names', fmt(q.possible_duplicate_names), 'content_copy')),
    note('Missing values are shown as missing; the platform never fabricates data. Completeness reflects what TVmaze publishes for these programmes.', 'info'),
    h('h2', {}, 'Field completeness (programmes)'), U.ChannelBarChart(q.fields.filter((x) => x.completeness != null).map((x) => ({ field: x.field, completeness: x.completeness })), 'field', 'completeness', '%'),
    ...(await catalogueQuality()));
};
async function catalogueQuality() {
  try {
    const s = await api('/tvmaze/sync/status'); const c = s.counts, cv = s.coverage;
    return [h('h2', {}, 'Schedule data coverage'), h('div', { class: 'cards' }, metric('Schedule days ingested', fmt(cv.complete), 'event_available', cv.first ? `${cv.first} to ${cv.last}` : 'None yet'), metric('Failed schedule days', fmt(cv.failed), 'event_busy', 'Retried on the next run'), metric('People held', fmt(c.tv_people), 'groups'), metric('Credits held', fmt(c.tv_credits), 'theater_comedy'), metric('Catalogue episodes', fmt(c.tv_show_episodes), 'format_list_numbered')),
      note('A date with no coverage has not been fetched yet. It does not mean nothing was broadcast, and the dashboard never reports it as zero.', 'info')];
  } catch { return []; }
}
views.health = async (root) => {
  const [hl, rd, st, pv] = await Promise.all([api('/health'), api('/ready').catch((e) => ({ ready: false, database: e.message })), api('/status'), api('/providers')]);
  const kv = (o) => h('dl', { class: 'kv' }, Object.entries(o).flatMap(([k, v]) => [h('dt', {}, k.replaceAll('_', ' ')), h('dd', {}, String(v))]));
  root.replaceChildren(
    h('div', { class: 'cards' }, metric('Liveness', hl.status === 'ok' ? 'Healthy' : 'Unhealthy', 'favorite'), metric('Readiness', rd.ready ? 'Ready' : 'Not ready', 'database', `Database ${rd.database}`), metric('Overall status', st.status, 'health_and_safety'), metric('Uptime', `${Math.round(st.uptime_seconds / 60)} min`, 'timer', 'Current instance')),
    h('div', { class: 'grid2', style: 'margin-top:16px' }, panel('Configuration (non-secret)', kv(st.config)), panel('Upstream', kv({ provider: st.upstream.provider, state: st.upstream.state, last_request: st.upstream.last_request_at || 'N/A' }))),
    U.BrandHealthCard(), h('h2', {}, 'Data providers'), h('p', { class: 'sub' }, pv.note), h('div', { class: 'cards provgrid' }, pv.providers.map(U.ProviderCard)),
    note('Serverless instances are ephemeral: each instance has its own local store and in-memory cache, refreshed from TVmaze on demand and by the scheduled job.', 'info'));
};

/* ---------- shell ---------- */
let current = 'overview';
const FILTERED = new Set(['overview', 'channels', 'weekly', 'monthly', 'yearly', 'population', 'uk-tv', 'streaming', 'schedule', 'audience', 'broadcasters', 'streaming-schedule']);
const CHANNEL_FILTER = new Set(['overview', 'weekly', 'monthly', 'yearly', 'audience']);
const REGION_FILTER = new Set(['overview', 'population', 'audience']);
const isMobile = () => !matchMedia('(min-width:768px)').matches;
const PRESET_LABEL = { today: 'Today', yesterday: 'Yesterday', this_week: 'This week', last_week: 'Last week', this_month: 'This month', last_month: 'Last month', last_30_days: 'Last 30 days', last_90_days: 'Last 90 days', this_year: 'This year', last_year: 'Last year', custom: 'Custom range' };
function filterControls(upd) {
  const demoOk = state.status && state.status.config.demo_mode_available;
  const cmp = h('input', { type: 'checkbox' }); cmp.checked = F.compare; cmp.addEventListener('change', () => upd({ compare: cmp.checked }));
  const demo = h('input', { type: 'checkbox' }); demo.checked = F.demo; demo.addEventListener('change', () => upd({ demo: demo.checked }));
  const out = [U.DateRangePicker(F, upd), h('span', { class: 'fgroup', title: 'How the charts bucket the selected date range (separate from the range itself)' }, h('small', {}, 'Group by'), U.PeriodSelector(F.granularity, (g) => upd({ granularity: g })))];
  if (CHANNEL_FILTER.has(current) && state.channelList) {
    const sel = h('select', { 'aria-label': 'Channel' }, h('option', { value: '' }, 'All channels'), state.channelList.map((c) => h('option', { value: c.channel_id }, c.name)));
    sel.value = F.channel; sel.addEventListener('change', () => upd({ channel: sel.value })); const chosen = state.channelList.find((c) => c.channel_id === F.channel); out.push(h('label', { class: 'fgroup' }, icon('live_tv'), chosen ? U.BrandLogo(chosen.name, { size: 'filter', kind: chosen.kind }) : null, sel));
  }
  if (REGION_FILTER.has(current)) {
    const sel = h('select', { 'aria-label': 'Region' }, h('option', { value: '' }, 'All UK'), [['england', 'England'], ['scotland', 'Scotland'], ['wales', 'Wales'], ['northern-ireland', 'Northern Ireland']].map(([v, l]) => h('option', { value: v }, l)));
    sel.value = F.region; sel.addEventListener('change', () => upd({ region: sel.value })); out.push(h('label', { class: 'fgroup' }, icon('map'), sel));
  }
  out.push(h('label', { class: 'tog' }, cmp, 'Compare with previous period'));
  out.push(h('button', { class: 'btn', type: 'button', onclick: () => render() }, icon('refresh'), 'Refresh'));
  if (demoOk) out.push(h('label', { class: 'tog', title: 'Shows clearly labelled synthetic audience figures' }, demo, icon('science'), 'Demo Mode (synthetic)'));
  return out;
}
function drawFilters() {
  const bar = $('#filters'); const show = FILTERED.has(current) && !REACT_ROUTES.has(current);   // React pages carry their own period picker
  bar.hidden = !show; if (!show) { bar.replaceChildren(); $('#banner').replaceChildren(); return; }
  const upd = (patch) => { Object.assign(F, patch); if (patch.preset && patch.preset !== 'custom') { F.start = ''; F.end = ''; } saveF(); drawFilters(); render(); };
  const demoOk = state.status && state.status.config.demo_mode_available;
  if (isMobile()) {   // mobile: one compact button that opens the filters in a bottom sheet
    const label = F.start && F.end ? `${F.start} → ${F.end}` : PRESET_LABEL[F.preset] || F.preset;
    bar.replaceChildren(h('button', { class: 'btn', 'aria-haspopup': 'dialog', onclick: () => { const sheetUpd = (patch) => { sheet.close(); upd(patch); }; const body = h('div', { class: 'stack sheet-body' }, ...filterControls(sheetUpd)); const sheet = U.BottomSheet({ title: 'Filters', content: body }); } },
      icon('tune'), label, ' · ', F.granularity));
  } else bar.replaceChildren(...filterControls(upd));
  $('#banner').replaceChildren(...(F.demo && demoOk ? [h('div', { class: 'banner-demo', role: 'status' }, 'DEMO MODE: audience figures are synthetic demonstration data, not real measurements.')] : []));
}
/* ---------- React pages (frontend/, built to /assets/react). Loaded on first use; the vanilla view below remains the fallback. ---------- */
if (/[?&]embed=1\b/.test(location.search)) document.documentElement.classList.add('embed');      // hosted inside the React shell: chrome hidden (see shell.css)
const LEGACY = /[?&]legacy=1\b/.test(location.search);       // ?legacy=1 serves the original vanilla views (used by the layout e2e suite)
const REACT_ROUTES = LEGACY ? new Set() : new Set(['overview', 'schedule', 'catalogue', 'channels', 'streaming', 'broadcasters', 'monitoring', 'ingestion', 'quality', 'workspace']);
let reactReady = null;
function loadReact() {
  return (reactReady ||= new Promise((resolve, reject) => {
    document.head.append(h('link', { rel: 'stylesheet', href: '/assets/react/style.css' }));
    const s = h('script', { type: 'module', src: '/assets/react/bridge.js' });
    const timer = setTimeout(() => { reactReady = null; reject(new Error('React bundle timed out')); }, 15000);      // never hang on a missing bundle: the vanilla view takes over
    window.addEventListener('msdp-react-ready', () => { clearTimeout(timer); resolve(); }, { once: true });
    s.addEventListener('error', () => { clearTimeout(timer); reactReady = null; reject(new Error('React bundle unavailable')); });
    document.head.append(s);
  }));
}
async function mountReact(id, root, token) {
  try { await loadReact(); } catch { return false; }
  if (token !== state.token) return true;       // a newer navigation superseded this one
  $('#banner').replaceChildren(); window.MsdpReact.mount(root, id); setConn(true); refreshChrome(); state.countdown = REFRESH_SECONDS;
  return true;
}
window.addEventListener('msdp-filters-saved', (e) => { Object.assign(F, e.detail); });
async function render(auto) {
  const known = U.navFind(current); const id = known ? current : 'overview'; const root = $('#main'); const token = ++state.token;
  shell.setActive(id);
  if (REACT_ROUTES.has(id)) { if (auto) return; if (await mountReact(id, root, token)) return; }       // React owns these pages and refreshes itself
  else if (window.MsdpReact) window.MsdpReact.unmount(root);
  if (!auto) root.replaceChildren(skeleton(6), h('div', { class: 'skel', style: 'height:240px;margin-top:16px' }));
  const scroll = window.scrollY; const buf = h('div'); $('#auto').classList.add('spin');
  try { await views[id](buf); if (token === state.token) { root.replaceChildren(...buf.childNodes); if (auto) window.scrollTo(0, scroll); else if (document.activeElement === document.body) root.focus({ preventScroll: true }); setConn(true); } }
  catch (e) { if (token !== state.token) return; setConn(false); toast(`Could not load data: ${e.message}`); if (!auto || !root.children.length) root.replaceChildren(U.ErrorState({ title: 'Data is unavailable', message: `${e.message}. Nothing is shown rather than guessing.`, retry: () => render() })); }
  finally { $('#auto').classList.remove('spin'); state.countdown = REFRESH_SECONDS; refreshChrome(); }
}
function setConn(ok) { const c = $('#conn'); c.firstChild.className = 'dot ' + (ok ? 'ok' : 'bad'); c.lastChild.textContent = ok ? 'API connected' : 'API unreachable'; }
async function refreshChrome() {
  try {
    const [st, pv] = await Promise.all([api('/status'), api('/providers')]); state.status = st; state.providers = pv;
    const c = $('#conn'), o = pv.overall;
    // The indicator reports the most important provider state, in words and with an icon as well as a colour.
    c.firstChild.className = 'dot ' + ({ ok: 'ok', info: 'warn', warn: 'warn', bad: 'bad', neutral: 'unknown' }[o.severity] || 'unknown');
    const active = pv.providers.filter((p) => p.state !== 'provider_disabled').length;
    c.lastChild.textContent = o.state === 'connected' ? `Connected · ${active} source${active === 1 ? '' : 's'}` : o.state_label;
    c.title = pv.providers.map((p) => `${p.name}: ${p.state_label}. ${p.message}`).join('\n');
    $('#sync').lastChild.textContent = st.sync.last_successful_sync ? `Synced ${ago(st.sync.age_seconds)}${st.sync.stale ? ' (stale)' : ''}` : 'Never synced';
    $('#sync').title = `Last successful synchronisation (UTC): ${st.sync.last_successful_sync || 'never'}`;
    if (!state.filtersDrawn) { state.filtersDrawn = true; drawFilters(); }
  } catch { setConn(false); }
}
async function loadBrands() {
  try { U.setBrands(await api('/tv/brands')); } catch { /* logos are optional: initials are shown */ }
  try { state.channelList = (await api('/analytics/channels' + qs({ preset: 'last_90_days', limit: 500 }))).data.items; } catch { state.channelList = []; }
}
function init() {
  Object.assign(views, window.ProviderViews({ api, panel, note, state, render: () => render() }));
  Object.assign(views, window.PlatformViews({ api, h, icon, fmt, panel, table, note, empty, F, openProgramme, metric, exportBtn, state, render: () => render() }));
  const tvm = window.TvmazeViews({ api, h, icon, fmt, panel, table, note, empty, F, metric, state, qs, fq, render: () => render() });
  Object.assign(views, tvm.views); state.covNote = tvm.covNote;
  views.ingestion = views.ingestion || views.pipelines;
  shell = U.AppShell({
    onNavigate: () => {}, search: { fetchProgrammes: async (q) => (await api('/tv/search?q=' + encodeURIComponent(q))).items || [], fetchPeople: async (q) => (await api('/tvmaze/search?type=people&limit=4&q=' + encodeURIComponent(q))).people || [], openProgramme: (id) => { location.hash = '#/programme/' + id; }, navigate: (id) => { location.hash = '#/' + id; } },
  });
  const route = () => { const parts = (location.hash.replace(/^#\//, '') || 'overview').split('/'); current = parts[0]; state.args = parts.slice(1); shell.close(); drawFilters(); render(); window.scrollTo(0, 0); };
  window.addEventListener('hashchange', route);
  matchMedia('(min-width:768px)').addEventListener('change', () => drawFilters());
  window.addEventListener('authchange', () => { if (['infrastructure', 'deployments', 'pipelines', 'settings'].includes(current)) render(true); });
  $('#reload').addEventListener('click', () => render());
  U.ThemeToggle($('#theme'));
  setInterval(() => { if (document.hidden) return; state.countdown -= 1; $('#auto').lastChild.textContent = `${state.countdown}s`; if (state.countdown <= 0) render(true); }, 1000);
  loadBrands().finally(route);
}
init();
})();
