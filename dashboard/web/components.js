/* Reusable dashboard component library. Renders only through DOM nodes and SVG (never as markup strings). */
(() => {
'use strict';
const NS = 'http://www.w3.org/2000/svg';
const COLORS = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)'];
const $ = (s, r = document) => r.querySelector(s);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style') el.style.cssText = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
}
function s(tag, attrs, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) el.setAttribute(k, v);
  for (const kid of kids.flat()) if (kid != null) el.append(kid.nodeType ? kid : String(kid));
  return el;
}
const icon = (name) => h('span', { class: 'material-symbols-outlined', 'aria-hidden': 'true' }, name);
const fmt = (n, d = 0) => (n == null ? 'N/A' : Number(n).toLocaleString('en-GB', { maximumFractionDigits: d }));
const compact = (n) => (n == null ? 'N/A' : Intl.NumberFormat('en-GB', { notation: 'compact', maximumFractionDigits: 1 }).format(n));
const tip = () => $('#tip');
function tipOn(el, text) {
  const t = tip();
  const show = (x, y) => { t.textContent = text; t.hidden = false; t.style.left = x + 12 + 'px'; t.style.top = y + 12 + 'px'; };
  el.addEventListener('mousemove', (e) => show(e.clientX, e.clientY));
  el.addEventListener('focus', () => { const r = el.getBoundingClientRect(); show(r.left, r.bottom); });
  el.addEventListener('blur', () => { t.hidden = true; });
  el.addEventListener('mouseleave', () => { t.hidden = true; });
  el.setAttribute('tabindex', '0'); el.setAttribute('aria-label', text);
  if (!el.getAttribute('role') && !/^(BUTTON|A|INPUT|SELECT)$/i.test(el.tagName)) el.setAttribute('role', 'img');   // aria-label is only valid on a role
  return el;
}
const niceMax = (v) => { if (!v || v <= 0) return 1; const p = 10 ** Math.floor(Math.log10(v)); const f = v / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p; };

/* ---- status / provenance ---- */
const CLASS_ICON = { 'Official audience measurement': 'verified', 'Official population statistics': 'account_balance',
  'Live API metadata': 'cloud_done', 'Historical viewing data': 'history', 'Streaming popularity rankings': 'leaderboard',
  'Synthetic demonstration data': 'science', 'Unavailable data': 'block' };
function SourceBadge(source, classification, updated) {
  const cls = classification || 'Unavailable data';
  const demo = cls === 'Synthetic demonstration data';
  const b = h('span', { class: 'src' + (demo ? ' demo' : cls === 'Unavailable data' ? ' na' : ''), title: `${source} · ${cls}${updated ? ' · updated ' + updated : ''}` },
    icon(CLASS_ICON[cls] || 'info'), !source || source === 'none' ? cls : `${source} · ${cls}`);
  return b;
}
function StatusIndicator(state, text) { return h('span', { class: 'pill', role: 'status' }, h('i', { class: 'dot ' + state }), text); }
function LoadingSkeleton(n = 4, height = 84) { return h('div', { class: 'cards', 'aria-busy': 'true', 'aria-label': 'Loading' }, Array.from({ length: n }, () => h('div', { class: 'skel', style: `height:${height}px` }))); }
function EmptyState(msg, ic = 'inbox', sub) { return h('div', { class: 'empty' }, icon(ic), msg, sub && h('div', { class: 'sub' }, sub)); }
function ErrorAlert(msg, retry) { return h('div', { class: 'notice bad', role: 'alert' }, icon('error'), ' ', msg, retry && h('button', { class: 'btn', style: 'margin-left:12px', onclick: retry }, icon('refresh'), 'Retry')); }
function Notice(text, cls) { return h('div', { class: 'notice ' + (cls || '') }, text); }

/* ---- inputs ---- */
const PRESETS = [['today', 'Today'], ['yesterday', 'Yesterday'], ['this_week', 'This week'], ['last_week', 'Last week'],
  ['this_month', 'This month'], ['last_month', 'Last month'], ['last_30_days', 'Last 30 days'], ['last_90_days', 'Last 90 days'],
  ['this_year', 'This year'], ['last_year', 'Last year'], ['custom', 'Custom range']];
