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
w.eval(fs.readFileSync(path.join(web, 'views-providers.js'), 'utf8'));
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
// ---- BrandLogo: parent-broadcaster logos, every state, never a broken-image box ----
const BBC = { id: 'bbc', name: 'BBC', domain: 'bbc.co.uk', logo: { url: 'https://cdn.brandfetch.io/bbc.co.uk?c=CID' } };
const ITV = { id: 'itv', name: 'ITV', domain: 'itv.com', logo: { url: 'https://cdn.brandfetch.io/itv.com?c=CID' } };
const resetBrands = (enabled, list = [BBC, ITV], channels = { 'BBC One': 'bbc', 'BBC Two': 'bbc', ITVX: 'itv', 5: 'channel5' }) => { U.brandState.failed.clear(); U.brandState.loaded.clear(); U.setBrands({ enabled, attribution: 'Logos via Brandfetch', broadcasters: list, channels }); };
const timers = []; const realSet = w.setTimeout, realClear = w.clearTimeout; w.setTimeout = (fn, ms) => { timers.push({ fn, ms }); return timers.length; }; w.clearTimeout = (id) => { if (timers[id - 1]) timers[id - 1].cleared = true; };
const decode = (img, n = 64) => { Object.defineProperty(img, 'naturalWidth', { value: n, configurable: true }); img.dispatchEvent(new w.Event('load')); };

resetBrands(false, [{ ...BBC, logo: null }]);
assert(U.BrandLogo('BBC One').classList.contains('initials') && U.BrandLogo('BBC One').textContent === 'BO' && !U.BrandLogo('BBC One').querySelector('img'), 'disabled -> initials, no image requested');

resetBrands(true);
let bl = U.BrandLogo('BBC One', { size: 'lg' }), im = bl.querySelector('img');
assert(im && bl.classList.contains('loading') && bl.classList.contains('initials') && bl.classList.contains('sz-card'), 'loading: initials hold the space, image loads hidden, lg maps to the card size');
assert(im.getAttribute('src') === 'https://cdn.brandfetch.io/bbc.co.uk?c=CID' && !/[?&](utm_|track|ref)/.test(im.getAttribute('src')) && im.getAttribute('decoding') === 'async', 'exact URL, no tracking parameters');
assert(im.getAttribute('referrerpolicy') === 'strict-origin-when-cross-origin', 'origin is sent (Brandfetch requires it), path is not');
assert(im.getAttribute('alt') === 'BBC logo (parent broadcaster of BBC One)' && bl.getAttribute('title').includes('broadcaster logo'), 'parent logo is never labelled as the channel logo');
decode(im);
assert(!bl.classList.contains('initials') && !bl.classList.contains('loading') && bl.querySelector('img.ready') && U.brandState.loaded.has('bbc.co.uk'), 'loaded -> logo shown, initials gone');
assert(U.BrandLogo('BBC', { size: 'rank' }).querySelector('img').getAttribute('alt') === 'BBC logo', 'a broadcaster named directly keeps a plain alt');

resetBrands(true);
bl = U.BrandLogo('BBC One'); im = bl.querySelector('img'); im.dispatchEvent(new w.Event('error'));
assert(bl.classList.contains('initials') && !bl.querySelector('img') && U.brandStatus().failed[0].domain === 'bbc.co.uk' && U.brandStatus().failed[0].reason === 'blocked or unavailable', 'error -> fallback, failure recorded with a reason');
assert(!U.BrandLogo('BBC Two').querySelector('img') && U.BrandLogo('BBC Two').classList.contains('initials'), 'a domain that failed is not requested again this session (duplicate-request prevention)');
assert(U.BrandLogo('ITVX').querySelector('img'), 'other broadcasters are unaffected by one failure');

resetBrands(true);
bl = U.BrandLogo('BBC One'); im = bl.querySelector('img'); Object.defineProperty(im, 'naturalWidth', { value: 0, configurable: true }); im.dispatchEvent(new w.Event('load'));
assert(bl.classList.contains('initials') && U.brandStatus().failed[0].reason === 'empty image', 'a 0-pixel "image" is a failure, not a blank box');

