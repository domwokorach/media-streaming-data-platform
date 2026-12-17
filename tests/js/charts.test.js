// Unit-renders the chart components in jsdom and asserts structure, accessibility and empty states.
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const web = path.join(__dirname, '..', '..', 'dashboard', 'web');
const dom = new JSDOM('<body><div id="tip" hidden></div></body>', { runScripts: 'outside-only', pretendToBeVisual: true });
const w = dom.window;
w.matchMedia = () => ({ matches: false });
w.eval(fs.readFileSync(path.join(web, 'components.js'), 'utf8'));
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
console.log('charts.test.js: all assertions passed');