function DateRangePicker(f, onChange) {
  const sel = h('select', { 'aria-label': 'Date range' }, PRESETS.map(([v, l]) => h('option', { value: v }, l))); sel.value = f.preset;
  const a = h('input', { type: 'date', 'aria-label': 'Start date', value: f.start || '' });
  const b = h('input', { type: 'date', 'aria-label': 'End date', value: f.end || '' });
  const custom = h('span', { class: 'custom', hidden: f.preset !== 'custom' }, a, ' – ', b);
  sel.addEventListener('change', () => { custom.hidden = sel.value !== 'custom'; onChange({ preset: sel.value }); });
  const apply = () => { if (a.value && b.value) onChange({ preset: 'custom', start: a.value, end: b.value }); };
  a.addEventListener('change', apply); b.addEventListener('change', apply);
  return h('label', { class: 'fgroup' }, icon('date_range'), sel, custom);
}
function PeriodSelector(value, onChange) {
  const opts = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['quarter', 'Quarter'], ['year', 'Year']];
  return h('div', { class: 'seg', role: 'radiogroup', 'aria-label': 'Granularity' }, opts.map(([v, l]) =>
    h('button', { type: 'button', role: 'radio', 'aria-checked': String(v === value), class: v === value ? 'on' : '', onclick: () => onChange(v) }, l)));
}
function SearchInput(value, placeholder, onSearch) {
  const i = h('input', { type: 'search', placeholder, value: value || '', maxlength: 60, 'aria-label': placeholder });
  i.addEventListener('keydown', (e) => { if (e.key === 'Enter') onSearch(i.value.trim()); });
  i.addEventListener('search', () => onSearch(i.value.trim()));
  return h('label', { class: 'fgroup' }, icon('search'), i);
}
function ChannelSelector(channels, selected, onChange, max = 4) {
  const box = h('fieldset', { class: 'chips' }, h('legend', {}, `Compare channels (up to ${max})`),
    channels.map((c) => {
      const on = selected.includes(c.channel_id);
      return h('button', { type: 'button', class: 'chip brandchip' + (on ? ' on' : ''), 'aria-pressed': String(on), onclick: () => {
        const next = on ? selected.filter((x) => x !== c.channel_id) : [...selected, c.channel_id].slice(-max); onChange(next); } }, window.UI.BrandLogo ? window.UI.BrandLogo(c.name, { size: 'filter', kind: c.kind }) : null, c.name);
    }));
  return box;
}
function FilterPanel(...fields) { return h('div', { class: 'filters' }, fields); }
function ExportButton(buildUrl) {
  const mk = (fmtName) => h('a', { class: 'btn', href: buildUrl(fmtName), download: '' }, icon('download'), fmtName.toUpperCase());
  return h('span', { class: 'fgroup', title: 'Export current view with source labels' }, mk('csv'), mk('json'));
}
function ThemeToggle(btn) {
  const apply = (t) => { document.documentElement.dataset.theme = t; btn.firstChild.textContent = t === 'dark' ? 'light_mode' : 'dark_mode'; };
  apply(localStorage.getItem('theme') || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));
  btn.addEventListener('click', () => { const t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('theme', t); apply(t); });
}

