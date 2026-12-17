// Unit-renders the chart components in jsdom and asserts structure, accessibility and empty states.
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const web = path.join(__dirname, '..', '..', 'dashboard', 'web');
const dom = new JSDOM('<body><div id="tip" hidden></div><div id="toasts"></div></body>', { runScripts: 'outside-only', pretendToBeVisual: true, url: 'http://localhost/' });
const w = dom.window;
w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
w.eval(fs.readFileSync(path.join(web, 'components.js'), 'utf8'));
w.eval(fs.readFileSync(path.join(web, 'ui-extra.js'), 'utf8'));
const U = w.UI;
const count = (el, sel) => el.querySelectorAll(sel).length;

// line / area / bar / stacked / grouped
for (const type of ['line', 'area', 'bar', 'stacked-bar', 'grouped-bar', 'stacked-area']) {
  const el = U.SeriesChart({ type, labels: ['a', 'b', 'c'], series: [{ name: 'S1', values: [1, 2, 3] }, { name: 'S2', values: [3, null, 1] }], label: 'T' });
  assert(count(el, 'svg') === 1, type + ' renders an svg');
  assert(el.querySelector('svg').getAttribute('role') === 'img' && el.querySelector('svg').getAttribute('aria-label').includes('T'), type + ' accessible');
  assert(count(el, '[tabindex="0"]') >= 3, type + ' has keyboard-focusable data points');
  assert(count(el, '.legend span') === 2, type + ' legend');
}
assert(U.SeriesChart({ type: 'line', labels: [], series: [] }).textContent.includes('No data'), 'empty line chart');
assert(U.SeriesChart({ type: 'bar', labels: ['a'], series: [{ name: 'x', values: [null] }] }).textContent.includes('No data'), 'all-null series is empty not zero');

// metric card: N/A is not fabricated; change shown only when available
const na = U.MetricCard({ id: 'x', label: 'Viewers', icon: 'groups', available: false, value: null, source: 'none', classification: 'Unavailable data', tooltip: 'needs source' }, true);
assert(na.textContent.includes('N/A') && !/\d{3}/.test(na.querySelector('b').textContent), 'unavailable metric shows N/A');
const ok = U.MetricCard({ id: 'y', label: 'Broadcasts', icon: 'event', available: true, value: 120, previous: 100, change_pct: 20, unit: 'broadcasts', sparkline: [1, 2, 3], source: 'TVmaze', classification: 'Live API metadata', updated_at: '2026-01-01T00:00:00Z', tooltip: 't' }, true);
assert(ok.textContent.includes('20%') && count(ok, 'svg.spark') === 1 && ok.textContent.includes('TVmaze'), 'metric card change/sparkline/source');
const noCmp = U.MetricCard({ id: 'y', label: 'B', icon: 'event', available: true, value: 5, previous: 4, change_pct: 25, source: 'S', classification: 'Live API metadata' }, false);
assert(!noCmp.textContent.includes('25%'), 'comparison hidden when compare is off');

// provenance badges
assert(U.SourceBadge('demo', 'Synthetic demonstration data').className.includes('demo'), 'demo badge');
// doughnut, heatmap, calendar, bars
assert(count(U.Doughnut([{ k: 'a', v: 1 }, { k: 'b', v: 3 }], 'k', 'v'), 'circle') === 2, 'doughnut slices');
assert(count(U.CalendarHeatmap([{ date: '2026-07-01', value: 2 }, { date: '2026-07-09', value: 5 }]), 'rect') >= 14, 'calendar heatmap');
assert(U.CalendarHeatmap([]).textContent.includes('No data'), 'empty heatmap');
assert(count(U.ChannelBarChart([{ n: 'BBC', v: 5 }, { n: 'ITV', v: 2 }], 'n', 'v'), '.hbar') === 2, 'channel bars');
assert(U.ChannelBarChart([], 'n', 'v').textContent.includes('No data'), 'empty bars');
assert(U.Sparkline([1]).className === 'spark-none', 'sparkline needs two points');

// choropleth
const sq = (x) => ({ type: 'Polygon', coordinates: [[[x, 50], [x + 1, 50], [x + 1, 51], [x, 51], [x, 50]]] });
const geo = { attribution: 'ONS', features: [{ properties: { code: 'A', name: 'A' }, geometry: sq(0) }, { properties: { code: 'B', name: 'B' }, geometry: sq(2) }] };
const map = U.PopulationMap(geo, { A: 10, B: null }, 'people');
assert(count(map, 'path') === 2 && map.textContent.includes('ONS'), 'map paths + attribution');
assert(map.querySelectorAll('path')[1].getAttribute('aria-label').includes('N/A'), 'missing region labelled N/A');

