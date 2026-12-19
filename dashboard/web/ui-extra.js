/* Extended component library: brand logos, cards, overlays, chart container, theme. DOM/SVG only; no markup strings. */
(() => {
'use strict';
const U = window.UI;
const { h, s, icon, fmt } = U;
const $ = (sel, root = document) => root.querySelector(sel);
const TZ = 'Europe/London';
const londonTime = (iso) => { if (!iso) return null; const d = new Date(iso); return Number.isNaN(+d) ? null : new Intl.DateTimeFormat('en-GB', { timeZone: TZ, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }).format(d); };
const londonDateTime = (iso) => { if (!iso) return 'N/A'; const d = new Date(iso); return Number.isNaN(+d) ? 'N/A' : new Intl.DateTimeFormat('en-GB', { timeZone: TZ, dateStyle: 'medium', timeStyle: 'short' }).format(d); };

/* ---------------- theme: system | light | dark ---------------- */
const Theme = {
  mode() { try { return localStorage.getItem('theme-mode') || 'system'; } catch { return 'system'; } },
  resolved(mode = Theme.mode()) { return mode === 'system' ? (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark') : mode; },
  set(mode) { try { localStorage.setItem('theme-mode', mode); } catch { /* storage blocked */ } Theme.apply(); },
  apply() { const r = Theme.resolved(); document.documentElement.dataset.theme = r; document.documentElement.dataset.themeMode = Theme.mode(); window.dispatchEvent(new CustomEvent('themechange', { detail: { mode: Theme.mode(), theme: r } })); },
};
matchMedia('(prefers-color-scheme: light)').addEventListener('change', () => { if (Theme.mode() === 'system') Theme.apply(); });
const THEME_META = { system: ['contrast', 'System'], light: ['light_mode', 'Light'], dark: ['dark_mode', 'Dark'] };
function ThemeToggle(btn) {
  const paint = () => { const m = Theme.mode(), next = { system: 'light', light: 'dark', dark: 'system' }[m]; btn.replaceChildren(icon(THEME_META[m][0])); btn.setAttribute('aria-label', `Theme: ${THEME_META[m][1]}. Switch to ${THEME_META[next]}`); btn.title = `Theme: ${THEME_META[m][1]}`; };
  btn.addEventListener('click', () => { Theme.set({ system: 'light', light: 'dark', dark: 'system' }[Theme.mode()]); });
  window.addEventListener('themechange', paint); paint();
}
function ThemePreferences() {
  const group = h('div', { role: 'radiogroup', 'aria-label': 'Theme', class: 'theme-opts' });
  const draw = () => group.replaceChildren(...Object.entries(THEME_META).map(([m, [ic, label]]) => h('button', { class: 'card interactive theme-opt' + (Theme.mode() === m ? ' sel' : ''), role: 'radio', 'aria-checked': String(Theme.mode() === m), onclick: () => { Theme.set(m); draw(); } },
    icon(ic), h('b', {}, label), h('small', {}, m === 'system' ? 'Follows your device setting' : m === 'light' ? 'Always light' : 'Always dark'))));
  draw(); return group;
}

/* ---------------- brand logos ---------------- */
/* Broadcaster logos. A Brandfetch domain logo is the PARENT broadcaster's brand (BBC for BBC Two); it is never presented as a
   channel logo. The server owns the registry and the channel -> broadcaster map; this component only renders it.
   Sizes (px desktop/tablet/mobile): card 64/56/48 · rank 40/36/32 · table 32/28/24 · legend 24/24/20 · filter 24/24/20. */
const brandState = { enabled: false, broadcasters: {}, channels: {}, attribution: '', loaded: new Set(), failed: new Map() };
const LOGO_TIMEOUT_MS = 8000;
const SIZE_ALIAS = { lg: 'card', md: 'rank', sm: 'filter' };          // names used before the size scale existed
function setBrands(data) {
  brandState.enabled = !!data.enabled; brandState.attribution = data.attribution || ''; brandState.channels = data.channels || {};
  brandState.broadcasters = Object.fromEntries((data.broadcasters || []).map((b) => [b.id, b]));
}
/* logo availability monitoring (this browser session): which broadcaster logos loaded, which fell back and why */
function brandStatus() {
  const total = Object.keys(brandState.broadcasters).length;
  return { enabled: brandState.enabled, total, loaded: [...brandState.loaded], failed: [...brandState.failed].map(([domain, reason]) => ({ domain, reason })), attribution: brandState.attribution };
}
const initialsOf = (name) => { const w = String(name || '?').replace(/[^A-Za-z0-9 ]/g, '').split(/\s+/).filter(Boolean); return (w.length === 1 ? w[0].slice(0, 3) : w.map((x) => x[0]).join('').slice(0, 3)).toUpperCase() || '?'; };
/* Resolve a target (broadcaster id, channel name, or broadcaster object) to {broadcaster, label, parent}. parent = the logo belongs to a
   broadcaster that is different from the channel being named. */
function brandFor(target) {
  if (target && typeof target === 'object') return { b: target, label: target.name, parent: false };
  const direct = brandState.broadcasters[target] || Object.values(brandState.broadcasters).find((x) => x.name === target);     // by id or by name
  if (direct) return { b: direct, label: direct.name, parent: false };
  const b = brandState.broadcasters[brandState.channels[target]];
  return { b, label: String(target || 'Channel'), parent: !!b && b.name !== target };
}
function BrandLogo(target, opts = {}) {
  const size = SIZE_ALIAS[opts.size] || opts.size || 'rank';
  const { b, label, parent } = brandFor(target);
  const wrap = h('span', { class: `brand-logo sz-${size}` + (opts.wide ? ' wide' : '') });
  const showFallback = () => {
    wrap.className = `brand-logo initials sz-${size}`;
    wrap.replaceChildren(opts.kind === 'streaming' ? icon('play_circle') : h('span', { 'aria-hidden': 'true' }, initialsOf(label)));
    wrap.removeAttribute('title');
  };
  const url = b && b.logo && b.logo.url; const domain = b && b.domain;
  if (!brandState.enabled || !url || brandState.failed.has(domain)) { showFallback(); return wrap; }   // never request an image that already failed
  const alt = parent ? `${b.name} logo (parent broadcaster of ${label})` : `${b.name} logo`;
  const title = parent ? `${label} · ${b.name} broadcaster logo via Brandfetch` : `${b.name} · logo via Brandfetch`;
  showFallback(); wrap.className = `brand-logo initials loading sz-${size}`; wrap.title = title;       // initials hold the space: no broken-image box can appear
  const lazy = 'IntersectionObserver' in window;
  const img = h('img', { ...(lazy ? { loading: 'lazy' } : {}), referrerpolicy: 'strict-origin-when-cross-origin', decoding: 'async', alt, src: url });   // loading/referrerpolicy must precede src
  let done = false; let timer = null; let io = null;
  const stop = () => { clearTimeout(timer); if (io) io.disconnect(); };
  const fail = (reason) => { if (done) return; done = true; stop(); brandState.failed.set(domain, reason); img.remove(); showFallback(); };
  const ok = () => { if (done) return; done = true; stop(); brandState.loaded.add(domain); wrap.className = `brand-logo sz-${size}` + (opts.wide ? ' wide' : ''); wrap.removeAttribute('title'); wrap.title = title; wrap.replaceChildren(img); img.classList.add('ready'); };
  const arm = () => { if (!timer && !done) timer = setTimeout(() => fail('timed out'), LOGO_TIMEOUT_MS); };   // the clock starts when the logo is on screen, not at creation
  img.addEventListener('load', () => (img.naturalWidth > 0 ? ok() : fail('empty image')), { once: true });
  img.addEventListener('error', () => fail('blocked or unavailable'), { once: true });
  if (lazy) { io = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) { arm(); io.disconnect(); } }); io.observe(wrap); } else { arm(); }
  wrap.append(img);
  if (img.complete && img.naturalWidth > 0) ok();
  return wrap;
}
function BrandHealthCard() {
  const st = brandStatus(); const list = Object.values(brandState.broadcasters);
  const stateOf = (b) => (st.loaded.includes(b.domain) ? 'Loaded' : (st.failed.find((f) => f.domain === b.domain) ? `Fallback (${st.failed.find((f) => f.domain === b.domain).reason})` : (st.enabled ? 'Not requested yet' : 'Off')));
  const msg = !st.enabled ? 'Logos are switched off: BRANDFETCH_ENABLED is not true, or the client ID is missing or invalid. Initials are shown instead.'
    : st.failed.length ? `Brandfetch did not serve ${st.failed.length} of ${st.total} logos to this browser. Initials are shown for those. Brandfetch redirects requests it considers automated or unregistered, so check the client ID's allowed domains in the Brandfetch dashboard.`
    : st.loaded.length ? `${st.loaded.length} of ${st.total} broadcaster logos loaded in this browser.` : 'No logo has been requested yet on this page.';
  return h('article', { class: 'card' }, h('div', { class: 'toolbar', style: 'justify-content:space-between' }, h('h3', { style: 'margin:0' }, 'Broadcaster logos'), h('span', { class: `pill sev-${!st.enabled ? 'neutral' : st.failed.length ? 'warn' : st.loaded.length ? 'ok' : 'info'}` }, icon(!st.enabled ? 'block' : st.failed.length ? 'warning' : 'image'), !st.enabled ? 'Off' : st.failed.length ? 'Partly unavailable' : st.loaded.length ? 'Loading fine' : 'Idle')),
    h('p', { class: 'pmsg' }, icon('info'), msg),
    h('dl', { class: 'kv small' }, list.flatMap((b) => [h('dt', {}, b.name), h('dd', {}, stateOf(b))])),
    h('p', { class: 'attr' }, `${st.attribution || 'Logos via Brandfetch.'} Parent-broadcaster logos; session-level check, not a server measurement.`));
}
/* A logo only when a broadcaster is known: used where initials would be noise (chart legends). */
const LegendLogo = (name) => (brandState.enabled && brandState.channels[name] ? BrandLogo(name, { size: 'legend' }) : null);
const WithLogo = (name, opts = {}) => h('span', { class: 'with-logo' }, BrandLogo(name, { size: 'filter', ...opts }), h('span', {}, name));
function BroadcasterSelector(list, selected, onChange, label = 'Broadcaster') {
  return h('div', { class: 'chips', role: 'group', 'aria-label': label }, h('button', { class: 'chip' + (!selected ? ' on' : ''), 'aria-pressed': String(!selected), onclick: () => onChange('') }, 'All'),
    list.map((b) => h('button', { class: 'chip brandchip' + (selected === b.id ? ' on' : ''), 'aria-pressed': String(selected === b.id), onclick: () => onChange(selected === b.id ? '' : b.id) }, BrandLogo(b, { size: 'filter' }), b.name)));
}

/* ---------------- tooltip, toast, breadcrumbs, progress, error state ---------------- */
function Tooltip(el, text) {
  const tip = $('#tip'); if (!tip || !text) return el;
  const show = () => { tip.textContent = text; tip.hidden = false; const r = el.getBoundingClientRect(); tip.style.left = `${Math.max(8, Math.min(innerWidth - 8 - tip.offsetWidth, r.left + r.width / 2 - tip.offsetWidth / 2))}px`; tip.style.top = `${Math.max(8, r.top - tip.offsetHeight - 8)}px`; };
  const hide = () => { tip.hidden = true; };
  el.addEventListener('mouseenter', show); el.addEventListener('mouseleave', hide); el.addEventListener('focus', show); el.addEventListener('blur', hide);
  el.addEventListener('keydown', (e) => { if (e.key === 'Escape') hide(); }); tip.setAttribute('role', 'tooltip'); return el;
}
function Toast(message, kind = 'err') {
  const ic = { ok: 'check_circle', err: 'error', info: 'info' }[kind] || 'info';
  const t = h('div', { class: `toast ${kind}`, role: kind === 'err' ? 'alert' : 'status' }, icon(ic), h('div', { style: 'flex:1;min-width:0;overflow-wrap:anywhere' }, message),
    h('button', { class: 'icon-btn', 'aria-label': 'Dismiss notification', style: 'min-height:28px;min-width:28px;border:0;background:transparent', onclick: () => t.remove() }, icon('close')));
  const host = $('#toasts'); host.append(t); while (host.children.length > 4) host.firstChild.remove(); setTimeout(() => t.remove(), kind === 'err' ? 9000 : 5000); return t;
}
function Breadcrumbs(items) {
  return h('ol', {}, items.map((it, i) => h('li', {}, i === items.length - 1 ? h('span', { 'aria-current': 'page' }, it.label) : (it.href ? h('a', { href: it.href }, it.label) : h('span', {}, it.label)))));
}
function ProgressIndicator(value, max, label, note) {
  const pct = max ? Math.max(0, Math.min(100, (100 * value) / max)) : 0;
  const bar = h('div', { class: 'progress', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': String(max), 'aria-valuenow': String(value), 'aria-label': label }, h('i', { style: `width:${pct.toFixed(1)}%` }));
  return h('div', { class: 'progress-row' }, h('span', {}, label), h('span', { class: 'num' }, note || `${pct.toFixed(1)}%`), bar);
}
function ErrorState({ title = 'Something went wrong', message, retry }) {
  return h('div', { class: 'errorstate card', role: 'alert' }, icon('error'), h('h3', {}, title), h('p', { style: 'margin:0' }, message || 'The data could not be loaded.'), retry && h('button', { class: 'btn', onclick: retry }, icon('refresh'), 'Try again'));
}

/* ---------------- overlays: Modal, Drawer, BottomSheet ---------------- */
const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
function overlay(kind, { title, content, onClose, className = '', label }) {
  const opener = document.activeElement;
  const titleId = `ov-${Math.random().toString(36).slice(2, 8)}`;
  const closeBtn = h('button', { class: 'icon-btn', 'aria-label': 'Close', onclick: () => api.close() }, icon('close'));
  const head = h('div', { class: 'modal-head' }, h('h2', { id: titleId }, title), closeBtn);
  const panel = kind === 'modal' ? h('div', { class: 'box' }, head, content) : h('div', { class: 'panel' }, kind === 'sheet' && h('div', { class: 'grab', 'aria-hidden': 'true' }), head, content);
  const root = h('div', { class: `${kind === 'modal' ? 'modal' : kind} ${className}`, role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': titleId, 'aria-label': label }, panel);
  const onKey = (e) => {
    if (e.key === 'Escape') { e.stopPropagation(); api.close(); return; }
    if (e.key !== 'Tab') return;
    const f = [...root.querySelectorAll(FOCUSABLE)].filter((n) => n.offsetParent !== null || n === document.activeElement);
    if (!f.length) return; const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  const api = { root, body: content, close() { root.remove(); document.removeEventListener('keydown', onKey, true); document.body.style.overflow = ''; if (opener && opener.focus && document.contains(opener)) opener.focus(); if (onClose) onClose(); } };
  root.addEventListener('click', (e) => { if (e.target === root) api.close(); });
  document.addEventListener('keydown', onKey, true); document.body.style.overflow = 'hidden'; document.body.append(root);
  (root.querySelector('[autofocus]') || closeBtn).focus(); return api;
}
const Modal = (o) => overlay('modal', o);
const Drawer = (o) => overlay('drawer', o);
const BottomSheet = (o) => overlay('sheet', o);
function Confirm({ title, message, confirmLabel = 'Confirm', onConfirm }) {
  const body = h('div', {}, h('p', {}, message), h('div', { class: 'toolbar', style: 'justify-content:flex-end;margin-top:16px' },
    h('button', { class: 'btn', onclick: () => m.close() }, 'Cancel'), h('button', { class: 'btn primary', autofocus: '', onclick: () => { m.close(); onConfirm(); } }, confirmLabel)));
  const m = overlay('modal', { title, content: body, className: 'confirm' }); return m;
}

/* ---------------- cards ---------------- */
const safeUrl = (u) => (typeof u === 'string' && /^https:\/\//.test(u) ? u : null);
function ProgrammeCard(p, onOpen) {
  const src = safeUrl(p.image), channel = p.network || p.streaming_platform;
  return h('button', { class: 'poster', onclick: () => onOpen(p.programme_id) },
    h('div', { class: 'img' }, src ? h('img', { src, alt: `${p.programme_name} artwork`, loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer' }) : icon('image_not_supported')),
    h('div', { class: 'body' }, h('b', {}, p.programme_name), h('div', { class: 'net' }, channel ? WithLogo(channel, { size: 'table', kind: p.streaming_platform ? 'streaming' : 'tv' }) : h('small', {}, 'Channel not listed')),
      h('div', {}, (p.genres || []).slice(0, 3).map((g) => h('span', { class: 'badge' }, g)), p.programme_rating != null && h('span', { class: 'badge', title: 'TVmaze community rating, not viewing figures' }, `★ ${p.programme_rating}`))));
}
function NewsCard(it) {
  return h('article', { class: 'card news-card interactive' },
    h('div', { class: 'pub' }, BrandLogo(it.publisher_id, { size: 'sm' }), h('span', {}, it.publisher)),
    h('h3', {}, h('a', { href: it.url, target: '_blank', rel: 'noopener noreferrer' }, it.headline)),
    it.description && h('p', {}, it.description),
    h('footer', {}, h('span', { class: 'toolbar' }, it.category && h('span', { class: 'tag' }, it.category),
      it.published_at ? h('time', { datetime: it.published_at, title: `${londonDateTime(it.published_at)} (Europe/London)` }, londonTime(it.published_at)) : h('span', {}, 'Date not supplied')),
      h('a', { href: it.url, target: '_blank', rel: 'noopener noreferrer', 'aria-label': `Read on ${it.publisher}: ${it.headline} (opens in a new tab)` }, 'Read on ' + it.publisher, ' ', icon('open_in_new'))));
}

/* ---------------- charts: scatter + ChartCard (zoom/pan/export) ---------------- */
const niceMax = (v) => { if (!(v > 0)) return 1; const p = 10 ** Math.floor(Math.log10(v)); const n = v / p; return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p; };
function Scatter({ points, xLabel, yLabel, label = 'Scatter plot', xUnit = '', yUnit = '' }) {
  const pts = (points || []).filter((p) => p.x != null && p.y != null);
  if (!pts.length) return U.EmptyState('No data for this selection', 'scatter_plot');
  const W = 640, H = 300, m = { l: 52, r: 16, t: 14, b: 44 }, iw = W - m.l - m.r, ih = H - m.t - m.b;
  const mx = niceMax(Math.max(...pts.map((p) => p.x))), my = niceMax(Math.max(...pts.map((p) => p.y)));   // axes always start at zero
  const X = (v) => m.l + (v / mx) * iw, Y = (v) => m.t + ih - (v / my) * ih;
  const svg = s('svg', { viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img', 'aria-label': `${label}: ${pts.length} points, ${yLabel} against ${xLabel}` });
  for (let g = 0; g <= 4; g++) {
    svg.append(s('line', { x1: m.l, x2: W - m.r, y1: Y((my / 4) * g), y2: Y((my / 4) * g), stroke: 'var(--border)' }), s('text', { x: m.l - 6, y: Y((my / 4) * g) + 4, 'text-anchor': 'end', class: 'ax' }, U.compact((my / 4) * g)),
      s('text', { x: X((mx / 4) * g), y: H - m.b + 16, 'text-anchor': 'middle', class: 'ax' }, U.compact((mx / 4) * g)));
  }
  svg.append(s('text', { x: m.l + iw / 2, y: H - 6, 'text-anchor': 'middle', class: 'ax' }, xLabel), s('text', { x: 12, y: m.t + ih / 2, 'text-anchor': 'middle', class: 'ax', transform: `rotate(-90 12 ${m.t + ih / 2})` }, yLabel));
  pts.forEach((p) => { const c = s('circle', { cx: X(p.x), cy: Y(p.y), r: 6, fill: 'var(--c1)', 'fill-opacity': 0.75, stroke: 'var(--surface)', 'stroke-width': 1.5, tabindex: 0, role: 'img', 'aria-label': `${p.label}: ${xLabel} ${fmt(p.x)}${xUnit}, ${yLabel} ${fmt(p.y)}${yUnit}` });
    Tooltip(c, `${p.label}: ${fmt(p.x)}${xUnit} · ${fmt(p.y)}${yUnit}`); svg.append(c); });
  return svg;
}

function download(filename, blob) { const url = URL.createObjectURL(blob); const a = h('a', { href: url, download: filename }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000); }
function serialiseSvg(svg) {
  const clone = svg.cloneNode(true), src = [svg, ...svg.querySelectorAll('*')], dst = [clone, ...clone.querySelectorAll('*')];
  src.forEach((el, i) => { const cs = getComputedStyle(el); for (const k of ['fill', 'stroke', 'stroke-width', 'font-size', 'font-family', 'opacity']) dst[i].style.setProperty(k, cs.getPropertyValue(k)); });
  const vb = svg.viewBox.baseVal; clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg'); clone.setAttribute('width', String(vb.width)); clone.setAttribute('height', String(vb.height));
  const bg = document.createElementNS('http://www.w3.org/2000/svg', 'rect'); bg.setAttribute('width', '100%'); bg.setAttribute('height', '100%'); bg.style.setProperty('fill', getComputedStyle(document.documentElement).getPropertyValue('--surface').trim()); clone.insertBefore(bg, clone.firstChild);
  return { text: new XMLSerializer().serializeToString(clone), w: vb.width, h: vb.height };
}
function svgToPng(svg, filename) {
  const { text, w, h: ht } = serialiseSvg(svg), img = new Image();
  img.onload = () => { const c = document.createElement('canvas'); c.width = w * 2; c.height = ht * 2; const g = c.getContext('2d'); g.scale(2, 2); g.drawImage(img, 0, 0, w, ht); c.toBlob((b) => b && download(filename, b), 'image/png'); };
  img.onerror = () => Toast('PNG export is not supported for this chart. Use SVG or CSV.', 'info');
  img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(text);
}
const csvCell = (v) => { let t = v == null ? '' : String(v); if (/^[=+\-@\t\r]/.test(t)) t = "'" + t; return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
/* ChartCard({title, subtitle, labels, series, build(labels, series) -> Node, node, csv, zoomable, source, note})
   Consistent container: header, zoom/pan (series charts), export menu (SVG / PNG / CSV), accessible summary, provenance footer. */
function ChartCard(o) {
  const slug = (o.title || 'chart').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  let a = 0, b = (o.labels || []).length;
  const body = h('div', { class: 'chart-body' }), tools = h('div', { class: 'chart-tools' });
  const card = h('section', { class: 'card chart-card', 'aria-label': o.title });
  const minWin = 6, n = (o.labels || []).length, canZoom = !!(o.zoomable && o.build && n > 12);
  const summary = () => {
    if (!o.series || !o.labels || !o.labels.length) return null;
    const vals = o.series.flatMap((se) => se.values.slice(a, b).filter((v) => v != null)); if (!vals.length) return 'No data in this range.';
    return `${o.title}: ${o.series.map((x) => x.name).join(', ')}. ${b - a} periods from ${o.labels[a]} to ${o.labels[b - 1]}. Lowest value ${fmt(Math.min(...vals), 1)}, highest ${fmt(Math.max(...vals), 1)}.`;
  };
  let drawnW = 0;
  const draw = () => {
    drawnW = body.clientWidth || 0; if (o.build) U.SeriesChart.hint = drawnW || null;
    let chart; try { chart = o.build ? o.build(o.labels.slice(a, b), o.series.map((se) => ({ ...se, values: se.values.slice(a, b) }))) : o.node; } finally { if (o.build) U.SeriesChart.hint = null; }
    const sum = summary(); body.replaceChildren(chart, sum && h('p', { class: 'sr' }, sum));
    if (canZoom) { zin.disabled = b - a <= minWin; zout.disabled = a === 0 && b === n; left.disabled = a === 0; right.disabled = b === n; reset.disabled = a === 0 && b === n; }
  };
  const win = (na, nb) => { a = Math.max(0, na); b = Math.min(n, nb); draw(); };
  // Redraw once the card has a real width (first draw happens before it is attached) and whenever its width changes meaningfully.
  if (o.build && typeof ResizeObserver === 'function') new ResizeObserver(() => { const w = body.clientWidth; if (w && Math.abs(w - drawnW) > 24) draw(); }).observe(body);
  const mk = (ic, label, fn) => { const x = h('button', { class: 'icon-btn', 'aria-label': label, title: label, onclick: fn }, icon(ic)); return x; };
  const zin = mk('zoom_in', 'Zoom in', () => { const span = b - a, nw = Math.max(minWin, Math.round(span / 2)), mid = a + span / 2; win(Math.round(mid - nw / 2), Math.round(mid - nw / 2) + nw); });
  const zout = mk('zoom_out', 'Zoom out', () => { const span = b - a, nw = Math.min(n, span * 2), mid = a + span / 2; let na = Math.round(mid - nw / 2); na = Math.max(0, Math.min(n - nw, na)); win(na, na + nw); });
  const left = mk('chevron_left', 'Pan earlier', () => { const sp = b - a, st = Math.max(1, Math.round(sp / 3)); win(Math.max(0, a - st), Math.max(0, a - st) + sp); });
  const right = mk('chevron_right', 'Pan later', () => { const sp = b - a, st = Math.max(1, Math.round(sp / 3)); const nb = Math.min(n, b + st); win(nb - sp, nb); });
  const reset = mk('fit_screen', 'Reset zoom', () => win(0, n));
  if (canZoom) tools.append(zin, zout, left, right, reset);
  const menu = h('div', { class: 'menu-pop', role: 'menu', hidden: '' });
  const csvData = () => { if (o.csv) return o.csv; if (o.series) return { headers: ['label', ...o.series.map((x) => x.name)], rows: o.labels.map((l, i) => [l, ...o.series.map((x) => x.values[i])]) }; return null; };
  const closeMenu = () => { menu.hidden = true; exp.setAttribute('aria-expanded', 'false'); };
  const item = (ic, label, fn) => h('button', { role: 'menuitem', onclick: () => { closeMenu(); fn(); } }, icon(ic), label);
  const svgNode = () => body.querySelector('svg.chart, svg.map, svg');
  menu.append(item('image', 'Download SVG', () => { const sv = svgNode(); if (sv) download(`${slug}.svg`, new Blob([serialiseSvg(sv).text], { type: 'image/svg+xml' })); }),
    item('photo', 'Download PNG', () => { const sv = svgNode(); if (sv) svgToPng(sv, `${slug}.png`); }),
    item('table', 'Download CSV', () => { const d = csvData(); if (!d) return Toast('No tabular data for this chart.', 'info'); download(`${slug}.csv`, new Blob([[d.headers, ...d.rows].map((r) => r.map(csvCell).join(',')).join('\n') + '\n'], { type: 'text/csv' })); }));
  const exp = h('button', { class: 'icon-btn', 'aria-label': `Export ${o.title}`, 'aria-haspopup': 'menu', 'aria-expanded': 'false', title: 'Export', onclick: (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; exp.setAttribute('aria-expanded', String(!menu.hidden)); if (!menu.hidden) menu.querySelector('button').focus(); } }, icon('download'));
  menu.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeMenu(); exp.focus(); } });
  document.addEventListener('click', (e) => { if (!menu.hidden && !card.contains(e.target)) closeMenu(); });
  tools.append(exp);
  card.style.position = 'relative';
  card.append(h('header', {}, h('div', {}, h('h3', {}, o.title), o.subtitle && h('small', {}, o.subtitle)), tools), menu, body);
  const foot = [o.source && h('span', { class: 'toolbar' }, o.source), o.note && h('span', {}, o.note)].filter(Boolean);
  if (foot.length) card.append(h('footer', {}, ...foot));
  draw(); return card;
}

/* Compact broadcaster card. `noData` (the selected period has no stored schedule) shows N/A instead of fabricated zeros. */
function BroadcasterCard(b, onAnalytics, selected, opts = {}) {
  const noData = !!opts.noData || b.data_state === 'not_ingested', partial = b.data_state === 'partial', hasSchedule = !noData && (b.broadcasts > 0 || b.channel_count > 0);
  const chans = b.channels.slice(0, 4), more = b.channels.length - chans.length;
  const num = (v, d) => (noData || v == null ? 'N/A' : fmt(v, d));
  const metric = (label, value, hint) => h('div', { class: 'bm', title: hint || null }, h('dt', {}, label), h('dd', { class: value === 'N/A' ? 'na' : '' }, value));
  const status = noData ? ['Schedule not ingested for this period', 'warn', 'event_busy'] : partial ? ['Partial schedule coverage (lower bound)', 'warn', 'event_available'] : hasSchedule ? ['Schedule data available', 'ok', 'check_circle'] : ['No scheduled broadcasts', 'neutral', 'remove_circle'];
  const change = !noData && b.change_pct != null ? h('span', { class: 'chg ' + (b.change_pct >= 0 ? 'up' : 'down') }, icon(b.change_pct >= 0 ? 'arrow_upward' : 'arrow_downward'), `${Math.abs(b.change_pct)}% vs previous period`) : null;
  return h('article', { class: 'card broadcaster-card bcard' + (selected ? ' sel' : ''), 'aria-label': `${b.name} broadcaster card` },
    h('div', { class: 'bc-head' }, BrandLogo(b, { size: 'card' }), h('div', { class: 'bc-id' }, h('h3', {}, b.name), h('small', {}, b.domain))),
    h('div', { class: 'bc-status' }, h('span', { class: `tag ${status[1]}` }, icon(status[2]), status[0]), change),
    h('dl', { class: 'broadcaster-metrics' },
      metric('Programmes', num(b.programmes)), metric('Scheduled broadcasts', num(b.broadcasts)),
      metric('Available channels', num(b.channel_count), chans.length ? b.channels.join(', ') : 'No channels in the schedule for this period'), metric('Scheduled hours', num(b.scheduled_hours, 1)),
      metric('Audience viewers', 'N/A', b.audience_note), metric('Audience share', 'N/A', b.audience_note)),
    b.coverage ? h('small', { class: 'bc-cov', title: b.coverage_note }, `Schedule coverage ${b.coverage.tv_pct == null ? 'N/A' : b.coverage.tv_pct + '%'} of ${b.coverage.days} days`) : null,
    !noData && b.upcoming_programmes != null ? h('small', { class: 'bc-cov' }, `${fmt(b.upcoming_programmes)} upcoming programmes`) : null,
    !noData && b.genres && b.genres.length ? h('div', { class: 'bc-extra', 'aria-label': `${b.name} genres` }, b.genres.slice(0, 3).map((g) => h('span', { class: 'badge' }, `${g.genre} ${g.programmes}`))) : null,
    chans.length ? h('div', { class: 'chan-list', 'aria-label': `${b.name} channels` }, [...chans.map((c) => h('span', { class: 'tag' }, c)), ...(more > 0 ? [h('span', { class: 'tag' }, `+${more}`)] : [])]) : null,
    h('div', { class: 'actions' }, h('button', { class: 'btn', 'aria-pressed': String(!!selected), onclick: () => onAnalytics(b), 'aria-label': `View analytics for ${b.name}` }, icon('analytics'), 'View analytics')));
}

Object.assign(U, { BroadcasterCard, Theme, ThemeToggle, ThemePreferences, setBrands, brandState, brandStatus, BrandHealthCard, BrandLogo, LegendLogo, WithLogo, BroadcasterSelector, Tooltip, Toast, Breadcrumbs, ProgressIndicator, ErrorState,
  Modal, Drawer, BottomSheet, Confirm, ProgrammeCard, NewsCard, Scatter, ChartCard, londonTime, londonDateTime, download, csvCell, safeUrl, Pagination: (...args) => U.Pager(...args) });
})();