/* ---- charts ---- */
function Sparkline(values, label) {
  const v = (values || []).filter((x) => x != null);
  if (v.length < 2) return h('span', { class: 'spark-none' });
  const w = 90, ht = 28, lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const pts = v.map((y, i) => `${(i / (v.length - 1) * w).toFixed(1)},${(ht - 2 - (y - lo) / span * (ht - 4)).toFixed(1)}`).join(' ');
  return s('svg', { viewBox: `0 0 ${w} ${ht}`, width: w, height: ht, role: 'img', 'aria-label': `${label || 'Trend'}: ${v.length} points, from ${fmt(v[0], 1)} to ${fmt(v[v.length - 1], 1)}`, class: 'spark' },
    s('polyline', { points: pts, fill: 'none', stroke: 'var(--c1)', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
}
function MetricCard(m, compare) {
  const val = m.available ? (typeof m.value === 'number' ? (m.unit === '%' ? `${fmt(m.value, 1)}%` : m.id === 'freshness' ? ago(m.value) : compact(m.value)) : String(m.value)) : 'N/A';
  let change = null;
  if (compare && m.available && m.change_pct != null) {
    const up = m.change_pct >= 0;
    change = h('span', { class: 'chg ' + (up ? 'up' : 'down'), title: `Previous period: ${fmt(m.previous, 1)}` }, icon(up ? 'arrow_upward' : 'arrow_downward'), `${Math.abs(m.change_pct)}%`,
      h('small', {}, ` vs ${compact(m.previous)}`));
  } else if (compare && m.available && m.previous != null) change = h('small', {}, m.previous === 0 ? 'No data in the previous period' : `Previous: ${compact(m.previous)}`);
  return h('div', { class: 'card metric' + (m.available ? '' : ' unavailable'), title: m.tooltip }, h('div', { class: 'label' }, icon(m.icon), m.label),
    h('b', { class: m.available && typeof m.value === 'string' ? 'txt' : '' }, val), change, m.available ? Sparkline(m.sparkline, m.label) : null,
    m.available || !m.reason ? SourceBadge(m.source, m.classification, m.updated_at) : h('p', { class: 'reason', title: `${m.source} · ${m.classification}` }, icon('info'), m.reason), m.updated_at ? h('small', { class: 'upd' }, `Updated ${window.UI.londonDateTime ? window.UI.londonDateTime(m.updated_at) : m.updated_at}`) : h('small', { class: 'upd' }, m.available ? '' : (m.tooltip || 'No data source supplied')));
}
function ago(sec) { if (sec == null) return 'N/A'; if (sec < 90) return `${sec}s ago`; if (sec < 5400) return `${Math.round(sec / 60)} min ago`; return `${Math.round(sec / 3600)} h ago`; }

/* Generic cartesian chart: line | area | bar | stacked-bar | grouped-bar | stacked-area */
function SeriesChart({ type = 'line', labels, series, unit = '', height = 240, label = 'Chart' }) {
  const has = series.some((se) => se.values.some((v) => v != null));
  if (!labels.length || !has) return EmptyState('No data for this period', 'show_chart');
  // ChartCard sets the measured card width so one SVG unit is about one CSS pixel and axis text stays readable in narrow cards.
  const W = Math.max(280, Math.min(1100, Math.round((window.UI && window.UI.SeriesChart && window.UI.SeriesChart.hint) || 640))), H = height, m = { l: 48, r: 12, t: 12, b: 28 }, iw = W - m.l - m.r, ih = H - m.t - m.b;
  const stacked = type === 'stacked-bar' || type === 'stacked-area';
  const totals = labels.map((_, i) => series.reduce((a, se) => a + (se.values[i] || 0), 0));
  const max = niceMax(stacked ? Math.max(...totals) : Math.max(...series.flatMap((se) => se.values.filter((v) => v != null))));
  const y = (v) => m.t + ih - (v / max) * ih;
  const n = labels.length, step = iw / n, x = (i) => m.l + step * i + step / 2;
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': `${label}: ${n} periods, ${series.map((se) => se.name).join(', ')}` });
  for (let g = 0; g <= 4; g++) {
    const v = (max / 4) * g;
    svg.append(s('line', { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), stroke: 'var(--line)', 'stroke-width': 1 }), s('text', { x: m.l - 6, y: y(v) + 4, 'text-anchor': 'end', class: 'ax' }, compact(v)));
  }
  const every = Math.ceil(n / 12);
  labels.forEach((l, i) => { if (i % every === 0) svg.append(s('text', { x: x(i), y: H - 8, 'text-anchor': 'middle', class: 'ax' }, String(l).slice(-5))); });
  const color = (k) => COLORS[k % COLORS.length];
  if (type.endsWith('bar')) {
    const bw = type === 'grouped-bar' ? Math.max(2, (step * 0.8) / series.length) : Math.max(2, step * 0.7);
    labels.forEach((l, i) => {
      let base = 0;
      series.forEach((se, k) => {
        const v = se.values[i]; if (v == null) return;
        const bx = type === 'grouped-bar' ? x(i) - (bw * series.length) / 2 + k * bw : x(i) - bw / 2;
        const top = stacked ? base + v : v, by = y(top), bh = y(stacked ? base : 0) - by;
        const r = s('rect', { x: bx, y: by, width: bw - (type === 'grouped-bar' ? 1 : 0), height: Math.max(0, bh), fill: color(k), rx: 2 });
        tipOn(r, `${l} · ${se.name}: ${fmt(v, 1)}${unit}`); svg.append(r); if (stacked) base += v;
      });
    });
  } else {
    const area = type.endsWith('area'); let base = labels.map(() => 0);
    series.forEach((se, k) => {
      const tops = se.values.map((v, i) => (v == null ? null : (stacked ? base[i] + v : v)));
      const pts = tops.map((v, i) => (v == null ? null : [x(i), y(v)]));
      const segs = []; let cur = [];
      pts.forEach((p) => { if (p) cur.push(p); else if (cur.length) { segs.push(cur); cur = []; } }); if (cur.length) segs.push(cur);
      segs.forEach((sg) => {
        // A lone point has no line to draw (e.g. the first day of history), so mark it explicitly.
        if (sg.length === 1) svg.append(s('circle', { cx: sg[0][0], cy: sg[0][1], r: 4.5, fill: color(k), stroke: 'var(--bg, #000)', 'stroke-width': 1.5 }));
        if (area) {
          const lower = stacked ? sg.map((p) => [p[0], y(base[Math.round((p[0] - m.l - step / 2) / step)])]).reverse() : [[sg[sg.length - 1][0], y(0)], [sg[0][0], y(0)]];
          svg.append(s('polygon', { points: [...sg, ...lower].map((p) => p.join(',')).join(' '), fill: color(k), 'fill-opacity': 0.28 }));
        }
        svg.append(s('polyline', { points: sg.map((p) => p.join(',')).join(' '), fill: 'none', stroke: color(k), 'stroke-width': 2.2, 'stroke-linejoin': 'round' }));
      });
      se.values.forEach((v, i) => { if (v == null) return; const c = s('circle', { cx: x(i), cy: y(tops[i]), r: 4, fill: color(k), 'fill-opacity': 0.01, stroke: 'none' }); tipOn(c, `${labels[i]} · ${se.name}: ${fmt(v, 1)}${unit}`); c.addEventListener('focus', () => c.setAttribute('fill-opacity', 1)); svg.append(c); });
      if (stacked) base = base.map((b, i) => b + (se.values[i] || 0));
    });
  }
  const legend = h('div', { class: 'legend row' }, series.map((se, k) => { const i = h('i'); i.style.background = color(k); return h('span', { class: 'row-logo' }, i, window.UI.LegendLogo ? window.UI.LegendLogo(se.name) : null, se.name); }));
  return h('div', {}, svg, legend);
}
const AudienceLineChart = (labels, series, unit) => SeriesChart({ type: 'line', labels, series, unit, label: 'Audience trend' });
const ViewingAreaChart = (labels, series, unit, stacked) => SeriesChart({ type: stacked ? 'stacked-area' : 'area', labels, series, unit, label: 'Viewing activity' });
function ChannelBarChart(rows, label, value, unit = '', onPick) {
  if (!rows || !rows.length) return EmptyState('No data yet', 'bar_chart');
  const top = Math.max(...rows.map((r) => r[value] || 0)) || 1;
  return h('div', {}, rows.map((r, i) => {
    const fill = h('div', { class: 'fill' }); fill.style.width = (100 * (r[value] || 0) / top) + '%'; fill.style.background = COLORS[i % COLORS.length];
    const row = h('div', { class: 'hbar' }, h('span', { class: 'name', title: r[label] }, r[label]), h('div', { class: 'track' }, fill), h('span', { class: 'val' }, fmt(r[value], 1)));
    tipOn(row, `${r[label]}: ${fmt(r[value], 1)}${unit}`);
    if (onPick) { row.style.cursor = 'pointer'; row.addEventListener('click', () => onPick(r)); row.addEventListener('keydown', (e) => { if (e.key === 'Enter') onPick(r); }); }
    return row;
  }));
}
function Doughnut(rows, label, value, unit = '') {
  if (!rows || !rows.length) return EmptyState('No data yet', 'donut_large');
  const total = rows.reduce((a, r) => a + r[value], 0) || 1;
  const svg = s('svg', { viewBox: '0 0 42 42', width: 150, height: 150, role: 'img', 'aria-label': `Distribution of ${rows.length} categories` });
  let offset = 25;
  rows.forEach((r, i) => {
    const pct = 100 * r[value] / total;
    const c = s('circle', { cx: 21, cy: 21, r: 15.9155, fill: 'none', 'stroke-width': 7, 'stroke-dasharray': `${pct} ${100 - pct}`, 'stroke-dashoffset': offset });
    c.style.stroke = COLORS[i % COLORS.length]; offset -= pct; tipOn(c, `${r[label]}: ${fmt(r[value])}${unit} (${pct.toFixed(1)}%)`); svg.append(c);
  });
  return h('div', { class: 'donut-wrap' }, svg, h('div', { class: 'legend' }, rows.map((r, i) => { const sw = h('i'); sw.style.background = COLORS[i % COLORS.length]; return h('div', { class: 'row-logo' }, sw, window.UI.LegendLogo ? window.UI.LegendLogo(r[label]) : null, `${r[label]} (${fmt(r[value])})`); })));
}
const MarketShareChart = (rows, label, value) => Doughnut(rows, label, value, '');
function DemographicsChart(rows, label, value, unit) { return ChannelBarChart(rows.map((r) => ({ ...r })), label, value, unit); }
function ProgressBars(rows, label, value, max) {
  return h('div', {}, rows.map((r) => { const fill = h('div', { class: 'fill' }); fill.style.width = Math.min(100, 100 * r[value] / (max || 100)) + '%';
    return tipOn(h('div', { class: 'hbar' }, h('span', { class: 'name' }, r[label]), h('div', { class: 'track' }, fill), h('span', { class: 'val' }, `${fmt(r[value], 1)}%`)), `${r[label]}: ${fmt(r[value], 1)}%`); }));
}
/* Heatmap: cells [{row, col, value}] with row/col labels. */
function ViewingHeatmap({ cells, rows, cols, unit = '', label = 'Heatmap' }) {
  if (!cells.length) return EmptyState('No data for this period', 'grid_on');
  const max = Math.max(...cells.map((c) => c.value)) || 1, cw = 14, ch = 14, ml = 34, mt = 16;
  const svg = s('svg', { viewBox: `0 0 ${ml + cols.length * cw + 4} ${mt + rows.length * ch + 4}`, class: 'chart heat', role: 'img', 'aria-label': `${label}: ${cells.length} cells` });
  rows.forEach((r, i) => svg.append(s('text', { x: ml - 4, y: mt + i * ch + 11, 'text-anchor': 'end', class: 'ax' }, r)));
  cols.forEach((c, j) => { if (c && j % Math.ceil(cols.length / 12) === 0) svg.append(s('text', { x: ml + j * cw, y: 10, class: 'ax' }, c)); });
  const map = new Map(cells.map((c) => [`${c.row}|${c.col}`, c]));
  rows.forEach((r, i) => cols.forEach((c, j) => {
    const cell = map.get(`${i}|${j}`);
    const rect = s('rect', { x: ml + j * cw, y: mt + i * ch, width: cw - 2, height: ch - 2, rx: 2, fill: cell ? 'var(--c1)' : 'var(--panel2)', 'fill-opacity': cell ? 0.15 + 0.85 * cell.value / max : 1 });
    if (cell) tipOn(rect, `${cell.tip || r + ' ' + c}: ${fmt(cell.value, 1)}${unit}`); svg.append(rect);
  }));
  return svg;
}
function CalendarHeatmap(days, unit) {
  if (!days.length) return EmptyState('No data for this month', 'calendar_month');
  const first = new Date(days[0].date + 'T00:00:00Z'), startMon = (first.getUTCDay() + 6) % 7;
  const cells = days.map((d) => { const dt = new Date(d.date + 'T00:00:00Z'); const idx = startMon + Math.round((dt - first) / 864e5);
    return { row: idx % 7, col: Math.floor(idx / 7), value: d.value, tip: d.date }; });
  const weeks = Math.max(...cells.map((c) => c.col)) + 1;
  return ViewingHeatmap({ cells, rows: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], cols: Array.from({ length: weeks }, (_, i) => `W${i + 1}`), unit, label: 'Calendar heatmap' });
}
/* Choropleth of the four UK nations from ONS boundaries (equirectangular, latitude-corrected). */
function PopulationMap(geo, valueByCode, unitLabel, onPick) {
  const lat0 = 54.5, k = Math.cos(lat0 * Math.PI / 180);
  const proj = ([lon, lat]) => [lon * k, -lat];
  const rings = [];
  const addPoly = (poly, f) => rings.push({ f, poly });
  geo.features.forEach((f) => (f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates).forEach((p) => addPoly(p, f)));
  const all = rings.flatMap((r) => r.poly.flat().map(proj));
  const xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), sc = 320 / (y1 - y0);
  const svg = s('svg', { viewBox: `0 0 ${(x1 - x0) * sc + 8} 328`, class: 'map', role: 'img', 'aria-label': `Map of UK nations shaded by ${unitLabel}` });
  const vals = Object.values(valueByCode).filter((v) => v != null), max = Math.max(...vals, 1);
  const byFeature = new Map();
  rings.forEach(({ f, poly }) => { const d = poly.map((ring) => 'M' + ring.map((pt) => { const [px, py] = proj(pt); return `${((px - x0) * sc + 4).toFixed(1)},${((py - y0) * sc + 4).toFixed(1)}`; }).join('L') + 'Z').join(' ');
    const key = f.properties.code; (byFeature.get(key) || byFeature.set(key, { f, d: [] }).get(key)).d.push(d); });
  byFeature.forEach(({ f, d }) => {
    const v = valueByCode[f.properties.code];
    const p = s('path', { d: d.join(' '), fill: v == null ? 'var(--panel2)' : 'var(--c1)', 'fill-opacity': v == null ? 1 : 0.2 + 0.8 * v / max, stroke: 'var(--text)', 'stroke-width': 0.6, 'fill-rule': 'evenodd', class: 'region' });
    tipOn(p, `${f.properties.name}: ${v == null ? 'N/A' : fmt(v)} ${unitLabel}`); if (onPick) { p.addEventListener('click', () => onPick(f.properties)); p.addEventListener('keydown', (e) => { if (e.key === 'Enter') onPick(f.properties); }); }
    svg.append(p);
  });
  return h('div', {}, svg, h('small', { class: 'attr' }, geo.attribution));
}