// table, pager, selectors
const t = U.DataTable([{ h: 'N', k: 'n', sort: (r) => r.n }], [{ n: 2 }, { n: 1 }]);
t.querySelector('.th-btn').click();
assert(t.querySelector('td').textContent === '1', 'sortable table');
assert(U.DataTable([{ h: 'N', k: 'n' }], []).textContent.includes('No rows'), 'table empty state');
assert(count(U.PeriodSelector('week', () => {}), 'button[aria-checked="true"]') === 1, 'period selector');
let picked; U.ChannelSelector([{ channel_id: 'a', name: 'A' }, { channel_id: 'b', name: 'B' }], ['a'], (v) => { picked = v; }).querySelectorAll('button')[1].click();
assert.strictEqual(JSON.stringify(picked), '["a","b"]', 'channel multi-select');
const picker = U.DateRangePicker({ preset: 'last_30_days' }, () => {});
assert(count(picker, 'option') === 11 && picker.querySelector('.custom').hidden, 'date presets incl. custom');
assert(U.ExportButton((f) => `/x?format=${f}`).querySelectorAll('a').length === 2, 'export csv/json');
// no markup injection
const evil = U.DataTable([{ h: 'X', k: 'x' }], [{ x: '<img src=x onerror=alert(1)>' }]);
assert(count(evil, 'img') === 0, 'text is not parsed as HTML');

// ---- extended components (Brief 3) ----
// BrandLogo: opt-in, lazy, sized (no layout shift), descriptive alt, falls back to initials on error, never recoloured
U.setBrands({ enabled: false, broadcasters: [{ id: 'bbc', name: 'BBC', domain: 'bbc.co.uk', logo: null }], channels: { 'BBC One': 'bbc' } });
assert(U.BrandLogo('BBC One').classList.contains('initials') && U.BrandLogo('BBC One').textContent === 'BO', 'disabled -> initials');
U.setBrands({ enabled: true, attribution: 'Logos via Brandfetch', broadcasters: [{ id: 'bbc', name: 'BBC', domain: 'bbc.co.uk', logo: { url: 'https://cdn.brandfetch.io/bbc.co.uk?c=CID' } }], channels: { 'BBC One': 'bbc' } });
const bl = U.BrandLogo('BBC One', { size: 'lg' }), im = bl.querySelector('img');
assert(im && im.getAttribute('loading') === 'lazy' && im.getAttribute('alt') === 'BBC logo' && im.getAttribute('width') === '56' && im.getAttribute('decoding') === 'async', 'logo attrs');
assert(!im.getAttribute('src').includes('track') && im.getAttribute('src') === 'https://cdn.brandfetch.io/bbc.co.uk?c=CID', 'no extra tracking parameters');
im.dispatchEvent(new w.Event('error'));
assert(bl.classList.contains('initials') && bl.getAttribute('aria-label') === 'BBC (logo unavailable)', 'broken logo -> accessible fallback');
assert(U.BrandLogo('Dave').classList.contains('initials') && U.BrandLogo('Dave').textContent === 'DAV', 'unmatched channel keeps initials (no guessing)');
assert(U.BrandLogo('Netflix', { kind: 'streaming' }).querySelector('.material-symbols-outlined'), 'streaming fallback icon');
const sel = U.BroadcasterSelector([{ id: 'bbc', name: 'BBC' }, { id: 'itv', name: 'ITV' }], 'bbc', () => {});
assert(sel.querySelectorAll('button[aria-pressed="true"]').length === 1 && sel.getAttribute('role') === 'group', 'accessible broadcaster selection');

// ChartCard: header, accessible summary, zoom/pan, export menu, theme-neutral
const labs = Array.from({ length: 20 }, (_, i) => 'd' + i), cc = U.ChartCard({ title: 'Trend', subtitle: 'sub', labels: labs, series: [{ name: 'S', values: labs.map((_, i) => i) }], zoomable: true,
  build: (l, sr) => U.SeriesChart({ type: 'line', labels: l, series: sr, label: 'T' }) });
assert(cc.querySelector('p.sr').textContent.includes('20 periods from d0 to d19') && cc.querySelectorAll('.chart-tools button').length === 6, 'summary + 5 zoom tools + export');
cc.querySelector('[aria-label="Zoom in"]').click();
assert(cc.querySelector('p.sr').textContent.includes('10 periods'), 'zoom in halves the window');
cc.querySelector('[aria-label="Pan later"]').click();
assert(!cc.querySelector('[aria-label="Pan later"]').disabled || cc.querySelector('p.sr').textContent.includes('d19'), 'pan later');
cc.querySelector('[aria-label="Reset zoom"]').click();
assert(cc.querySelector('p.sr').textContent.includes('20 periods'), 'reset');
assert(cc.querySelectorAll('.menu-pop button').length === 3 && cc.querySelector('.menu-pop').hidden, 'export menu SVG/PNG/CSV, closed by default');
assert(U.ChartCard({ title: 'E', labels: ['a'], series: [{ name: 's', values: [1] }], zoomable: true, build: (l, sr) => U.SeriesChart({ type: 'bar', labels: l, series: sr }) }).querySelectorAll('.chart-tools button').length === 1, 'short series: export only');
assert(U.csvCell('=1+1') === "'=1+1" && U.csvCell('a,b') === '"a,b"', 'csv export neutralises formulas');

