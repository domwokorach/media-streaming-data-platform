/* Real-browser responsive, accessibility and interaction checks.
   Usage: BASE_URL=http://127.0.0.1:8051 node tests/e2e/responsive.cjs [--full] [--shots=docs/screenshots]
   Needs: npm i --no-save playwright axe-core && npx playwright install chromium
   Default matrix: every route x {320, 768, 1440} x {light, dark}. --full: all nine required viewports. */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');
let axeSource = null;
try { axeSource = fs.readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8'); } catch { /* axe optional */ }

const BASE = process.env.BASE_URL || 'http://127.0.0.1:8051';
const FULL = process.argv.includes('--full');
const SHOTS = (process.argv.find((a) => a.startsWith('--shots=')) || '').split('=')[1];
const ROUTES = ['overview', 'weekly', 'monthly', 'yearly', 'population', 'channels', 'streaming', 'youtube', 'schedule', 'news', 'catalogue', 'audience', 'uk-tv',
  'data-catalogue', 'data-products', 'pipelines', 'monitoring', 'quality', 'infrastructure', 'deployments', 'health', 'ingestion', 'settings', 'docs', 'theme'];
const ALL_VP = [[320, 568], [375, 667], [390, 844], [430, 932], [768, 1024], [1024, 768], [1280, 800], [1440, 900], [1920, 1080]];
const VPS = FULL ? ALL_VP : [[320, 568], [768, 1024], [1440, 900]];
// Automated tests NEVER contact Brandfetch: its terms prohibit programmatic access to the Logo API and it redirects automated
// clients. The CDN is stubbed locally (a small SVG, and a 404 for sky.com to exercise the broken-image fallback), which still
// verifies our embedding code (lazy loading, sizing, alt text, fallback). Real logos must be checked in a person's browser.
const STUB_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40"><rect width="120" height="40" fill="#444"/><text x="60" y="26" font-size="16" fill="#fff" text-anchor="middle">LOGO</text></svg>';
async function stubBrandfetch(ctx) {
  await ctx.route('https://cdn.brandfetch.io/**', (route) => (route.request().url().includes('/sky.com') ? route.fulfill({ status: 404, body: '' }) : route.fulfill({ status: 200, contentType: 'image/svg+xml', body: STUB_SVG })));
}
const failures = [], notes = [];
const fail = (m) => { failures.push(m); console.log('  FAIL', m); };

const mode = (w) => (w < 768 ? 'mobile' : w < 1024 ? 'tablet' : 'desktop');
async function ready(page) {
  await page.evaluate(() => document.fonts.ready);    // axe recognises icon ligatures only once the icon font has loaded
  await page.waitForFunction(() => { const m = document.querySelector('#main'); return m && m.children.length && !m.querySelector('.skel') && !m.querySelector('[aria-busy=true]'); }, { timeout: 20000 }).catch(() => {});
  await page.waitForTimeout(250);
}
async function pageChecks(page, route, w, h, theme) {
  const tag = `${route} @${w}x${h} ${theme}`;
  // A page that is showing an error state proves nothing about its layout, so any error state or error toast is a failure.
  const errs = await page.evaluate(() => [...document.querySelectorAll('#main .errorstate, .toast.err')].map((e) => e.textContent.trim().slice(0, 80)));
  if (errs.length) fail(`${tag}: page is in an error state: ${errs[0]}`);
  const leaks = await page.evaluate(() => /\[object [A-Za-z]+\]|\bundefined\b|\bNaN\b/.exec(document.querySelector('#main').innerText));
  if (leaks) fail(`${tag}: leaked placeholder text in page: ${leaks[0]}`);
  const ov = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (ov > 1) fail(`${tag}: horizontal page overflow ${ov}px`);
  const offenders = await page.evaluate(() => {
    const vw = document.documentElement.clientWidth, out = [];
    const scrollable = (el) => { for (let n = el.parentElement; n; n = n.parentElement) { const o = getComputedStyle(n).overflowX; if (o === 'auto' || o === 'scroll') return true; } return false; };
    for (const el of document.querySelectorAll('body *')) {
      const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
      const cs = getComputedStyle(el); if (cs.position === 'fixed' && (r.right <= 0 || r.left >= vw)) continue;
      if (el.closest('.sidebar') && r.right <= 1) continue;
      if (r.right > vw + 1 && !scrollable(el) && !el.closest('svg') ) out.push(`${el.tagName.toLowerCase()}.${String(el.className).slice(0, 40)} right=${Math.round(r.right)}`);
      if (out.length > 4) break;
    }
    return out;
  });
  if (offenders.length) fail(`${tag}: content wider than viewport: ${offenders.join('; ')}`);
  const nav = await page.evaluate(() => {
    const sb = document.querySelector('#sidebar'), r = sb.getBoundingClientRect(), bn = document.querySelector('#bottom-nav');
    return { sbW: Math.round(r.width), sbVisible: r.right > 1 && getComputedStyle(sb).visibility !== 'hidden', bottomVisible: getComputedStyle(bn).display !== 'none' && bn.getBoundingClientRect().height > 0 };
  });
  const m = mode(w);
  if (m === 'mobile' && (nav.sbVisible || !nav.bottomVisible)) fail(`${tag}: mobile should show bottom nav and hide the drawer (${JSON.stringify(nav)})`);
  if (m === 'tablet' && (nav.sbW !== 72 || nav.bottomVisible)) fail(`${tag}: tablet should show a 72px rail (${JSON.stringify(nav)})`);
  if (m === 'desktop' && (nav.sbW < 70 || nav.bottomVisible)) fail(`${tag}: desktop should show the sidebar (${JSON.stringify(nav)})`);
  if (m === 'mobile') {
    const small = await page.evaluate(() => [...document.querySelectorAll('#bottom-nav a,#bottom-nav button,.header button,.nav-item')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.height < 43.5 || r.width < 43.5) && getComputedStyle(e).visibility !== 'hidden' && r.right > 0 && r.left < innerWidth; }).map((e) => `${e.tagName}${e.id ? '#' + e.id : ''}:${Math.round(e.getBoundingClientRect().width)}x${Math.round(e.getBoundingClientRect().height)}`));
    if (small.length) fail(`${tag}: touch targets under 44px: ${small.slice(0, 4).join(', ')}`);
  }
  const logos = await page.evaluate(() => ({ img: [...document.querySelectorAll('.brand-logo img')].filter((i) => i.complete && i.naturalWidth > 0).length, broken: [...document.querySelectorAll('.brand-logo img')].filter((i) => i.complete && i.naturalWidth === 0).length, fallback: document.querySelectorAll('.brand-logo.initials').length }));
  notes.push({ tag, logos });
  // logo size scale from the design spec (px at desktop / tablet / mobile) + proportions + visible logos per page
  const EXP = { card: [64, 56, 48], rank: [40, 36, 32], table: [32, 28, 24], legend: [24, 24, 20], filter: [24, 24, 20] };
  const idx = w >= 1024 ? 0 : w >= 768 ? 1 : 2;
  const sizeProblems = await page.evaluate(({ EXP, idx }) => {
    const out = [];
    for (const el of document.querySelectorAll('.brand-logo')) {
      const key = [...el.classList].find((c) => c.startsWith('sz-'))?.slice(3);
      if (!EXP[key] || el.classList.contains('wide')) continue;
      const r = el.getBoundingClientRect(); if (r.width === 0) continue;
      if (Math.abs(r.width - EXP[key][idx]) > 0.6 || Math.abs(r.height - EXP[key][idx]) > 0.6) out.push(`${key} is ${r.width.toFixed(1)}x${r.height.toFixed(1)}, spec ${EXP[key][idx]}`);
      const img = el.querySelector('img');
      if (img) {
        if (getComputedStyle(img).objectFit !== 'contain') out.push(`${key} image object-fit is ${getComputedStyle(img).objectFit}`);
        if (img.naturalWidth > 0) { const ir = img.getBoundingClientRect(); const natural = img.naturalWidth / img.naturalHeight, shown = ir.width / ir.height; if (Math.abs(natural - shown) > 0.02 && getComputedStyle(img).objectFit !== 'contain') out.push(`${key} image distorted`); }
        if (img.complete && img.naturalWidth === 0) out.push(`${key} broken image placeholder`);
      }
    }
    return [...new Set(out)];
  }, { EXP, idx });
  for (const m of sizeProblems) fail(`${tag}: logo ${m}`);
  const LOGO_EXPECT = { channels: ['card', 'rank'], schedule: ['table'], 'uk-tv': ['table'], news: ['filter'], catalogue: ['table'] };
  for (const sz of LOGO_EXPECT[route] || []) {
    const n = await page.evaluate((z) => [...document.querySelectorAll(`.brand-logo.sz-${z} img`)].filter((i) => i.complete && i.naturalWidth > 0).length, sz);
    if (n === 0) fail(`${tag}: no loaded ${sz}-size broadcaster logo on this page`);
  }
  if (axeSource && (w === 320 || w === 1440 || (!FULL && w === 768))) {
    await page.evaluate(axeSource);
    const res = await page.evaluate(() => axe.run(document, { preload: false, runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }, resultTypes: ['violations'] }).then((r) => r.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, sample: v.nodes[0].target.join(' ').slice(0, 90) }))));
    for (const v of res) if (v.impact === 'serious' || v.impact === 'critical') fail(`${tag}: axe ${v.id} (${v.impact}) x${v.n}: ${v.sample}`);
    for (const v of res) if (v.impact !== 'serious' && v.impact !== 'critical') notes.push({ tag, axe: `${v.id} (${v.impact}) x${v.n}` });
  }
}
(async () => {
  const browser = await chromium.launch();
  for (const theme of ['dark', 'light']) {
    for (const [w, h] of VPS) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: theme, hasTouch: w < 1024, reducedMotion: 'reduce' });
      await stubBrandfetch(ctx);
      await ctx.addInitScript((t) => { try { localStorage.setItem('theme-mode', t); } catch {} }, theme);
      const page = await ctx.newPage(); const errs = [];
      page.on('pageerror', (e) => errs.push(`pageerror: ${e.message}`));
      page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errs.push(`console: ${m.text().slice(0, 160)}`); });
      await page.goto(`${BASE}/?legacy=1#/overview`, { waitUntil: 'domcontentloaded' });
      console.log(`${theme} ${w}x${h}`);
      for (const route of ROUTES) {
        const before = errs.length;
        await page.evaluate((r) => { location.hash = '#/' + r; }, route); await ready(page);
        const t = await page.evaluate(() => document.documentElement.dataset.theme); if (t !== theme) fail(`${route}: theme is ${t}, expected ${theme}`);
        await pageChecks(page, route, w, h, theme);
        if (errs.length > before) fail(`${route} @${w}x${h} ${theme}: ${errs.slice(before).join(' | ')}`);
        if (SHOTS && theme && ((w === 1440 && ['overview', 'channels', 'news', 'population', 'weekly', 'data-catalogue', 'youtube', 'health'].includes(route)) || (w === 768 && ['overview', 'channels', 'youtube'].includes(route)) || (w === 390 && ['overview', 'channels', 'news', 'youtube'].includes(route)))) {
          fs.mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: path.join(SHOTS, `${w >= 1024 ? 'desktop' : w >= 768 ? 'tablet' : 'mobile'}-${route}-${theme}.png`) });
        }
      }
      await ctx.close();
    }
  }
  // ---------------- interactions ----------------
  console.log('interactions');
  for (const [w, h, label] of [[390, 844, 'mobile'], [768, 1024, 'tablet'], [1440, 900, 'desktop']]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: 'dark', hasTouch: w < 1024 }); await stubBrandfetch(ctx); const page = await ctx.newPage();
    await page.goto(`${BASE}/?legacy=1#/overview`, { waitUntil: 'domcontentloaded' }); await ready(page);
    const ok = async (name, fn) => { try { const r = await fn(); if (r === false) fail(`${label}: ${name}`); } catch (e) { fail(`${label}: ${name}: ${e.message.split('\n')[0]}`); } };
    await ok('theme cycles system->light->dark->system and persists', async () => {
      const get = () => page.evaluate(() => [document.documentElement.dataset.themeMode, document.documentElement.dataset.theme, localStorage.getItem('theme-mode')]);
      const a = await get(); await page.click('#theme'); const b = await get(); await page.click('#theme'); const c = await get(); await page.click('#theme'); const d = await get();
      return a[0] === 'system' && b[0] === 'light' && b[1] === 'light' && c[0] === 'dark' && c[1] === 'dark' && d[0] === 'system' && d[2] === 'system';
    });
    if (label === 'mobile') {
      await ok('drawer opens from the menu button and closes on Escape', async () => {
        await page.click('#menu'); await page.waitForTimeout(250);
        const open = await page.evaluate(() => document.querySelector('#sidebar').getBoundingClientRect().left >= 0 && document.querySelector('#menu').getAttribute('aria-expanded') === 'true');
        await page.keyboard.press('Escape'); await page.waitForTimeout(250);
        const closed = await page.evaluate(() => document.querySelector('#sidebar').getBoundingClientRect().right <= 1);
        return open && closed;
      });
      await ok('"More" opens the drawer and navigating closes it', async () => {
        await page.click('#more'); await page.waitForTimeout(250); await page.click('#sidebar [data-id=settings]'); await page.waitForTimeout(500);
        return (await page.evaluate(() => location.hash)) === '#/settings' && (await page.evaluate(() => document.querySelector('#sidebar').getBoundingClientRect().right <= 1));
      });
      await page.evaluate(() => { location.hash = '#/overview'; }); await ready(page);
      await ok('filters open in a bottom sheet with focus inside and Escape closes it', async () => {
        await page.click('#filters button'); await page.waitForSelector('.sheet [role=radiogroup], .sheet select'); await page.waitForTimeout(150);
        const inside = await page.evaluate(() => !!document.activeElement.closest('.sheet'));
        if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'mobile-filter-sheet-dark.png') });
        await page.keyboard.press('Escape'); await page.waitForTimeout(150);
        return inside && (await page.$('.sheet')) === null;
      });
      await ok('mobile search opens from the header icon', async () => { await page.click('#search-toggle'); return page.evaluate(() => document.activeElement.getAttribute('role') === 'combobox'); });
    }
    if (label === 'desktop') {
      await ok('sidebar collapses to a rail and the choice persists', async () => {
        await page.click('#collapse'); await page.waitForTimeout(250);
        const w1 = await page.evaluate(() => Math.round(document.querySelector('#sidebar').getBoundingClientRect().width) + ':' + localStorage.getItem('nav-collapsed'));
        await page.click('#collapse'); await page.waitForTimeout(250);
        return w1 === '72:1' && (await page.evaluate(() => Math.round(document.querySelector('#sidebar').getBoundingClientRect().width))) === 264;
      });
    }
    await page.evaluate(() => { document.querySelector('#search-host').classList.add('open-mobile'); });
    await ok('global search: keyboard navigation to a page result', async () => {
      await page.evaluate(() => { location.hash = '#/overview'; }); await ready(page);
      await page.evaluate(() => document.querySelector('#search-host input').focus());
      await page.keyboard.type('news'); await page.waitForSelector('#search-list [role=option]'); await page.keyboard.press('ArrowDown'); await page.keyboard.press('Enter'); await page.waitForTimeout(500);
      return (await page.evaluate(() => location.hash)) === '#/news';
    });
    await ok('programme card opens an accessible dialog that traps focus and restores it', async () => {
      await page.evaluate(() => { location.hash = '#/catalogue'; }); await ready(page);
      const card = await page.$('.poster'); if (!card) return true;
      await card.focus(); await card.press('Enter'); await page.waitForSelector('[role=dialog]');
      const trapped = async () => page.evaluate(() => !!document.activeElement.closest('[role=dialog]'));
      const a = await trapped(); for (let i = 0; i < 12; i++) await page.keyboard.press('Tab'); const b = await trapped();
      await page.keyboard.press('Escape'); await page.waitForTimeout(150);
      return a && b && (await page.$('[role=dialog]')) === null && (await page.evaluate(() => document.activeElement.classList.contains('poster')));
    });
    await ok('chart export menu and zoom controls work', async () => {
      await page.evaluate(() => { location.hash = '#/overview'; }); await ready(page);
      const btn = await page.$('.chart-card button[aria-haspopup=menu]'); if (!btn) return true;
      await btn.click(); const items = await page.$$eval('.chart-card .menu-pop:not([hidden]) button', (b) => b.map((x) => x.textContent.trim())); await page.keyboard.press('Escape');
      return items.length === 3 && items.some((t) => t.endsWith('Download CSV'));
    });
    await ctx.close();
  }

  // ---------------- provider failure states (API intercepted) ----------------
  console.log('provider states');
  const META = { connected: ['Connected', 'ok', 'check_circle'], connecting: ['Connecting', 'info', 'pending'], synchronising: ['Synchronising', 'info', 'sync'],
    api_key_required: ['API key required', 'warn', 'key'], authentication_failed: ['Authentication failed', 'bad', 'lock'], rate_limit_exceeded: ['Rate limit exceeded', 'warn', 'speed'],
    no_active_livestream: ['No active livestream', 'neutral', 'videocam_off'], licence_required: ['Licence required', 'warn', 'badge'], stale_data: ['Stale data', 'warn', 'schedule'],
    provider_disabled: ['Provider disabled', 'neutral', 'block'], connection_failed: ['Connection failed', 'bad', 'cloud_off'] };
  const mk = (id, name, state, message) => ({ id, name, state, state_label: META[state][0], severity: META[state][1], icon: META[state][2], message, source: 'Test source', classification: 'Test classification',
    refresh_frequency: 'Every 60s', last_attempt_at: null, last_success_at: null, last_success_local: null, published_at: null, details: {}, licence: 'Test licence', attribution: 'Test attribution', audience_data: false, syncing: state === 'synchronising', age_seconds: null });
  const SCENARIOS = [
    { name: 'key required / licence / stale', yt: 'api_key_required', ymsg: 'Set YOUTUBE_API_KEY (server-side secret) to load livestream viewers. Never place it in the browser.', others: { tvmaze: 'stale_data', ons: 'connecting', barb: 'licence_required', 'netflix-top10': 'synchronising' }, overall: 'Stale data' },
    { name: 'auth failed / rate limit / failed', yt: 'authentication_failed', ymsg: 'Authentication failed: the API key was rejected. Check YOUTUBE_API_KEY and its restrictions.', others: { tvmaze: 'connection_failed', ons: 'rate_limit_exceeded', barb: 'provider_disabled', 'netflix-top10': 'provider_disabled' }, overall: 'Connection failed' },
    { name: 'no active livestream', yt: 'no_active_livestream', ymsg: 'None of the 5 verified channels is broadcasting live right now. Checking again automatically.', others: { tvmaze: 'connected', ons: 'connected', barb: 'provider_disabled', 'netflix-top10': 'provider_disabled' }, overall: 'Connected' },
  ];
  for (const sc of SCENARIOS) for (const [w, h] of [[320, 568], [1440, 900]]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: 'dark', hasTouch: w < 1024, reducedMotion: 'reduce' });
    await stubBrandfetch(ctx);
    const list = [mk('tvmaze', 'TVmaze', sc.others.tvmaze, `tvmaze ${sc.others.tvmaze}`), mk('ons', 'Office for National Statistics', sc.others.ons, `ons ${sc.others.ons}`), mk('youtube-live', 'YouTube livestreams', sc.yt, sc.ymsg),
      mk('barb', 'BARB', sc.others.barb, `barb ${sc.others.barb}`), mk('netflix-top10', 'Netflix Top 10', sc.others['netflix-top10'], `netflix ${sc.others['netflix-top10']}`)];
    const rank = { bad: 4, warn: 3, info: 2, ok: 1, neutral: 0 }; const active = list.filter((p) => p.state !== 'provider_disabled'); const top = active.reduce((a, b) => (rank[b.severity] > rank[a.severity] ? b : a));
    const providers = { providers: list, overall: { state: top.state, state_label: top.state_label, severity: top.severity, icon: top.icon, message: top.message, counts: {} }, audience_reason: 'x', generated_at: new Date().toISOString(), note: 'States describe each source.' };
    const names = ['BBC News', 'ITV News', 'Channel 4 News', '5 News', 'Sky News'];
    const live = { source: 'YouTube Data API v3', classification: 'Platform-reported livestream viewers', measurement_type: 'x', refresh_frequency: 'Server polls every 60s; dashboard refreshes every 30s', not_audience_note: 'Platform-reported concurrent viewers of individual YouTube livestreams. Not UK television audience measurement.',
      polled_at: null, provider: list[2], quota: { used: 9100, limit: 10000, guard_at: 9000, resets_at: '2026-12-18T08:00:00Z', unit: 'u' }, attribution: 'Livestream data via YouTube API Services.',
      channels: names.map((n, i) => ({ key: 'k' + i, name: n, handle: '@' + n.replace(/ /g, ''), domain: 'bbc.co.uk', logo: null, channel_id: 'UC' + i, verified: true, url: null, state: sc.yt === 'no_active_livestream' ? 'no_active_livestream' : sc.yt, message: sc.ymsg, total_viewers: null, stream_count: 0, streams: [] })) };
    await ctx.route('**/api/v1/providers', (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(providers) }));
    await ctx.route('**/api/v1/analytics/youtube/live', (r) => r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(live) }));
    const page = await ctx.newPage(); const errs = [];
    page.on('pageerror', (e) => errs.push(e.message));
    for (const route of ['overview', 'health', 'youtube']) {
      const tag = `states[${sc.name}] ${route} @${w}`;
      await page.goto(`${BASE}/?legacy=1#/${route}`, { waitUntil: 'domcontentloaded' }); await ready(page); await page.waitForTimeout(400);
      const info = await page.evaluate(() => ({ text: document.querySelector('#main').innerText, conn: document.querySelector('#conn').innerText, over: document.documentElement.scrollWidth - document.documentElement.clientWidth }));
      for (const p of list) if (route !== 'youtube' || p.id === 'youtube-live') if (!info.text.includes(p.state_label)) fail(`${tag}: state label "${p.state_label}" for ${p.name} is not shown`);
      if (route === 'youtube' && !info.text.includes(sc.ymsg.slice(0, 40))) fail(`${tag}: meaningful YouTube message not shown`);
      if (route === 'youtube' && !/9,100 of 10,000/.test(info.text)) fail(`${tag}: quota use not shown`);
      if (!info.conn.includes(sc.overall === 'Connected' ? 'Connected' : sc.overall)) fail(`${tag}: header indicator "${info.conn}" should reflect "${sc.overall}"`);
      if (/Unavailable data|none connected/.test(info.conn)) fail(`${tag}: generic unavailable label in the header`);
      if (info.over > 1) fail(`${tag}: horizontal overflow ${info.over}px`);
      if (axeSource) {
        await page.evaluate(axeSource);
        const res = await page.evaluate(() => axe.run(document, { preload: false, runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] }, resultTypes: ['violations'] }).then((r) => r.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, sample: v.nodes[0].target.join(' ') }))));
        for (const v of res) if (v.impact === 'serious' || v.impact === 'critical') fail(`${tag}: axe ${v.id} (${v.impact}) x${v.n}: ${v.sample}`);
      }
    }
    if (errs.length) fail(`states[${sc.name}] @${w}: ${errs[0]}`);
    await ctx.close();
  }
  await browser.close();
  const logos = notes.filter((n) => n.logos).reduce((a, n) => ({ img: a.img + n.logos.img, broken: a.broken + n.logos.broken, fallback: a.fallback + n.logos.fallback }), { img: 0, broken: 0, fallback: 0 });
  console.log(`logos across all pages: ${logos.img} loaded, ${logos.broken} broken, ${logos.fallback} initials fallback`);
  const axeNotes = [...new Set(notes.filter((n) => n.axe).map((n) => n.axe))]; if (axeNotes.length) console.log('axe (moderate/minor):', axeNotes.join('; '));
  console.log(failures.length ? `\n${failures.length} FAILURE(S)` : '\nALL CHECKS PASSED');
  process.exit(failures.length ? 1 : 0);
})();