/* ---- data display ---- */
function DataTable(cols, rows, empty = 'No rows', opts = {}) {
  if (!rows.length) return EmptyState(empty, 'table_rows');
  let sorted = rows, dir = 1, key = null;
  const wrap = h('div', { class: 'table-wrap stack', tabindex: '0', role: 'region', 'aria-label': opts.caption || 'Data table (scrollable)' });
  const draw = () => {
    const head = h('tr', {}, cols.map((c) => { const th = h('th', { scope: 'col', 'aria-sort': key === c.h ? (dir > 0 ? 'ascending' : 'descending') : 'none' });
      if (c.sort) { const b = h('button', { class: 'th-btn', onclick: () => { dir = key === c.h ? -dir : 1; key = c.h; sorted = [...rows].sort((a, b) => dir * ((c.sort(a) > c.sort(b)) - (c.sort(a) < c.sort(b)))); draw(); } }, c.h, icon('unfold_more')); th.append(b); } else th.append(c.h); return th; }));
    wrap.replaceChildren(h('table', {}, opts.caption && h('caption', { class: 'sr' }, opts.caption), h('thead', {}, head),
      h('tbody', {}, sorted.map((r) => h('tr', {}, cols.map((c) => h('td', { class: (c.wrap ? 'wrap ' : '') + (c.num ? 'num' : ''), 'data-label': c.h }, c.f ? c.f(r) : (r[c.k] ?? 'N/A'))))))));
  };
  draw(); return wrap;
}
function ChannelCard(c, onOpen, selected) {
  const initials = c.name.split(/\s+/).map((w) => w[0]).join('').slice(0, 3).toUpperCase();
  return h('div', { class: 'card channel' + (selected ? ' sel' : ''), role: 'group', 'aria-label': c.name },
    h('div', { class: 'ch-head' }, window.UI.BrandLogo(c.name, { size: 'rank', kind: c.kind }), h('div', {}, h('b', {}, c.name), h('small', {}, `#${c.rank} · ${c.kind === 'tv' ? 'TV channel' : 'Streaming platform'}`))),
    h('dl', { class: 'kv' }, h('dt', {}, 'Programmes'), h('dd', {}, fmt(c.programmes)), h('dt', {}, 'Scheduled broadcasts'), h('dd', {}, fmt(c.broadcasts)),
      h('dt', {}, 'Scheduled hours'), h('dd', {}, fmt(c.scheduled_hours, 1)), h('dt', {}, 'Peak hours'), h('dd', {}, c.peak_hours.length ? c.peak_hours.map((x) => `${String(x).padStart(2, '0')}:00`).join(', ') : 'N/A'),
      h('dt', {}, 'Audience viewers'), h('dd', {}, fmt(c.audience_viewers)), h('dt', {}, 'Audience share'), h('dd', {}, c.audience_share_pct == null ? 'N/A' : c.audience_share_pct + '%'),
      h('dt', {}, 'Avg viewing duration'), h('dd', {}, 'N/A')),
    h('button', { class: 'btn', onclick: () => onOpen(c), 'aria-label': `View analytics for ${c.name}` }, icon('analytics'), 'View analytics'));
}
function Pager(total, limit, offset, go) {
  const page = Math.floor(offset / limit) + 1, pages = Math.max(1, Math.ceil(total / limit));
  return h('nav', { class: 'pg', 'aria-label': 'Pagination' }, h('button', { class: 'btn', disabled: offset <= 0, onclick: () => go(Math.max(0, offset - limit)) }, icon('chevron_left'), 'Previous'),
    `Page ${page} of ${pages} · ${fmt(total)} results`, h('button', { class: 'btn', disabled: offset + limit >= total, onclick: () => go(offset + limit) }, 'Next', icon('chevron_right')));
}