// Scatter: axes start at zero, accessible points, empty state
const sc = U.Scatter({ points: [{ x: 4, y: 10, label: 'A' }, { x: 8, y: 20, label: 'B' }], xLabel: 'Programmes', yLabel: 'Broadcasts' });
assert(sc.querySelectorAll('circle[tabindex="0"]').length === 2 && sc.querySelector('circle').getAttribute('aria-label').includes('Programmes 4'), 'scatter points focusable + labelled');
assert(U.Scatter({ points: [], xLabel: 'x', yLabel: 'y' }).textContent.includes('No data'), 'scatter empty');

// overlays: Modal traps focus, labels itself, restores focus; BottomSheet/Drawer share behaviour; Esc closes
const opener = w.document.createElement('button'); w.document.body.append(opener); opener.focus();
const md = U.Modal({ title: 'Hello', content: w.document.createElement('div') });
assert(md.root.getAttribute('role') === 'dialog' && md.root.getAttribute('aria-modal') === 'true' && md.root.getAttribute('aria-labelledby'), 'modal semantics');
assert(w.document.activeElement.getAttribute('aria-label') === 'Close', 'focus moves into modal');
w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
assert(!w.document.body.contains(md.root) && w.document.activeElement === opener, 'Esc closes and restores focus');
assert(U.BottomSheet({ title: 'F', content: w.document.createElement('div') }).root.classList.contains('sheet'), 'bottom sheet');
w.document.querySelector('.sheet [aria-label="Close"]').click(); assert(!w.document.querySelector('.sheet'), 'sheet closes');
let confirmed = 0; U.Confirm({ title: 'Sure?', message: 'm', onConfirm: () => confirmed++ }); w.document.querySelector('.modal .btn.primary').click(); assert(confirmed === 1, 'confirm dialog');

// toast, error state, progress, breadcrumbs, news card
assert(U.Toast('boom', 'err').getAttribute('role') === 'alert' && U.Toast('ok', 'ok').getAttribute('role') === 'status', 'toast roles');
assert(U.ErrorState({ message: 'x', retry: () => {} }).getAttribute('role') === 'alert' && U.ErrorState({ message: 'x', retry: () => {} }).querySelector('button'), 'error state');
const pr = U.ProgressIndicator(25, 100, 'Reach'); assert(pr.querySelector('[role=progressbar]').getAttribute('aria-valuenow') === '25', 'progress semantics');
assert(U.Breadcrumbs([{ label: 'A' }, { label: 'B' }]).querySelector('[aria-current=page]').textContent === 'B', 'breadcrumbs');
const nc = U.NewsCard({ publisher_id: 'bbc', publisher: 'BBC News', headline: '<img src=x onerror=alert(1)>', description: 'd', url: 'https://www.bbc.co.uk/news/a', category: 'UK', published_at: '2026-12-16T10:00:00Z' });
assert(nc.querySelectorAll('h3 img, p img').length === 0 && nc.querySelector('a').getAttribute('rel') === 'noopener noreferrer' && nc.querySelector('a').getAttribute('target') === '_blank', 'news card: text only, safe external links');
assert(nc.querySelector('time').getAttribute('datetime') === '2026-12-16T10:00:00Z', 'news card: machine-readable time');
const pc = U.ProgrammeCard({ programme_id: 1, programme_name: 'Show', network: 'BBC One', genres: ['Drama'], programme_rating: 8, image: 'http://insecure/x.jpg' }, () => {});
assert(pc.querySelectorAll('img[alt$="artwork"]').length === 0, 'programme card rejects non-https images');
const bc = U.BroadcasterCard({ id: 'bbc', name: 'BBC', domain: 'bbc.co.uk', channels: ['BBC One'], channel_count: 1, programmes: 3, broadcasts: 9, scheduled_hours: 4.5, sparkline: [1, 2, 3], change_pct: 10, audience_note: 'n' }, () => {});
assert(bc.textContent.includes('N/A') && bc.querySelector('button').getAttribute('aria-label') === 'View analytics for BBC', 'broadcaster card: audience N/A + action');
assert(bc.querySelector('.chan-list').textContent.includes('BBC One') && !/\[object/.test(bc.textContent), 'broadcaster card lists channel names, not [object ...]');
assert(!/\[object/.test(U.BroadcasterCard({ id: 'x', name: 'X', domain: 'x.com', channels: ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'], channel_count: 8, programmes: 1, broadcasts: 1, scheduled_hours: 1, sparkline: [], change_pct: null, audience_note: 'n' }, () => {}).textContent), 'broadcaster card with overflow tag');
// theme
w.localStorage.setItem('theme-mode', 'dark'); U.Theme.apply(); assert(w.document.documentElement.dataset.theme === 'dark' && w.document.documentElement.dataset.themeMode === 'dark', 'theme dark');
w.localStorage.setItem('theme-mode', 'light'); U.Theme.apply(); assert(w.document.documentElement.dataset.theme === 'light', 'theme light');
console.log('charts.test.js: all assertions passed');
