/* Platform-engineering, news, administration and documentation views. Built by app.js with its shared helpers. */
(() => {
'use strict';
window.PlatformViews = (ctx) => {
  const { api, h, icon, fmt, panel, table, note, empty, F, openProgramme } = ctx;
  const U = window.UI;
  const when = (iso) => U.londonDateTime(iso);
  const tag = (text, kind) => h('span', { class: `tag ${kind || ''}` }, kind === 'ok' ? icon('check_circle') : kind === 'bad' ? icon('cancel') : kind === 'warn' ? icon('warning') : null, text);
  const head = (title, desc, ...actions) => h('div', { class: 'page-head' }, h('div', {}, h('h2', {}, title), desc && h('p', {}, desc)), h('div', { class: 'toolbar' }, ...actions));
  const gate = (need, msg) => h('div', { class: 'card lock-panel', role: 'region', 'aria-label': 'Access required' }, icon('lock'),
    h('div', { style: 'flex:1;min-width:200px' }, h('b', {}, `${need} access required`), h('p', { style: 'margin:4px 0 0;color:var(--text-2)' }, msg || 'Sensitive operational information is only shown to authorised users. Add an API key in Settings; it is kept for this browser tab only.')),
    h('a', { class: 'btn primary', href: '#/settings' }, icon('key'), 'Open Settings'));
  const kvList = (obj) => h('dl', { class: 'kv' }, Object.entries(obj).flatMap(([k, v]) => [h('dt', {}, k.replace(/_/g, ' ')), h('dd', { class: 'mono' }, typeof v === 'boolean' ? tag(v ? 'yes' : 'no', v ? 'ok' : '') : v == null ? 'N/A' : String(v))]));
  const guarded = async (path, need) => {
    if (!U.Auth.key()) return { gate: gate(need) };
    try { return { data: await api(path, { headers: U.Auth.headers() }) }; }
    catch (e) { if (e.status === 401 || e.status === 403) return { gate: gate(need, e.status === 401 ? 'The API key was not accepted. Check it in Settings.' : `This key does not have ${need.toLowerCase()} permission.`) }; throw e; }
  };
  const views = {};

  /* ---------- News ---------- */
  views.news = async (root) => {
    const f = (ctx.state.filters.news ||= { publisher: '', category: '', offset: 0 });
    let res;
    try { res = await api(`/news?limit=12&offset=${f.offset}${f.publisher ? '&publisher=' + f.publisher : ''}${f.category ? '&category=' + encodeURIComponent(f.category) : ''}`); }
    catch (e) { if (e.status === 404) { root.replaceChildren(empty('News is disabled on this deployment (NEWS_ENABLED=false).', 'newspaper')); return; } throw e; }
    const pubs = res.publishers, redo = () => ctx.render();
    const sel = U.BroadcasterSelector(pubs.filter((p) => p.state !== 'unavailable' || p.id === 'itv').map((p) => ({ id: p.id, name: p.name.replace(' News', ''), domain: p.domain, logo: (U.brandState.broadcasters[p.id] || {}).logo })), f.publisher, (v) => { f.publisher = v; f.offset = 0; redo(); }, 'Publisher');
    const cat = h('select', { 'aria-label': 'Category' }, h('option', { value: '' }, 'All categories'), res.categories.map((c) => h('option', { value: c }, c)));
    cat.value = f.category; cat.addEventListener('change', () => { f.category = cat.value; f.offset = 0; redo(); });
    root.replaceChildren(head('News', 'Headlines from the publishers’ own RSS feeds. Each card links to the original article.'),
      note(res.attribution, 'info'), sel, h('div', { class: 'toolbar', style: 'margin:8px 0 16px' }, h('label', { class: 'fgroup' }, icon('label'), cat)),
      res.items.length ? h('div', { class: 'news-grid' }, res.items.map((i) => U.NewsCard(i))) : empty('No headlines match these filters', 'newspaper'),
      U.Pagination(res.total, 12, f.offset, (o) => { f.offset = o; redo(); }),
      h('h2', {}, 'Publishers'), h('div', { class: 'cards' }, pubs.map((p) => h('div', { class: 'card' }, h('div', { class: 'with-logo' }, U.BrandLogo(p.id, { size: 'sm' }), h('b', {}, p.name)),
        h('div', { style: 'margin-top:8px' }, tag(p.state === 'ok' ? `${p.count} headlines` : p.state === 'stale' ? 'showing cached copy' : 'unavailable', p.state === 'ok' ? 'ok' : p.state === 'stale' ? 'warn' : 'bad')),
        p.error && h('small', { style: 'color:var(--text-2);display:block;margin-top:6px' }, p.error), p.terms_url && h('a', { href: p.terms_url, target: '_blank', rel: 'noopener noreferrer', style: 'font-size:13px' }, 'Feed terms')))));
  };

  /* ---------- Data catalogue / products / pipelines ---------- */
  const PRODUCTS = [
    { id: 'tv_schedule', name: 'UK TV & streaming schedule', datasets: ['tv_schedule', 'programmes'], endpoints: ['/api/v1/tv/schedule', '/api/v1/tv/streaming', '/api/v1/tv/programmes'] },
    { id: 'channel_analytics', name: 'Channel & broadcaster analytics', datasets: ['tv_schedule'], endpoints: ['/api/v1/analytics/channels', '/api/v1/analytics/broadcasters', '/api/v1/analytics/market-share'] },
    { id: 'population', name: 'UK population (ONS)', datasets: ['population'], endpoints: ['/api/v1/analytics/population', '/api/v1/analytics/regions', '/api/v1/analytics/demographics'] },
    { id: 'rankings', name: 'Streaming popularity rankings', datasets: ['rankings'], endpoints: ['/api/v1/analytics/streaming'] },
    { id: 'audience', name: 'Audience measurement (imported)', datasets: ['audience'], endpoints: ['/api/v1/analytics/audience', '/api/v1/analytics/overview'] },
  ];
  views['data-catalogue'] = async (root) => {
    const cat = await api('/platform/catalogue');
    const populated = cat.datasets.filter((d) => d.status === 'populated').length;
    root.replaceChildren(head('Data Catalogue', 'Every dataset the platform holds, with its source, classification, refresh frequency and freshness.', ctx.exportBtn ? null : null),
      h('div', { class: 'card' }, U.ProgressIndicator(populated, cat.datasets.length, 'Datasets populated', `${populated} of ${cat.datasets.length}`)),
      h('div', { style: 'height:16px' }),
      table([{ h: 'Dataset', f: (r) => h('b', {}, r.name), sort: (r) => r.name, wrap: true }, { h: 'Source', k: 'source', wrap: true }, { h: 'Classification', f: (r) => U.SourceBadge(r.source, r.classification), wrap: true },
        { h: 'Measurement', k: 'measurement_type', wrap: true }, { h: 'Refresh', k: 'refresh_frequency', wrap: true }, { h: 'Rows', f: (r) => fmt(r.rows), sort: (r) => r.rows, num: true },
        { h: 'Latest data (London)', f: (r) => (r.latest ? when(r.latest) : 'N/A') }, { h: 'Warehouse table', f: (r) => h('code', {}, r.warehouse_table) },
        { h: 'Status', f: (r) => tag(r.status, r.status === 'populated' ? 'ok' : 'warn'), sort: (r) => r.status }], cat.datasets, 'No datasets'),
      note('Audience measurements stay empty until real data is imported (BARB or another licensed source). TVmaze supplies schedules and community ratings only.', 'info'));
  };
  views['data-products'] = async (root) => {
    const cat = await api('/platform/catalogue'), byId = Object.fromEntries(cat.datasets.map((d) => [d.id, d]));
    root.replaceChildren(head('Data Products', 'Curated, documented outputs built from the datasets and served by the REST API.'),
      h('div', { class: 'grid2' }, PRODUCTS.map((p) => {
        const ds = p.datasets.map((id) => byId[id]).filter(Boolean), ready = ds.every((d) => d.rows > 0);
        return h('article', { class: 'card' }, h('div', { class: 'toolbar', style: 'justify-content:space-between' }, h('h3', { style: 'margin:0' }, p.name), tag(ready ? 'available' : 'no data yet', ready ? 'ok' : 'warn')),
          h('dl', { class: 'kv', style: 'margin-top:8px' }, h('dt', {}, 'Built from'), h('dd', {}, ds.map((d) => d.name).join(', ')), h('dt', {}, 'Classification'), h('dd', {}, [...new Set(ds.map((d) => d.classification))].join(' · ')),
            h('dt', {}, 'Freshness'), h('dd', {}, ds.map((d) => (d.latest ? when(d.latest) : 'N/A')).join(' · ')), h('dt', {}, 'Endpoints'), h('dd', {}, p.endpoints.map((e) => h('div', {}, h('code', {}, e))))));
      })));
  };
  views.pipelines = async (root) => {
    const [cat, runs] = await Promise.all([api('/platform/catalogue'), api('/ingestion/runs?limit=15')]);
    const key = U.Auth.key();
    const run = h('button', { class: 'btn primary', disabled: key ? null : '', title: key ? 'Trigger an incremental refresh' : 'Operator access required: add an API key in Settings', onclick: () => U.Confirm({
      title: 'Run ingestion now?', message: 'This starts an incremental TVmaze refresh. It is rate-limited and safe to repeat.', confirmLabel: 'Run refresh',
      onConfirm: async () => { try { const r = await api('/ingestion/refresh', { method: 'POST', headers: U.Auth.headers() }); U.Toast(`Ingestion ${r.status}: ${r.programmes} programmes, ${r.episodes} episodes`, r.status === 'success' ? 'ok' : 'info'); ctx.render(); } catch (e) { U.Toast(`Refresh failed: ${e.message}`); } } }) }, icon('play_arrow'), 'Run refresh');
    root.replaceChildren(head('Data Pipelines', 'Scheduled and on-demand ingestion jobs with recent run history.', run),
      !key && note('Viewing is public. Starting a refresh needs operator access (Settings).', 'info'),
      h('div', { class: 'cards' }, ctx.metric('Runs (recent)', fmt(runs.runs), 'account_tree'), ctx.metric('Succeeded', fmt(runs.succeeded), 'task_alt'), ctx.metric('Success rate', runs.success_rate == null ? 'N/A' : `${runs.success_rate}%`, 'percent')),
      h('h2', {}, 'Pipelines'), table([{ h: 'Pipeline', f: (r) => h('b', {}, r.name), wrap: true }, { h: 'Schedule', k: 'schedule' }, { h: 'Triggered by', k: 'trigger', wrap: true }, { h: 'Endpoint', f: (r) => h('code', {}, r.endpoint), wrap: true }], cat.pipelines),
      h('h2', {}, 'Recent runs'), table([{ h: 'Started (London)', f: (r) => when(r.started_at) }, { h: 'Trigger', k: 'trigger' }, { h: 'Mode', k: 'mode' }, { h: 'Status', f: (r) => tag(r.status, r.status === 'success' ? 'ok' : r.status === 'partial' ? 'warn' : 'bad') },
        { h: 'Programmes', f: (r) => fmt(r.programmes), num: true }, { h: 'Episodes', f: (r) => fmt(r.episodes), num: true }, { h: 'Rejected', f: (r) => fmt(r.rejected), num: true }, { h: 'Duplicates', f: (r) => fmt(r.duplicates), num: true },
        { h: 'From cache', f: (r) => (r.served_from_cache ? 'yes' : 'no') }], runs.items, 'No ingestion runs yet'),
      h('p', {}, h('a', { href: '#/ingestion' }, 'Open the detailed Data Ingestion view')));
  };

  /* ---------- restricted: infrastructure + deployments ---------- */
  views.infrastructure = async (root) => {
    const r = await guarded('/platform/infrastructure', 'Administrator');
    if (r.gate) { root.replaceChildren(head('Infrastructure', 'Runtime and integration configuration.'), r.gate); return; }
    const d = r.data;
    root.replaceChildren(head('Infrastructure', 'Configuration state only. Secret values are never returned, only whether each is set.'),
      h('div', { class: 'grid2' }, panel('Runtime', kvList({ runtime: d.runtime, environment: d.environment, version: d.version, commit: d.commit, branch: d.branch, timezone: d.timezone })),
        panel('Secrets configured', h('dl', { class: 'kv' }, Object.entries(d.secrets_configured).flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, tag(v ? 'set' : 'not set', v ? 'ok' : 'warn'))]))),
        panel('Integrations', kvList(d.integrations)), panel('Store and limits', kvList({ ...d.store, ...d.limits }))),
      d.store.ephemeral ? note('Serverless instances use an ephemeral store; durable history needs BigQuery.', 'info') : null);
  };
  views.deployments = async (root) => {
    const info = await api('/platform/info');
    const cur = panel('Current deployment', kvList({ version: info.version, runtime: info.runtime, environment: info.environment, commit: info.commit, branch: info.branch }));
    const r = await guarded('/platform/deployments', 'Operator').catch((e) => ({ gate: note(`Deployment history is unavailable: ${e.message}`, 'bad') }));
    root.replaceChildren(head('Deployment History', 'Read-only. There are no deployment controls in this dashboard.'), cur,
      r.gate ? h('div', { style: 'margin-top:16px' }, r.gate) : h('div', { style: 'margin-top:16px' }, table([{ h: 'Environment', k: 'environment' }, { h: 'Ref', f: (x) => h('code', {}, x.ref || 'N/A') }, { h: 'Commit', f: (x) => h('code', {}, x.sha || 'N/A') },
        { h: 'Created (London)', f: (x) => when(x.created_at) }, { h: 'By', k: 'creator' }], r.data.items, 'No deployments recorded')));
  };

  /* ---------- administration ---------- */
  views.settings = async (root) => {
    const info = await api('/platform/info').catch(() => null);
    const input = h('input', { type: 'password', id: 'apikey', autocomplete: 'off', spellcheck: 'false', placeholder: 'Paste an operator or administrator API key', 'aria-describedby': 'apikey-help', value: U.Auth.key() });
    const status = h('p', { role: 'status', style: 'margin:8px 0 0' });
    const probe = async () => {
      if (!U.Auth.key()) { status.replaceChildren(tag('No key set: public read-only access', '')); return; }
      try { await api('/admin/logs?limit=1', { headers: U.Auth.headers() }); status.replaceChildren(tag('Administrator access', 'ok')); }
      catch (e) { status.replaceChildren(e.status === 403 ? tag('Authenticated: operator access (not administrator)', 'ok') : tag('Key not accepted', 'bad')); }
    };
    const save = () => { U.Auth.set(input.value.trim()); U.Toast('API key saved for this tab', 'ok'); probe(); };
    const clear = () => { input.value = ''; U.Auth.set(''); U.Toast('API key cleared', 'info'); probe(); };
    probe();
    root.replaceChildren(head('Settings', 'Preferences and access for this browser.'),
      h('div', { class: 'grid2' },
        h('section', { class: 'card', 'aria-labelledby': 'acc' }, h('h3', { id: 'acc' }, 'Access'),
          h('p', { id: 'apikey-help', style: 'color:var(--text-2);margin-top:0' }, 'The dashboard is public and read-only. Operator and administrator pages need an API key. It is held in this tab’s session storage only, sent only to protected endpoints, and cleared when the tab closes.'),
          h('label', { for: 'apikey', class: 'sr' }, 'API key'), input, h('div', { class: 'toolbar', style: 'margin-top:12px' }, h('button', { class: 'btn primary', onclick: save }, icon('key'), 'Save key'), h('button', { class: 'btn', onclick: clear }, 'Clear')), status),
        h('section', { class: 'card', 'aria-labelledby': 'app' }, h('h3', { id: 'app' }, 'Appearance'), U.ThemePreferences(), h('p', { style: 'color:var(--text-2)' }, 'The theme is remembered on this device.')),
        h('section', { class: 'card', 'aria-labelledby': 'about' }, h('h3', { id: 'about' }, 'About this deployment'), info ? kvList({ version: info.version, runtime: info.runtime, environment: info.environment, commit: info.commit, timezone: info.timezone }) : empty('Unavailable')),
        h('section', { class: 'card', 'aria-labelledby': 'logos' }, h('h3', { id: 'logos' }, 'Broadcaster logos'), h('p', { style: 'margin-top:0' }, U.brandState.enabled ? 'Enabled.' : 'Disabled (BRANDFETCH_ENABLED is false or no client ID is set); initials are shown instead.'),
          h('small', { style: 'color:var(--text-2)' }, U.brandState.attribution || 'Logos are third-party trademarks. Check each broadcaster’s brand guidelines before using them on a public site.'))));
  };
  views.docs = async (root) => {
    const link = (href, label, ext) => h('a', { href, target: ext ? '_blank' : null, rel: ext ? 'noopener noreferrer' : null }, label, ext && [' ', icon('open_in_new')]);
    const SOURCES = [['TVmaze', 'Schedules, programmes, community ratings', 'CC BY-SA 4.0', 'https://www.tvmaze.com/api'], ['Office for National Statistics', 'Mid-year population estimates and boundaries', 'Open Government Licence v3.0', 'https://developer.ons.gov.uk/'],
      ['BARB', 'Audience measurement (import only, licence required)', 'BARB licence terms', 'https://www.barb.co.uk/viewing-data/'], ['Netflix Top 10', 'Weekly UK rankings (not viewers)', 'Netflix terms', 'https://www.netflix.com/tudum/top10/'],
      ['YouTube Data API', 'Video statistics (rankings, not viewers)', 'YouTube API terms', 'https://developers.google.com/youtube/v3'], ['Brandfetch', 'Broadcaster logos', 'Brandfetch terms; logos are trademarks', 'https://docs.brandfetch.com/logo-api/overview'],
      ['BBC, Sky and Channel 4 News', 'Headlines via public RSS (links to originals)', 'Each publisher’s feed terms', 'https://www.bbc.co.uk/news/10628494']];
    root.replaceChildren(head('Documentation', 'API reference, data definitions and source licences.'),
      h('div', { class: 'grid2' }, h('section', { class: 'card' }, h('h3', {}, 'API'), h('ul', {}, h('li', {}, link('/docs', 'Swagger UI', true)), h('li', {}, link('/redoc', 'ReDoc', true)), h('li', {}, link('/openapi.json', 'OpenAPI document (JSON)', true)))),
        h('section', { class: 'card' }, h('h3', {}, 'Project'), h('ul', {}, h('li', {}, link('https://github.com/domwokorach/media-streaming-data-platform', 'Source code and README', true)), h('li', {}, link('https://github.com/domwokorach/media-streaming-data-platform/blob/master/docs/uk-tv-api.md', 'Endpoint reference', true)), h('li', {}, link('https://github.com/domwokorach/media-streaming-data-platform/blob/master/UI-DESIGN-SYSTEM.md', 'UI design system', true))))),
      h('h2', {}, 'Data definitions'), h('div', { class: 'grid2' },
        h('section', { class: 'card' }, h('h3', {}, 'Ratings are not audiences'), h('p', { style: 'margin:0' }, 'Programme ratings are TVmaze community scores out of 10. Audience viewing figures come only from an audience measurement source such as BARB. When none is loaded, audience metrics show N/A.')),
        h('section', { class: 'card' }, h('h3', {}, 'Rankings are not viewers'), h('p', { style: 'margin:0' }, 'Netflix and YouTube figures are popularity rankings or platform statistics. They are never added to or presented as television audience counts.')),
        h('section', { class: 'card' }, h('h3', {}, 'Reach is not additive'), h('p', { style: 'margin:0' }, 'Unique viewers cannot be summed across days, weeks or channels. Reach is shown only for the exact period it was measured.')),
        h('section', { class: 'card' }, h('h3', {}, 'Demonstration data'), h('p', { style: 'margin:0' }, 'Demo Mode produces clearly labelled synthetic figures for UI demonstration. It is never official audience data.'))),
      h('h2', {}, 'Sources and licences'), table([{ h: 'Source', f: (r) => h('b', {}, r[0]) }, { h: 'Used for', f: (r) => r[1], wrap: true }, { h: 'Licence / terms', f: (r) => r[2], wrap: true }, { h: 'Link', f: (r) => link(r[3], 'Open', true) }], SOURCES));
  };
  views.theme = async (root) => {
    const toks = [['--background', 'Background'], ['--surface', 'Surface'], ['--surface-2', 'Secondary surface'], ['--primary', 'Primary'], ['--text', 'Primary text'], ['--text-2', 'Secondary text'], ['--border', 'Border'], ['--success', 'Success'], ['--warning', 'Warning'], ['--error', 'Error'], ['--info', 'Information']];
    const sw = () => toks.map(([v, n]) => h('div', { class: 'card', style: 'display:flex;gap:12px;align-items:center;padding:10px' }, h('span', { style: `width:36px;height:36px;border-radius:8px;border:1px solid var(--border);background:var(${v});flex:none` }), h('div', {}, h('b', {}, n), h('br'), h('code', {}, v), ' ', h('small', { class: 'mono' }, getComputedStyle(document.documentElement).getPropertyValue(v).trim()))));
    const grid = h('div', { class: 'cards', style: 'grid-template-columns:repeat(auto-fill,minmax(min(100%,240px),1fr))' }, sw());
    const rerender = () => grid.replaceChildren(...sw()); window.addEventListener('themechange', rerender, { once: true });
    root.replaceChildren(head('Theme Preferences', 'Choose light, dark, or follow your device.'), h('section', { class: 'card', 'aria-labelledby': 'tm' }, h('h3', { id: 'tm' }, 'Theme'), U.ThemePreferences()),
      h('h2', {}, 'Design tokens'), h('p', { style: 'color:var(--text-2)' }, 'Components use these semantic tokens; the values below are live for the current theme.'), grid);
  };
  return views;
};
})();