window.UI = { h, s, icon, fmt, compact, tipOn, SourceBadge, StatusIndicator, LoadingSkeleton, EmptyState, ErrorAlert, Notice, DateRangePicker,
  PeriodSelector, SearchInput, ChannelSelector, FilterPanel, ExportButton, ThemeToggle, MetricCard, Sparkline, SeriesChart, AudienceLineChart,
  ViewingAreaChart, ChannelBarChart, Doughnut, MarketShareChart, DemographicsChart, ProgressBars, ViewingHeatmap, CalendarHeatmap, PopulationMap,
  DataTable, ChannelCard, Pager, COLORS };
/* Attach source data to chart nodes so ChartCard can offer zoom/pan and CSV export without each view repeating it. */
{
  const U = window.UI, Series = U.SeriesChart;
  U.SeriesChart = (o) => { const n = Series(o); if (n && n.nodeType === 1 && !n.classList.contains('empty')) n.__opts = { ...o }; return n; };
  U.AudienceLineChart = (labels, series, unit) => U.SeriesChart({ type: 'line', labels, series, unit, label: 'Audience trend' });
  U.ViewingAreaChart = (labels, series, unit, stacked) => U.SeriesChart({ type: stacked ? 'stacked-area' : 'area', labels, series, unit, label: 'Viewing activity' });
  const withCsv = (fn) => (rows, label, value, ...rest) => { const n = fn(rows, label, value, ...rest); if (n && n.nodeType === 1 && rows && rows.length) n.__csv = { headers: [label, value], rows: rows.map((r) => [r[label], r[value]]) }; return n; };
  U.ChannelBarChart = withCsv(U.ChannelBarChart); U.Doughnut = withCsv(U.Doughnut);
  U.MarketShareChart = (rows, label, value) => U.Doughnut(rows, label, value, ''); U.DemographicsChart = (rows, label, value, unit) => U.ChannelBarChart(rows.map((r) => ({ ...r })), label, value, unit);
}
})();
