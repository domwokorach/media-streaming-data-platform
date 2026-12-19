/* Application shell: Sidebar (desktop), NavigationRail (tablet, same element in rail mode), MobileNavigation (drawer + bottom bar),
   Header, Breadcrumbs and GlobalSearch. */
(() => {
'use strict';
const U = window.UI;
const { h, icon } = U;
const $ = (s, r = document) => r.querySelector(s);

const GROUPS = [
  { id: 'analytics', label: 'Analytics', items: [
    ['overview', 'Overview', 'dashboard'], ['weekly', 'Weekly Analytics', 'view_week'], ['monthly', 'Monthly Analytics', 'calendar_view_month'],
    ['yearly', 'Yearly Analytics', 'insights'], ['population', 'Population & Audience', 'public'], ['channels', 'Television Channels', 'live_tv'],
    ['streaming', 'Streaming Platforms', 'play_circle'], ['youtube', 'YouTube Live', 'smart_display'], ['schedule', 'TV Schedule', 'calendar_month'], ['news', 'News', 'newspaper'],
    ['catalogue', 'Programme Catalogue', 'video_library'], ['audience', 'Audience Analytics', 'monitoring'], ['reported-audience', 'Reported UK Viewing', 'assessment'], ['workspace', 'Analytics Workspace', 'splitscreen'], ['uk-tv', 'UK Television Overview', 'tv']] },
  { id: 'tvmaze', label: 'TVmaze Catalogue', items: [
    ['broadcasters', 'Broadcasters', 'cell_tower'], ['streaming-schedule', 'Streaming Schedule', 'live_tv'], ['people', 'People Directory', 'groups'], ['search', 'Search', 'search'],
    ['api-explorer', 'API Explorer', 'api'], ['data-sources', 'Data Sources', 'source']] },
  { id: 'platform', label: 'Platform Engineering', items: [
    ['data-catalogue', 'Data Catalogue', 'database'], ['data-products', 'Data Products', 'inventory_2'], ['pipelines', 'Data Pipelines', 'account_tree'],
    ['monitoring', 'API Monitoring', 'speed'], ['quality', 'Data Quality', 'fact_check'], ['infrastructure', 'Infrastructure', 'dns', 'admin'],
    ['deployments', 'Deployment History', 'history', 'operator'], ['health', 'System Health', 'health_and_safety']] },
  { id: 'admin', label: 'Administration', items: [['settings', 'Settings', 'settings'], ['docs', 'Documentation', 'menu_book'], ['theme', 'Theme Preferences', 'palette']] },
];
const HIDDEN_ROUTES = [['ingestion', 'Data Ingestion', 'cloud_sync', 'platform'], ['programme', 'Programme Details', 'movie', 'tvmaze'], ['episode', 'Episode Details', 'tv_gen', 'tvmaze'],
  ['person', 'Cast and Crew Profile', 'person', 'tvmaze']];   // still routable; the last three take an id: #/programme/82
const BOTTOM = ['overview', 'channels', 'schedule', 'news'];
const all = () => GROUPS.flatMap((g) => g.items.map((it) => ({ id: it[0], label: it[1], icon: it[2], access: it[3], group: g })));
const find = (id) => all().find((x) => x.id === id) || (HIDDEN_ROUTES.find((x) => x[0] === id) && { id, label: HIDDEN_ROUTES.find((x) => x[0] === id)[1], group: GROUPS.find((g) => g.id === HIDDEN_ROUTES.find((x) => x[0] === id)[3]) });

/* ---- session-scoped API key for operator/admin pages (held in sessionStorage, sent only to admin endpoints) ---- */
const Auth = {
  key() { try { return sessionStorage.getItem('api-key') || ''; } catch { return ''; } },
  set(k) { try { k ? sessionStorage.setItem('api-key', k) : sessionStorage.removeItem('api-key'); } catch { /* ignore */ } window.dispatchEvent(new Event('authchange')); },
  headers() { const k = Auth.key(); return k ? { 'X-API-Key': k } : {}; },
};

function navLink(it, onNav) {
  const lock = it.access ? h('span', { class: 'material-symbols-outlined lock', 'aria-hidden': 'true', title: `Requires ${it.access} access` }, 'lock') : null;
  const a = h('a', { class: 'nav-item', href: '#/' + it.id, 'data-id': it.id, title: it.label, 'aria-label': it.access ? `${it.label} (requires ${it.access} access)` : null }, icon(it.icon), h('span', { class: 'label' }, it.label), lock);
  a.addEventListener('click', () => onNav && onNav(it.id)); return a;
}
function Sidebar(onNav) {
  const nav = h('nav', { id: 'nav', 'aria-label': 'Main' }, GROUPS.map((g) => h('div', { class: 'nav-group', role: 'group', 'aria-labelledby': `ng-${g.id}` },
    h('h2', { id: `ng-${g.id}` }, g.label), h('ul', {}, g.items.map((it) => h('li', {}, navLink({ id: it[0], label: it[1], icon: it[2], access: it[3] }, onNav)))))));
  const collapse = h('button', { class: 'icon-btn collapse-btn', id: 'collapse', 'aria-label': 'Collapse sidebar', 'aria-pressed': 'false', onclick: () => {
    const on = document.documentElement.dataset.nav !== 'collapsed'; document.documentElement.dataset.nav = on ? 'collapsed' : ''; try { localStorage.setItem('nav-collapsed', on ? '1' : '0'); } catch { /* ignore */ }
    collapse.setAttribute('aria-pressed', String(on)); collapse.setAttribute('aria-label', on ? 'Expand sidebar' : 'Collapse sidebar'); collapse.firstChild.textContent = on ? 'left_panel_open' : 'left_panel_close'; } }, icon('left_panel_close'));
  const brand = h('a', { class: 'brand', href: '#/overview', title: 'Overview' }, h('span', { class: 'mark' }, icon('monitoring')), h('div', {}, h('b', {}, 'Media Streaming'), h('small', {}, 'Data Platform')));
  const foot = h('div', { class: 'side-foot' }, h('a', { class: 'nav-item', href: '/docs', target: '_blank', rel: 'noopener', title: 'API documentation (Swagger UI)', 'aria-label': 'API documentation (opens in a new tab)' }, icon('api'), h('span', { class: 'label' }, 'API docs')),
    h('a', { class: 'nav-item', href: '/snapshot', title: 'Event snapshot' }, icon('photo_camera'), h('span', { class: 'label' }, 'Event snapshot')), collapse);
  return [brand, nav, foot];
}
function MobileNavigation(onMore) {
  return [...BOTTOM.map((id) => { const it = find(id); return h('a', { href: '#/' + id, 'data-id': id, 'aria-label': it.label }, icon(it.icon), it.label.replace('Television ', '').replace(' Analytics', '')); }),
    h('button', { id: 'more', 'aria-label': 'More navigation', 'aria-haspopup': 'dialog', onclick: onMore }, icon('menu'), 'More')];
}

function GlobalSearch({ fetchProgrammes, fetchPeople, openProgramme, navigate }) {
  const input = h('input', { type: 'search', role: 'combobox', 'aria-expanded': 'false', 'aria-controls': 'search-list', 'aria-autocomplete': 'list', 'aria-label': 'Search pages and programmes', placeholder: 'Search pages and programmes', autocomplete: 'off', spellcheck: 'false' });
  const list = h('div', { class: 'search-results', id: 'search-list', role: 'listbox', 'aria-label': 'Search results', hidden: '' });
  const box = h('div', {}, h('span', { class: 'material-symbols-outlined ico', 'aria-hidden': 'true' }, 'search'), input, h('kbd', { 'aria-hidden': 'true' }, '/'), list);
  let opts = [], idx = -1, token = 0, timer = 0;
  const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); idx = -1; };
  const paint = (pages, progs, state, people = [], query = '') => {
    opts = []; const nodes = [];
    const add = (group, rows) => { if (!rows.length) return; nodes.push(h('h3', { role: 'presentation' }, group)); rows.forEach((r) => { const o = h('div', { role: 'option', id: `so-${opts.length}`, 'aria-selected': 'false' }, r.node, r.hint && h('small', {}, r.hint)); o._go = r.go; o.addEventListener('click', () => { close(); r.go(); input.value = ''; }); opts.push(o); nodes.push(o); }); };
    add('Pages', pages.map((p) => ({ node: h('span', { class: 'with-logo' }, icon(p.icon), p.label), hint: p.group.label, go: () => navigate(p.id) })));
    add('Programmes', progs.map((p) => ({ node: h('span', { class: 'with-logo' }, U.BrandLogo(p.network || p.streaming_platform || p.programme_name, { size: 'sm' }), p.programme_name), hint: p.network || p.streaming_platform || '', go: () => openProgramme(p.programme_id) })));
    add('People', people.map((p) => ({ node: h('span', { class: 'with-logo' }, icon('person'), p.name), hint: p.country || '', go: () => navigate('person/' + p.id) })));
    if (query.length >= 2 && state !== 'loading') add('More', [{ node: h('span', { class: 'with-logo' }, icon('manage_search'), `All results for “${query}”`), hint: 'Filters, people and exact-title resolution', go: () => navigate('search/' + encodeURIComponent(query)) }]);
    if (!opts.length) nodes.push(h('div', { class: 'empty', style: 'padding:16px' }, state === 'loading' ? 'Searching…' : 'No matches'));
    else if (state === 'loading') nodes.push(h('small', { style: 'padding:6px 12px;display:block;color:var(--text-2)' }, 'Searching programmes…'));
    list.replaceChildren(...nodes); list.hidden = false; input.setAttribute('aria-expanded', 'true');
  };
  const pick = (i) => { opts.forEach((o, k) => o.setAttribute('aria-selected', String(k === i))); idx = i; if (opts[i]) { input.setAttribute('aria-activedescendant', opts[i].id); opts[i].scrollIntoView({ block: 'nearest' }); } };
  input.addEventListener('input', () => {
    clearTimeout(timer); const q = input.value.trim().toLowerCase(); if (q.length < 2) { close(); return; }
    const pages = all().filter((p) => p.label.toLowerCase().includes(q)).slice(0, 5);
    paint(pages, [], 'loading'); const mine = ++token;
    timer = setTimeout(async () => { let progs = [], people = []; try { [progs, people] = await Promise.all([fetchProgrammes(q).then((x) => x.slice(0, 6)), fetchPeople ? fetchPeople(q).then((x) => x.slice(0, 4)).catch(() => []) : []]); } catch { /* programme search unavailable: pages still work */ } if (mine === token) paint(pages, progs, 'done', people, input.value.trim()); }, 250);   // debounced
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); if (list.hidden) input.dispatchEvent(new Event('input')); else pick((idx + 1) % Math.max(opts.length, 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); pick((idx - 1 + opts.length) % Math.max(opts.length, 1)); }
    else if (e.key === 'Enter' && idx >= 0 && opts[idx]) { e.preventDefault(); const go = opts[idx]._go; close(); input.value = ''; go(); }
    else if (e.key === 'Escape') { if (!list.hidden) { e.stopPropagation(); close(); } else input.blur(); }
  });
  document.addEventListener('click', (e) => { if (!box.contains(e.target)) close(); });
  document.addEventListener('keydown', (e) => { if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); const host = $('#search-host'); host.classList.add('open-mobile'); input.focus(); } });
  input.addEventListener('blur', () => setTimeout(() => { if (!box.contains(document.activeElement)) { $('#search-host').classList.remove('open-mobile'); } }, 150));
  return { node: box, input };
}

