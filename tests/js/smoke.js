// Renders every dashboard section in jsdom against a running server and fails on errors/empty views.
// Usage: npm i --no-save jsdom && node tests/js/smoke.js http://127.0.0.1:8051
const { JSDOM } = require('jsdom');
const fs = require('fs');
const path = require('path');
const base = process.argv[2] || 'http://127.0.0.1:8051';
const web = path.join(__dirname, '..', '..', 'dashboard', 'web');
const SECTIONS = ['overview', 'weekly', 'monthly', 'yearly', 'population', 'channels', 'streaming', 'youtube', 'schedule', 'news', 'catalogue', 'audience', 'uk-tv', 'data-catalogue', 'data-products', 'pipelines', 'monitoring', 'quality', 'infrastructure', 'deployments', 'health', 'ingestion', 'settings', 'docs', 'theme', 'broadcasters', 'streaming-schedule', 'people', 'search', 'api-explorer', 'data-sources', 'programme/82', 'episode/1', 'person/1'];
const DEMO = process.argv[3] === 'demo';
(async () => {
  const html = fs.readFileSync(path.join(web, 'index.html'), 'utf8');
  const dom = new JSDOM(html, { url: base + '/?legacy=1', runScripts: 'outside-only', pretendToBeVisual: true });
  const w = dom.window; const errors = [];
  w.document.querySelectorAll('script, link').forEach((el) => el.remove()); // scripts are evaluated manually below
  w.AbortController = AbortController; w.fetch = (u, o) => fetch(base + u, o);   // Node's AbortController: fetch rejects jsdom's signal
  w.matchMedia = () => ({ matches: true, addEventListener() {}, removeEventListener() {} }); w.scrollTo = () => {};
  w.addEventListener('error', (e) => errors.push(e.message));
  if (DEMO) w.localStorage.setItem('filters', JSON.stringify({ preset: 'last_30_days', demo: true, compare: true, granularity: 'day' }));
  for (const f of ['components.js', 'ui-extra.js', 'ui-shell.js', 'views-platform.js', 'views-providers.js', 'views-tvmaze.js', 'app.js']) w.eval(fs.readFileSync(path.join(web, f), 'utf8'));
  let failed = false;
  for (const s of SECTIONS) {
    w.location.hash = '#/' + s;
    const main = w.document.querySelector('#main');
    const rendered = () => main.children.length > 0 && main.querySelectorAll('.skel').length === 0;
    await new Promise((r) => setTimeout(r, 3000));
    for (let t = 0; t < 22 && !rendered(); t++) await new Promise((r) => setTimeout(r, 1000));   // a cold server can take several seconds on its first aggregation
    const ok = rendered();
    console.log(`${ok ? 'PASS' : 'FAIL'} ${s}`); failed ||= !ok;
  }
  const toasts = [...w.document.querySelectorAll('.toast')].map((t) => t.textContent);
  if (toasts.length || errors.length) { console.log('FAIL toasts/errors', toasts, errors); failed = true; }
  process.exit(failed ? 1 : 0);
})();