// timeout: the clock only starts when the logo is on screen (lazy loading must not trigger a false timeout)
resetBrands(true); timers.length = 0;
const observers = []; w.IntersectionObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
bl = U.BrandLogo('BBC One'); im = bl.querySelector('img');
assert(timers.length === 0 && im.getAttribute('loading') === 'lazy', 'lazy image, no timeout armed while off screen');
observers[0].cb([{ isIntersecting: false }]); assert(timers.length === 0, 'still off screen: still no timeout');
observers[0].cb([{ isIntersecting: true }]); assert(timers.length === 1 && timers[0].ms === 8000, 'on screen: 8 s timeout armed');
timers[0].fn(); assert(bl.classList.contains('initials') && U.brandStatus().failed[0].reason === 'timed out', 'timeout -> fallback');
delete w.IntersectionObserver;
w.setTimeout = realSet; w.clearTimeout = realClear;

// size scale (desktop/tablet/mobile pixel values are CSS; the class names are the contract)
resetBrands(true);
for (const [size, cls] of [['card', 'sz-card'], ['rank', 'sz-rank'], ['table', 'sz-table'], ['legend', 'sz-legend'], ['filter', 'sz-filter'], ['lg', 'sz-card'], ['md', 'sz-rank'], ['sm', 'sz-filter']]) assert(U.BrandLogo('BBC One', { size }).classList.contains(cls), `size ${size} -> ${cls}`);
// unmatched or hostile names: initials only, never HTML, never a guessed logo
assert(U.BrandLogo('Dave').classList.contains('initials') && U.BrandLogo('Dave').textContent === 'DAV' && !U.BrandLogo('Dave').querySelector('img'), 'unmatched channel keeps initials (no guessing)');
const hostile = U.BrandLogo('<img src=x onerror=alert(1)>'); assert(!hostile.querySelector('img') && hostile.classList.contains('initials'), 'hostile channel name is text');
assert(U.BrandLogo('Netflix', { kind: 'streaming' }).querySelector('.material-symbols-outlined'), 'streaming fallback icon');
assert(U.LegendLogo('Dave') === null && U.LegendLogo('BBC One').querySelector('img') && (resetBrands(false), U.LegendLogo('BBC One') === null), 'legend logos only for known broadcasters, and only when enabled');

// monitoring card: says plainly why logos are missing
resetBrands(false); assert(/switched off.*BRANDFETCH_ENABLED/.test(U.BrandHealthCard().textContent) && U.BrandHealthCard().textContent.includes('Off'), 'health card: logos off');
resetBrands(true); const hc = U.BrandLogo('BBC One'); hc.querySelector('img').dispatchEvent(new w.Event('error'));
assert(/did not serve 1 of 2/.test(U.BrandHealthCard().textContent) && /allowed domains/.test(U.BrandHealthCard().textContent) && U.BrandHealthCard().textContent.includes('Fallback (blocked or unavailable)'), 'health card: names the failure and the fix');
resetBrands(true); const ok2 = U.BrandLogo('ITVX'); decode(ok2.querySelector('img')); assert(/1 of 2 broadcaster logos loaded/.test(U.BrandHealthCard().textContent), 'health card: success');
resetBrands(true, [BBC, ITV]);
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
// ---- data providers: every state has an icon AND a text label, messages are inert text ----
const STATES = { connected: ['Connected', 'ok', 'check_circle'], connecting: ['Connecting', 'info', 'pending'], synchronising: ['Synchronising', 'info', 'sync'],
  api_key_required: ['API key required', 'warn', 'key'], authentication_failed: ['Authentication failed', 'bad', 'lock'], rate_limit_exceeded: ['Rate limit exceeded', 'warn', 'speed'],
  no_active_livestream: ['No active livestream', 'neutral', 'videocam_off'], licence_required: ['Licence required', 'warn', 'badge'], stale_data: ['Stale data', 'warn', 'schedule'],
  provider_disabled: ['Provider disabled', 'neutral', 'block'], connection_failed: ['Connection failed', 'bad', 'cloud_off'] };
const provOf = (state, extra = {}) => ({ id: 'x', name: 'Source', state, state_label: STATES[state][0], severity: STATES[state][1], icon: STATES[state][2], message: `msg for ${state}`,
  source: 'S', classification: 'C', refresh_frequency: 'Every 60s', last_success_local: null, published_at: null, licence: 'L', attribution: 'A', syncing: false, ...extra });