/* Header: page title, document title and breadcrumb trail (the status pills and actions are static markup). */
const Header = {
  update(item) {
    $('#title').textContent = item.label; document.title = `${item.label} · Media Streaming Data Platform`;
    $('#crumbs').replaceChildren(U.Breadcrumbs([{ label: item.group.label }, { label: item.label }]));
  },
};

/* AppShell wires every piece together and returns the shell controller. */
function AppShell({ onNavigate, search }) {
  const sidebar = $('#sidebar'), scrim = $('#scrim'), menu = $('#menu');
  sidebar.replaceChildren(...Sidebar(onNavigate));
  $('#bottom-nav').replaceChildren(...MobileNavigation(() => open(true)));
  const gs = GlobalSearch(search); $('#search-host').replaceChildren(gs.node);
  $('#search-toggle').addEventListener('click', () => { $('#search-host').classList.add('open-mobile'); gs.input.focus(); });
  let lastFocus = null;
  function open(on) {
    const mobile = !matchMedia('(min-width:768px)').matches;
    if (!mobile) return;
    if (on) sidebar.removeAttribute('inert');   // must be removable synchronously: focus() below runs before the observer would
    sidebar.classList.toggle('open', on); scrim.classList.toggle('on', on); menu.setAttribute('aria-expanded', String(on)); document.body.style.overflow = on ? 'hidden' : '';
    if (on) { lastFocus = document.activeElement; (sidebar.querySelector('[aria-current=page]') || sidebar.querySelector('.nav-item')).focus(); } else if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  menu.addEventListener('click', () => open(!sidebar.classList.contains('open'))); scrim.addEventListener('click', () => open(false));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && sidebar.classList.contains('open') && !document.querySelector('[role=dialog][aria-modal=true]')) open(false); });
  // Drawer is only a drawer below 768px; keep it inert (not focusable) while closed there.
  const sync = () => { const mobile = !matchMedia('(min-width:768px)').matches; if (mobile && !sidebar.classList.contains('open')) sidebar.setAttribute('inert', ''); else sidebar.removeAttribute('inert'); if (!mobile) { if (scrim.classList.contains('on')) scrim.classList.remove('on'); document.body.style.overflow = ''; if (sidebar.classList.contains('open')) sidebar.classList.remove('open'); } };   // guarded: classList.remove always re-writes the attribute, which would re-trigger the observer forever
  matchMedia('(min-width:768px)').addEventListener('change', sync); new MutationObserver(sync).observe(sidebar, { attributes: true, attributeFilter: ['class'] }); sync();
  if (document.documentElement.dataset.nav === 'collapsed') { const c = $('#collapse'); if (c) { c.setAttribute('aria-pressed', 'true'); c.firstChild.textContent = 'left_panel_open'; c.setAttribute('aria-label', 'Expand sidebar'); } }
  return {
    close: () => open(false),
    setActive(id) {
      document.querySelectorAll('#sidebar [data-id],#bottom-nav [data-id]').forEach((a) => (a.dataset.id === id ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
      const it = find(id); if (!it) return;
      Header.update(it);
      const more = $('#more'); if (more) { if (BOTTOM.includes(id)) more.removeAttribute('aria-current'); else more.setAttribute('aria-current', 'page'); }
    },
  };
}
Object.assign(U, { AppShell, Sidebar, NavigationRail: Sidebar, MobileNavigation, GlobalSearch, Header, Auth, NAV_GROUPS: GROUPS, navFind: find, navAll: all, HIDDEN_ROUTES });
})();