for (const st of Object.keys(STATES)) {
  const b = U.ProviderBadge(provOf(st));
  assert(b.textContent.includes(STATES[st][0]) && b.querySelector('.material-symbols-outlined').textContent === STATES[st][2], `provider badge ${st}: label and icon, not colour alone`);
  assert(b.classList.contains(`sev-${STATES[st][1]}`) && b.getAttribute('role') === 'status', `provider badge ${st}: severity class and status role`);
  const card = U.ProviderCard(provOf(st));
  assert(card.textContent.includes(`msg for ${st}`) && card.textContent.includes('Never') && card.textContent.includes('Every 60s'), `provider card ${st}: message, refresh frequency, last sync`);
}
assert(Object.keys(STATES).length === 11, 'eleven provider states are covered');
const evilProv = U.ProviderCard(provOf('connection_failed', { message: '<img src=x onerror=alert(1)><script>x()</script>', name: '<b>n</b>' }));
assert(evilProv.querySelectorAll('img, script, b').length === 0 && evilProv.textContent.includes('<script>'), 'provider messages render as inert text');
assert(U.ProviderBadge(provOf('synchronising', { syncing: true })).classList.contains('spin'), 'synchronising badge animates');
const strip = U.ProvidersStrip([provOf('connected'), provOf('provider_disabled'), provOf('licence_required')]);
assert(strip.querySelectorAll('.pill').length === 3 && strip.textContent.includes('Licence required'), 'sources strip lists every provider with its state');
const quota = U.QuotaMeter({ used: 526, limit: 10000, guard_at: 9000, resets_at: '2026-12-18T08:00:00Z' });
assert(quota.querySelector('[role=progressbar]').getAttribute('aria-valuenow') === '526' && quota.textContent.includes('pauses at 9,000'), 'quota meter');
const ch = (o) => U.YouTubeChannelCard({ key: 'k', name: 'Sky News', handle: '@SkyNews', domain: 'sky.com', logo: null, url: 'https://www.youtube.com/channel/UC1', state: 'connected', message: '2 live streams',
  total_viewers: 6250, stream_count: 2, streams: [{ video_id: 'a', title: 'Live <b>one</b>', viewers: 6000, started_at: '2026-12-17T08:00:00Z', url: 'https://www.youtube.com/watch?v=a' }, { video_id: 'b', title: 'Hidden', viewers: null, started_at: null, url: 'https://www.youtube.com/watch?v=b' }], ...o });
const live = ch({});
assert(live.textContent.includes('6,250') && live.textContent.includes('across 2 streams') && live.textContent.includes('count hidden') && !live.querySelector('li b'), 'channel card: total, streams, hidden counts, inert titles');
assert(live.querySelector('a[target=_blank]').rel === 'noopener noreferrer', 'external links are noopener');
const none = ch({ state: 'no_active_livestream', message: 'No livestream is broadcasting right now.', total_viewers: null, stream_count: 0, streams: [] });
assert(none.querySelector('.big b').textContent === 'N/A' && none.textContent.includes('No livestream'), 'channel card without a stream shows N/A, never 0');
// an unavailable metric explains why instead of showing a generic label
const naReason = U.MetricCard({ id: 'total_viewers', label: 'Total audience viewers', icon: 'groups', available: false, value: null, unit: 'viewers', sparkline: [], source: 'UK audience measurement', classification: 'Unavailable data', updated_at: null, tooltip: 't', reason: 'No UK audience source connected. BARB is optional and disabled.' }, false);
assert(naReason.textContent.includes('N/A') && naReason.querySelector('.reason').textContent.includes('BARB is optional') && !naReason.textContent.includes('none connected'), 'N/A metric shows a specific reason');
// theme
w.localStorage.setItem('theme-mode', 'dark'); U.Theme.apply(); assert(w.document.documentElement.dataset.theme === 'dark' && w.document.documentElement.dataset.themeMode === 'dark', 'theme dark');
w.localStorage.setItem('theme-mode', 'light'); U.Theme.apply(); assert(w.document.documentElement.dataset.theme === 'light', 'theme light');
console.log('charts.test.js: all assertions passed');
