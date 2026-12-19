/* TVmaze catalogue views: programme, episode and person pages, search, People Directory, Broadcasters, Streaming Schedule,
   API Explorer, Data Sources and API Monitoring. Built by app.js with its shared helpers. Everything is rendered through DOM
   text nodes (never markup), artwork comes only from https TVmaze hosts, and missing values are shown as missing. */
(() => {
'use strict';
window.TvmazeViews = (ctx) => {
  const { api, h, icon, fmt, panel, table, note, empty, F, metric, state } = ctx;
  const U = window.UI;
  const views = {};
  const RATING_NOTE = 'The TVmaze rating is a community score out of 10. It is not an audience measurement and says nothing about how many people watched.';
  const TVMAZE = 'https://www.tvmaze.com/';
  const tv = (path, opts) => api('/tvmaze' + path, opts);
  const arg = (i = 0) => (state.args || [])[i];
  const when = (iso) => (iso ? U.londonDateTime(iso) : 'N/A');
  const tag = (text, kind, ic) => h('span', { class: `tag ${kind || ''}` }, ic ? icon(ic) : null, text);
  const head = (title, desc, ...actions) => h('div', { class: 'page-head' }, h('div', {}, h('h2', {}, title), desc && h('p', {}, desc)), h('div', { class: 'toolbar' }, ...actions));
  const safe = (u) => (typeof u === 'string' && /^https:\/\/(static|www|api)\.tvmaze\.com\//.test(u) ? u : null);
  const goto = (route) => { location.hash = '#/' + route; };
  const local = (fn) => (e) => { e.preventDefault(); fn(); };
  const link = (route, text, cls) => h('a', { href: '#/' + route, class: cls || null }, text);
  const attribution = () => h('p', { class: 'attr tvmaze-attr' }, 'Programme, episode and people data provided by ', h('a', { href: TVMAZE, target: '_blank', rel: 'noopener noreferrer' }, 'TVmaze.com'),
    ' under ', h('a', { href: 'https://creativecommons.org/licenses/by-sa/4.0/', target: '_blank', rel: 'noopener noreferrer' }, 'CC BY-SA 4.0'), '.');
  const stateNote = (meta) => (meta && meta.state === 'stale' ? note('TVmaze could not be reached, so this is the last copy we held (fetched ' + when(meta.fetched_at) + '). It may be out of date.', 'bad') : null);
  const debounce = (fn, ms = 300) => { let t = 0; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  const stripId = (href, kind) => { const m = typeof href === 'string' && href.match(new RegExp(`/${kind}/(\\d+)$`)); return m ? Number(m[1]) : null; };

  /* Artwork: lazy, aspect-ratio box (no layout shift) and an icon placeholder whenever the image is missing or fails. */
  function art(url, alt, { ratio = '2/3', cls = '', ph = 'image_not_supported' } = {}) {
    const box = h('div', { class: `art ${cls}`, style: `aspect-ratio:${ratio}` });
    const src = safe(url);
    if (!src) { box.append(icon(ph)); box.classList.add('missing'); return box; }
    const img = h('img', { alt, loading: 'lazy', decoding: 'async', referrerpolicy: 'no-referrer', src });
    img.addEventListener('error', () => { img.remove(); box.classList.add('missing'); box.append(icon(ph)); }, { once: true });
    box.append(img); return box;
  }
  const pick = (image) => (image && (image.original || image.medium)) || null;
  const medium = (image) => (image && (image.medium || image.original)) || null;
  function tabs(items, initial) {
    const bar = h('div', { class: 'seg tabs', role: 'tablist' }); const body = h('div', { class: 'tab-body', role: 'tabpanel' });
    const show = async (id) => {
      bar.querySelectorAll('button').forEach((b) => { b.setAttribute('aria-selected', String(b.dataset.id === id)); b.tabIndex = b.dataset.id === id ? 0 : -1; });
      const it = items.find((x) => x.id === id); body.replaceChildren(h('div', { class: 'skel', style: 'height:120px' }));
      try { const node = await it.render(); body.replaceChildren(...[].concat(node)); } catch (e) { body.replaceChildren(U.ErrorState({ title: `${it.label} could not be loaded`, message: e.message, retry: () => show(id) })); }
    };
    items.forEach((it) => bar.append(h('button', { role: 'tab', class: 'seg-btn', 'data-id': it.id, onclick: () => show(it.id) }, it.icon ? icon(it.icon) : null, it.label)));
    bar.addEventListener('keydown', (e) => { const b = [...bar.querySelectorAll('button')]; const i = b.indexOf(document.activeElement); if (i < 0 || !['ArrowRight', 'ArrowLeft'].includes(e.key)) return; const n = b[(i + (e.key === 'ArrowRight' ? 1 : b.length - 1)) % b.length]; n.focus(); n.click(); });
    show(initial || items[0].id); return h('div', {}, bar, body);
  }
  const jsonBtn = (name, getData) => h('button', { class: 'btn', type: 'button', onclick: () => U.download(name, new Blob([JSON.stringify(getData(), null, 2)], { type: 'application/json' })) }, icon('download'), 'JSON');

  /* ---------- search results, ambiguity resolver ---------- */
  views.search = async (root) => {
    const f = (state.filters.search ||= { q: decodeURIComponent(arg() || ''), type: 'all', language: '', genre: '', channel: '', status: '' });
    if (arg() != null) f.q = decodeURIComponent(arg());
    const out = h('div', {}); const resolver = h('div', {});
    const input = h('input', { type: 'search', value: f.q, placeholder: 'Search shows and people', 'aria-label': 'Search shows and people', maxlength: 100 });
    const sel = (label, key, opts) => { const s = h('select', { 'aria-label': label }, h('option', { value: '' }, 'Any'), opts.map((o) => h('option', { value: o }, o))); s.value = f[key]; s.addEventListener('change', () => { f[key] = s.value; run(); }); return h('label', { class: 'fgroup' }, label, s); };
    const typeSel = h('select', { 'aria-label': 'Result type' }, [['all', 'Shows and people'], ['shows', 'Shows only'], ['people', 'People only']].map(([v, l]) => h('option', { value: v }, l))); typeSel.value = f.type; typeSel.addEventListener('change', () => { f.type = typeSel.value; run(); });
    const filtersBox = h('div', { class: 'filters' });
    async function run() {
      f.q = input.value.trim();
      if (f.q.length < 2) { out.replaceChildren(empty('Type at least two characters to search TVmaze.', 'search')); resolver.replaceChildren(); filtersBox.replaceChildren(); return; }
      out.replaceChildren(U.LoadingSkeleton(3, 70));
      let res; try { res = await tv(`/search?q=${encodeURIComponent(f.q)}&type=${f.type}&limit=25`); } catch (e) { out.replaceChildren(U.ErrorState({ title: 'Search is unavailable', message: e.message, retry: run })); return; }
      const shows = res.shows.filter((s) => (!f.language || s.language === f.language) && (!f.genre || s.genres.includes(f.genre)) && (!f.channel || s.channel === f.channel) && (!f.status || s.status === f.status));
      const uniq = (k) => [...new Set(res.shows.flatMap((s) => [].concat(s[k])).filter(Boolean))].sort();
      filtersBox.replaceChildren(h('label', { class: 'fgroup' }, 'Type', typeSel), sel('Language', 'language', uniq('language')), sel('Genre', 'genre', uniq('genres')), sel('Channel', 'channel', uniq('channel')), sel('Status', 'status', uniq('status')));
      out.replaceChildren(
        res.shows.length || f.type !== 'people' ? h('section', {}, h('h3', {}, `Shows (${shows.length}${shows.length !== res.shows.length ? ` of ${res.shows.length}` : ''})`),
          shows.length ? h('div', { class: 'poster-grid' }, shows.map((s) => h('a', { class: 'poster', href: `#/programme/${s.id}`, 'aria-label': `${s.name}, open programme page` },
            h('div', { class: 'img' }, art(s.image, `${s.name} artwork`, { cls: 'fill' })), h('div', { class: 'body' }, h('b', {}, s.name), h('small', {}, [s.year, s.status].filter(Boolean).join(' · ') || 'Details not listed'),
              h('div', { class: 'net' }, s.channel ? U.WithLogo(s.channel, { size: 'table', kind: s.channel_kind === 'web' ? 'streaming' : 'tv' }) : h('small', {}, 'Channel not listed')),
              h('div', {}, s.genres.slice(0, 3).map((g) => h('span', { class: 'badge' }, g))), h('small', { class: 'mono' }, `TVmaze id ${s.id}`))))) : empty('No shows match these filters', 'search_off')) : null,
        res.people.length || f.type !== 'shows' ? h('section', {}, h('h3', {}, `People (${res.people.length})`),
          res.people.length ? h('div', { class: 'person-grid' }, res.people.map(personCard)) : empty('No people found', 'person_search')) : null,
        stateNote(res.meta.shows || res.meta.people), attribution());
      if (f.type !== 'people') resolveBox();
    }
    function resolveBox() {
      resolver.replaceChildren(h('button', { class: 'btn', type: 'button', onclick: async () => {
        resolver.replaceChildren(U.LoadingSkeleton(1, 60));
        try { const r = await tv(`/search/resolve?q=${encodeURIComponent(f.q)}`);
          resolver.replaceChildren(r.state === 'resolved' ? note(`Exactly one show is titled "${r.match.name}": TVmaze id ${r.match.id}.`, 'info') : r.state === 'not_found' ? note('TVmaze has no show with this title.', 'bad')
            : h('div', { class: 'notice' }, h('b', {}, 'Several shows could match.'), ' Nothing was selected automatically. Choose one by its TVmaze id:',
              h('ul', { class: 'cand' }, r.candidates.map((c) => h('li', {}, link(`programme/${c.id}`, `${c.name} (${c.year || 'year not listed'})`), ` · id ${c.id} · ${c.channel || 'channel not listed'}`))),
              r.tvmaze_best_guess && h('small', {}, `TVmaze's own best guess is "${r.tvmaze_best_guess.name}" (id ${r.tvmaze_best_guess.id}); it is shown for reference only and is not treated as verified.`)));
        } catch (e) { resolver.replaceChildren(U.ErrorState({ title: 'Could not resolve', message: e.message })); } } }, icon('rule'), 'Resolve exact title to a TVmaze id'));
    }
    input.addEventListener('input', debounce(run, 350)); input.addEventListener('keydown', (e) => { if (e.key === 'Enter') run(); });
    const lookup = lookupBox();
    root.replaceChildren(head('Search', 'Search TVmaze shows and people, filter the results and open the full record.'), h('div', { class: 'filters' }, h('label', { class: 'fgroup fgrow' }, icon('search'), input)), filtersBox, resolver, out, lookup);
    run();
  };
  function lookupBox() {
    const kind = h('select', { 'aria-label': 'Identifier type' }, [['imdb', 'IMDb (tt0944947)'], ['thetvdb', 'TheTVDB'], ['tvrage', 'TVRage (legacy)']].map(([v, l]) => h('option', { value: v }, l)));
    const val = h('input', { placeholder: 'Identifier', 'aria-label': 'External identifier', maxlength: 12 }); const out = h('div', {});
    const go = async () => { out.replaceChildren(U.LoadingSkeleton(1, 50)); try { const r = await tv(`/lookup?${kind.value}=${encodeURIComponent(val.value.trim())}`); out.replaceChildren(note(`Found ${r.data.name} (TVmaze id ${r.data.id}).`, 'info'), link(`programme/${r.data.id}`, 'Open programme page', 'btn primary')); } catch (e) { out.replaceChildren(note(e.status === 404 ? 'TVmaze has no show with that identifier.' : e.message, 'bad')); } };
    return h('section', { class: 'card', style: 'margin-top:16px' }, h('h3', {}, 'Look up by external identifier'), h('div', { class: 'filters' }, h('label', { class: 'fgroup' }, 'Type', kind), h('label', { class: 'fgroup' }, 'Identifier', val), h('button', { class: 'btn', type: 'button', onclick: go }, icon('travel_explore'), 'Look up')), out);
  }
  function personCard(p) {
    return h('a', { class: 'card interactive person-card', href: `#/person/${p.id || p.person_id}`, 'aria-label': `${p.name}, open profile` },
      art(p.image, `${p.name} profile photo`, { ratio: '3/4', cls: 'person-art', ph: 'person' }), h('b', {}, p.name),
      h('small', {}, [p.country, p.birthday ? `born ${p.birthday}` : null].filter(Boolean).join(' · ') || 'Details not listed'), p.programmes != null && h('small', {}, `${p.programmes} programme${p.programmes === 1 ? '' : 's'} held`));
  }

  /* ---------- programme page ---------- */
  views.programme = async (root) => {
    const id = Number(arg());
    if (!Number.isInteger(id) || id < 1) { root.replaceChildren(U.ErrorState({ title: 'Invalid programme id', message: 'The address must look like #/programme/82.' })); return; }
    const d = await tv(`/shows/${id}/page`);
    const s = d.show; const ch = d.channel; const bg = (d.images.find((i) => i.type === 'background' && i.main) || d.images.find((i) => i.type === 'background'));
    const bgUrl = bg && safe(bg.resolutions && bg.resolutions.original && bg.resolutions.original.url);
    const scope = ch && ch.kind === 'web' ? (ch.country ? (ch.country === 'GB' ? 'UK streaming service' : `Streaming service in ${ch.country}`) : 'Global streaming service') : ch ? 'Linear network' : null;
    const official = safe(s.officialSite) || (typeof s.officialSite === 'string' && /^https:\/\//.test(s.officialSite) ? s.officialSite : null);
    const imdb = s.externals && /^tt\d+$/.test(s.externals.imdb || '') ? `https://www.imdb.com/title/${s.externals.imdb}/` : null;
    const hero = h('section', { class: 'hero' + (bgUrl ? ' has-bg' : ''), style: bgUrl ? `--hero-bg:url("${bgUrl}")` : null },
      h('div', { class: 'hero-art' }, art(pick(s.image), `${s.name} poster`, { cls: 'poster-art' })),
      h('div', { class: 'hero-body' }, h('h2', {}, s.name), h('div', { class: 'toolbar' }, s.status && tag(s.status, s.status === 'Running' ? 'ok' : '', 'info'), s.premiered && tag(`Premiered ${s.premiered}`, '', 'event'), s.ended && tag(`Ended ${s.ended}`, '', 'event_busy'),
        s.language && tag(s.language, '', 'translate'), s.type && tag(s.type, '', 'category'), (s.runtime || s.averageRuntime) && tag(`${s.runtime || s.averageRuntime} min`, '', 'schedule'), (s.genres || []).map((g) => h('span', { class: 'badge' }, g))),
        ch ? h('p', { class: 'channel-line' }, U.WithLogo(ch.name, { size: 'rank', kind: ch.kind === 'web' ? 'streaming' : 'tv' }), h('span', { class: 'tag' }, scope), ch.country && h('span', { class: 'tag' }, ch.country), d.broadcaster && h('span', { class: 'tag' }, `${d.broadcaster.name} group`)) : h('p', {}, 'Network or streaming service not listed by TVmaze.'),
        ch && ch.kind === 'web' && !ch.country ? note('This is a global streaming service. TVmaze listing it does not confirm it can be watched in the UK.', 'info') : null,
        h('p', { class: 'synopsis' }, s.summary || 'No synopsis supplied by TVmaze.'),
        h('div', { class: 'rating', 'aria-label': 'TVmaze community rating' }, icon('star'), h('b', {}, s.rating && s.rating.average != null ? s.rating.average : 'N/A'), h('span', {}, '/ 10 · TVmaze community rating'), h('small', {}, RATING_NOTE)),
        h('div', { class: 'toolbar' }, h('a', { class: 'btn', href: safe(s.url) || TVMAZE, target: '_blank', rel: 'noopener noreferrer' }, icon('open_in_new'), 'View on TVmaze'), official && h('a', { class: 'btn', href: official, target: '_blank', rel: 'noopener noreferrer' }, icon('language'), 'Official site'),
          imdb && h('a', { class: 'btn', href: imdb, target: '_blank', rel: 'noopener noreferrer' }, icon('movie'), 'IMDb'), jsonBtn(`tvmaze-show-${id}.json`, () => d))));
    const seasonTable = (eps) => table([{ h: 'No.', sort: (e) => e.number ?? -1, f: (e) => (e.number != null ? `S${e.season}E${e.number}` : `S${e.season} special`) }, { h: 'Title', wrap: true, sort: (e) => e.name || '', f: (e) => link(`episode/${e.id}`, e.name || 'Untitled') },
      { h: 'Broadcast (London)', sort: (e) => e.airstamp || '', f: (e) => when(e.airstamp) }, { h: 'Runtime', f: (e) => (e.runtime ? `${e.runtime} min` : 'N/A') }, { h: 'Rating', f: (e) => (e.rating && e.rating.average != null ? e.rating.average : 'N/A') }], eps, 'No episodes listed');
    const episodes = (list) => {
      const seasons = d.seasons; const holder = h('div', {}); const numbers = [...new Set(list.map((e) => e.season))].sort((a, b) => a - b);
      const draw = (n) => { const eps = list.filter((e) => e.season === n); const sInfo = seasons.find((x) => x.number === n); holder.replaceChildren(h('p', { class: 'sub' }, [sInfo && sInfo.episodeOrder ? `${sInfo.episodeOrder} episodes ordered` : null, sInfo && sInfo.premiereDate ? `premiered ${sInfo.premiereDate}` : null, sInfo && sInfo.endDate ? `ended ${sInfo.endDate}` : null].filter(Boolean).join(' · ')), seasonTable(eps)); };
      const chips = h('div', { class: 'chips', role: 'group', 'aria-label': 'Seasons' }, numbers.map((n) => h('button', { class: 'chip', 'aria-pressed': 'false', onclick: (e) => { chips.querySelectorAll('.chip').forEach((c) => { c.classList.remove('on'); c.setAttribute('aria-pressed', 'false'); }); e.currentTarget.classList.add('on'); e.currentTarget.setAttribute('aria-pressed', 'true'); draw(n); } }, `Season ${n}`)));
      if (numbers.length) { chips.firstChild.click(); } else holder.append(empty('TVmaze lists no episodes for this show', 'event_busy'));
      return [chips, holder];
    };
    const people = (items, kind) => items.length ? h('div', { class: 'person-grid' }, items.map((c) => { const p = c.person; return h('a', { class: 'card interactive person-card', href: `#/person/${p.id}`, 'aria-label': `${p.name}${c.character ? ' as ' + c.character.name : ''}` },
      art(medium(p.image), `${p.name} profile photo`, { ratio: '3/4', cls: 'person-art', ph: 'person' }), h('b', {}, p.name), c.character && h('small', {}, `as ${c.character.name}${c.voice ? ' (voice)' : ''}${c.self ? ' (self)' : ''}`)); })) : empty('Not listed by TVmaze', 'groups');
    const crew = () => { if (!d.crew.length) return empty('No crew listed by TVmaze', 'engineering'); const by = {}; d.crew.forEach((c) => { (by[c.type] ||= []).push(c.person); });
      return h('div', {}, Object.entries(by).sort().map(([role, ps]) => h('div', { class: 'crew-row' }, h('b', {}, role), h('span', {}, ps.map((p, i) => [i ? ', ' : '', link(`person/${p.id}`, p.name)]))))); };
    const gallery = () => { if (!d.images.length) return empty('No artwork listed by TVmaze', 'image_not_supported'); const kinds = [...new Set(d.images.map((i) => i.type))];
      return kinds.map((k) => h('section', {}, h('h3', {}, k[0].toUpperCase() + k.slice(1)), h('div', { class: 'gallery' }, d.images.filter((i) => i.type === k).map((i) => { const r = i.resolutions || {}; const w = (r.original || r.medium || {}); return art((r.medium || r.original || {}).url, `${s.name} ${k}`, { ratio: w.width && w.height ? `${w.width}/${w.height}` : '16/9', cls: 'gal' }); })))); };
    const aka = () => (d.akas.length ? table([{ h: 'Title', k: 'name' }, { h: 'Country', f: (a) => (a.country ? a.country.name : 'Not specified') }], d.akas) : empty('No alternative titles', 'translate'));
    const schedule = () => h('div', { class: 'grid2' }, panel(`Upcoming (${d.upcoming.length})`, d.upcoming.length ? seasonTable(d.upcoming) : empty('No upcoming episodes listed', 'upcoming')), panel(`Previous (${d.previous.length})`, d.previous.length ? seasonTable(d.previous) : empty('No previous episodes listed', 'history')));
    const alt = async () => { const r = await tv(`/shows/${id}/alternatelists`); if (!r.data.length) return empty('TVmaze has no alternate episode lists for this show', 'format_list_numbered'); const holder = h('div', {});
      return [h('div', { class: 'chips' }, r.data.map((l) => h('button', { class: 'chip', onclick: async () => { holder.replaceChildren(U.LoadingSkeleton(1, 60)); try { const e = await tv(`/alternatelists/${l.id}/alternateepisodes?embed=episodes`); holder.replaceChildren(table([{ h: 'Season', k: 'season' }, { h: 'Number', k: 'number' }, { h: 'Episode', wrap: true, f: (x) => { const ep = x._embedded && x._embedded.episodes; return ep ? link(`episode/${ep.id}`, ep.name || 'Untitled') : 'N/A'; } }], e.data, 'No episodes in this list')); } catch (x) { holder.replaceChildren(U.ErrorState({ title: 'List unavailable', message: x.message })); } } }, l.name || `List ${l.id}`))), holder]; };
    const specials = async () => { const r = await tv(`/shows/${id}/episodes?specials=true`); return [note('Includes specials (significant and insignificant), which the regular episode list leaves out.', 'info'), seasonTable(r.data)]; };
    root.replaceChildren(stateNote(d.meta), hero, h('div', { class: 'cards', style: 'margin:16px 0' }, metric('Seasons', fmt(d.seasons.length), 'view_list'), metric('Episodes listed', fmt(d.episodes.length), 'event', d.truncated ? 'List truncated for size' : 'Regular episodes'), metric('Main cast', fmt(d.cast.length), 'groups'), metric('Upcoming', fmt(d.upcoming.length), 'upcoming')),
      tabs([{ id: 'eps', label: 'Seasons & episodes', icon: 'view_list', render: () => episodes(d.episodes) }, { id: 'cast', label: 'Cast', icon: 'groups', render: () => people(d.cast) }, { id: 'crew', label: 'Crew', icon: 'engineering', render: crew },
        { id: 'sched', label: 'Upcoming & previous', icon: 'event', render: schedule }, { id: 'img', label: 'Images', icon: 'photo_library', render: gallery }, { id: 'aka', label: 'Alternative titles', icon: 'translate', render: aka },
        { id: 'spec', label: 'With specials', icon: 'star', render: specials }, { id: 'alt', label: 'Alternate lists', icon: 'format_list_numbered', render: alt }]), attribution());
  };

  /* ---------- episode page ---------- */
  views.episode = async (root) => {
    const id = Number(arg()); if (!Number.isInteger(id) || id < 1) { root.replaceChildren(U.ErrorState({ title: 'Invalid episode id', message: 'The address must look like #/episode/1.' })); return; }
    const r = await tv(`/episodes/${id}?embed=show,guestcast,guestcrew`); const e = r.data; const emb = e._embedded || {}; const show = emb.show;
    const guests = emb.guestcast || [], gcrew = emb.guestcrew || [];
    root.replaceChildren(stateNote(r.meta), head(e.name || 'Untitled episode', show ? `${show.name} · ${e.number != null ? `Season ${e.season}, episode ${e.number}` : `Season ${e.season} special`}` : null,
      show && link(`programme/${show.id}`, 'Programme page', 'btn'), h('a', { class: 'btn', href: safe(e.url) || TVMAZE, target: '_blank', rel: 'noopener noreferrer' }, icon('open_in_new'), 'View on TVmaze'), jsonBtn(`tvmaze-episode-${id}.json`, () => r)),
      h('div', { class: 'detail-wide' }, art(pick(e.image) || (show && pick(show.image)), `${e.name || 'Episode'} still`, { ratio: e.image ? '16/9' : '2/3', cls: 'still' }),
        h('div', {}, h('p', { class: 'synopsis' }, e.summary || 'No description supplied by TVmaze.'), h('dl', { class: 'kv' }, ...[['Type', e.type], ['Season', e.season], ['Number', e.number], ['Broadcast (London)', when(e.airstamp)], ['Runtime', e.runtime ? `${e.runtime} min` : null], ['Community rating', e.rating && e.rating.average]].flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v ?? 'N/A')])),
          note(RATING_NOTE, 'info'))),
      h('h3', {}, `Guest cast (${guests.length})`), guests.length ? h('div', { class: 'person-grid' }, guests.map((c) => personCard({ id: c.person.id, name: c.person.name, image: medium(c.person.image), country: c.character ? `as ${c.character.name}` : null }))) : empty('No guest cast listed', 'groups'),
      h('h3', {}, `Guest crew (${gcrew.length})`), gcrew.length ? table([{ h: 'Role', k: 'type' }, { h: 'Person', f: (c) => link(`person/${c.person.id}`, c.person.name) }], gcrew) : empty('No guest crew listed', 'engineering'), attribution());
  };

  /* ---------- person page ---------- */
  views.person = async (root) => {
    const id = Number(arg()); if (!Number.isInteger(id) || id < 1) { root.replaceChildren(U.ErrorState({ title: 'Invalid person id', message: 'The address must look like #/person/7.' })); return; }
    const r = await tv(`/people/${id}`); const p = r.data;
    const credits = (name, cols) => async () => { const c = await tv(`/people/${id}/${name}?embed=${name === 'guestcastcredits' ? 'episode' : 'show'}`); return c.data.length ? table(cols, c.data, 'No credits') : empty('No credits listed by TVmaze', 'theaters'); };
    const showCell = (c) => { const sh = c._embedded && c._embedded.show; const sid = sh ? sh.id : stripId(c._links && c._links.show && c._links.show.href, 'shows'); const nm = sh ? sh.name : (c._links && c._links.show && c._links.show.name) || (sid ? `Show ${sid}` : null); return sid ? link(`programme/${sid}`, nm) : 'N/A'; };
    root.replaceChildren(stateNote(r.meta), head(p.name, [p.country && p.country.name, p.birthday && `born ${p.birthday}`, p.deathday && `died ${p.deathday}`, p.gender].filter(Boolean).join(' · ') || 'Biographical details not listed',
      h('a', { class: 'btn', href: safe(p.url) || TVMAZE, target: '_blank', rel: 'noopener noreferrer' }, icon('open_in_new'), 'View on TVmaze'), jsonBtn(`tvmaze-person-${id}.json`, () => r)),
      h('div', { class: 'detail-wide person' }, art(pick(p.image), `${p.name} profile photo`, { ratio: '3/4', cls: 'person-art big', ph: 'person' }), h('div', {}, h('dl', { class: 'kv' }, ...[['Country', p.country && p.country.name], ['Birthday', p.birthday], ['Deathday', p.deathday], ['Gender', p.gender], ['Last updated at TVmaze', p.updated ? when(new Date(p.updated * 1000).toISOString()) : null]].flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v ?? 'N/A')])))),
      tabs([{ id: 'cast', label: 'Cast credits', icon: 'theater_comedy', render: credits('castcredits', [{ h: 'Programme', wrap: true, f: showCell }, { h: 'Character', f: (c) => (c._links.character ? c._links.character.name : 'N/A') }, { h: 'Voice', f: (c) => (c.voice ? 'Yes' : 'No') }, { h: 'As self', f: (c) => (c.self ? 'Yes' : 'No') }]) },
        { id: 'crew', label: 'Crew credits', icon: 'engineering', render: credits('crewcredits', [{ h: 'Programme', wrap: true, f: showCell }, { h: 'Role', k: 'type' }]) },
        { id: 'guest', label: 'Guest appearances', icon: 'person_add', render: credits('guestcastcredits', [{ h: 'Episode', wrap: true, f: (c) => { const ep = c._embedded && c._embedded.episode; const eid = ep ? ep.id : stripId(c._links && c._links.episode && c._links.episode.href, 'episodes'); return eid ? link(`episode/${eid}`, ep ? ep.name : `Episode ${eid}`) : 'N/A'; } }, { h: 'Character', f: (c) => (c._links.character ? c._links.character.name : 'N/A') }, { h: 'Voice', f: (c) => (c.voice ? 'Yes' : 'No') }]) }]), attribution());
  };

  /* ---------- People Directory ---------- */
  views.people = async (root) => {
    const f = (state.filters.people ||= { q: '', offset: 0 }); const out = h('div', {});
    const input = h('input', { type: 'search', value: f.q, placeholder: 'Search people by name', 'aria-label': 'Search people', maxlength: 100 });
    async function run() {
      f.q = input.value.trim(); out.replaceChildren(U.LoadingSkeleton(2, 120));
      if (f.q && f.q.length < 2) { out.replaceChildren(empty('Type at least two characters', 'search')); return; }
      try {
        const r = await tv(`/people/directory?limit=24&offset=${f.offset}${f.q ? '&q=' + encodeURIComponent(f.q) : ''}`);
        out.replaceChildren(r.meta.live_search === 'unavailable' ? note('TVmaze live search is unavailable; showing people already stored locally.', 'bad') : null,
          r.data.items.length ? h('div', { class: 'person-grid' }, r.data.items.map(personCard)) : empty(f.q ? `No people match "${f.q}"` : 'No people stored yet', 'groups', f.q ? 'Check the spelling or try a surname.' : 'Search to bring people in from TVmaze; they are stored as you browse.'),
          U.Pager(r.data.total, 24, f.offset, (o) => { f.offset = o; run(); }), h('small', { style: 'color:var(--mute)' }, r.meta.note), attribution());
      } catch (e) { out.replaceChildren(U.ErrorState({ title: 'People could not be loaded', message: e.message, retry: run })); }
    }
    input.addEventListener('input', debounce(() => { f.offset = 0; run(); }, 350));
    root.replaceChildren(head('People Directory', 'Actors, creators and crew from TVmaze. Search to add people to the directory; open a profile for programme appearances, characters and production credits.', U.ExportButton((fmtName) => `/api/v1/tvmaze/export?dataset=people&format=${fmtName}`)),
      h('div', { class: 'filters' }, h('label', { class: 'fgroup fgrow' }, icon('search'), input)), out);
    run();
  };

  /* ---------- Broadcasters ---------- */
  views.broadcasters = async (root) => {
    const f = (state.filters.bcast ||= { selected: '' });
    const qs = ctx.fq ? ctx.fq() : '';
    const res = await api('/analytics/broadcasters' + qs); const items = res.data.items; const first = items[0] || {};
    const cov = first.coverage || {}; const bf = res.data.backfill;
    const pick = items.find((b) => b.id === f.selected);
    const redo = () => ctx.render();
    root.replaceChildren(head('Broadcasters', 'BBC, ITV, Channel 4, Channel 5 and Sky, grouped from the channels found in the TVmaze schedule. Channels are matched by verified TVmaze network ids first, then by name (regional and HD variants included).', U.ExportButton((n) => `/api/v1/tvmaze/export?dataset=schedule&format=${n}`)),
      cov.state === 'complete' ? note(first.coverage_note, 'info') : note(`${first.coverage_note || 'Schedule coverage is unknown.'}${cov.tv_pct != null ? ` Linear schedule ingested for ${cov.tv_days_ingested} of ${cov.days} days (${cov.tv_pct}%).` : ''}${bf && bf.periods.some((p) => p.fetched_days) ? ' Missing days are being fetched in the background of this view; reload to see progress.' : ''}`, cov.state === 'none' ? 'bad' : ''),
      h('div', { class: 'broadcaster-grid' }, items.map((b) => U.BroadcasterCard(b, (x) => { f.selected = f.selected === x.id ? '' : x.id; redo(); }, f.selected === b.id))),
      pick ? h('div', { class: 'grid2', style: 'margin-top:16px' },
        panel(`${pick.name}: programme distribution by genre`, pick.genres.length ? U.ChannelBarChart(pick.genres, 'genre', 'programmes', '') : empty('No genre data for this period', 'category')),
        panel(`${pick.name}: channels and services`, h('div', {}, h('p', {}, h('b', {}, 'Linear channels')), pick.channels.length ? h('div', { class: 'chan-list' }, pick.channels.map((c) => h('span', { class: 'tag' }, c))) : h('small', {}, 'None in this period'),
          h('p', {}, h('b', {}, 'UK streaming services')), pick.streaming_services.length ? h('div', { class: 'chan-list' }, pick.streaming_services.map((c) => h('span', { class: 'tag' }, c))) : h('small', {}, 'None found'),
          h('small', {}, `${fmt(pick.upcoming_programmes)} upcoming programmes · ${fmt(pick.upcoming_broadcasts)} upcoming broadcasts`)))) : null,
      table([{ h: 'Broadcaster', sort: (b) => b.name, f: (b) => U.WithLogo(b.name, { size: 'table' }) }, { h: 'Programmes', num: true, sort: (b) => b.programmes ?? -1, f: (b) => fmt(b.programmes) }, { h: 'Broadcasts', num: true, sort: (b) => b.broadcasts ?? -1, f: (b) => fmt(b.broadcasts) },
        { h: 'Channels', num: true, f: (b) => fmt(b.channel_count) }, { h: 'Scheduled hours', num: true, f: (b) => fmt(b.scheduled_hours, 1) }, { h: 'Previous broadcasts', num: true, f: (b) => fmt(b.previous_broadcasts) }, { h: 'Change', f: (b) => (b.change_pct == null ? 'N/A' : `${b.change_pct > 0 ? '+' : ''}${b.change_pct}%`) },
        { h: 'Upcoming programmes', num: true, f: (b) => fmt(b.upcoming_programmes) }, { h: 'Data', f: (b) => ({ complete: 'Complete', partial: 'Partial', not_ingested: 'Not ingested' }[b.data_state]) }], items, 'No broadcasters'),
      note(res.data.note + ' Official audience viewers and share come only from audience-measurement sources (for example Barb), never from TVmaze.', 'info'), attribution());
  };

  /* ---------- Streaming Schedule ---------- */
  views['streaming-schedule'] = async (root) => {
    const f = (state.filters.sschedule ||= { mode: 'stored', scope: 'uk', date: new Date().toISOString().slice(0, 10), q: '', offset: 0 });
    const out = h('div', {});
    const SCOPES = { uk: 'UK services (local to the UK)', global: 'Global services (UK availability not confirmed)', other_local: 'Other countries\' local services', all: 'All stored' };
    const stored = async () => {
      const rng = await api('/analytics/range' + (ctx.fq ? ctx.fq() : '')); const r = rng.range;
      const data = await api('/tv/streaming' + ctx.qs({ date_from: r.start_date, date_to: r.end_date, scope: f.scope === 'all' ? '' : f.scope, q: f.q, limit: 25, offset: f.offset }));
      const cov = await tv(`/schedule/coverage?start=${r.start_date}&end=${r.end_date}`);
      return [covNote(cov.data, cov.meta), data.items.length ? table([{ h: 'Date', k: 'broadcast_date' }, { h: 'Time', k: 'broadcast_time' }, { h: 'Service', sort: (x) => x.channel || '', f: (x) => (x.channel ? U.WithLogo(x.channel, { size: 'table', kind: 'streaming' }) : 'N/A') },
        { h: 'Availability', f: (x) => scopeTag(x.availability_scope) }, { h: 'Programme', wrap: true, f: (x) => link(`programme/${x.programme_id}`, x.programme_name || 'N/A') }, { h: 'Episode', wrap: true, f: (x) => (x.episode_id ? link(`episode/${x.episode_id}`, x.episode_title || 'Untitled') : 'N/A') }], data.items, '') : empty('No stored streaming broadcasts for this selection', 'event_busy', 'The schedule for these dates may not be ingested yet; an empty list is not a confirmed absence of releases.'),
      U.Pager(data.total, 25, f.offset, (o) => { f.offset = o; run(); }), h('small', { style: 'color:var(--mute)' }, `Selected range ${r.start_date} to ${r.end_date}. Times in ${data.timezone}.`)];
    };
    const live = async () => { const r = await tv(`/schedule/streaming?date=${f.date}&scope=${f.scope === 'all' ? 'all' : f.scope === 'global' ? 'global' : 'uk'}`); const rows = r.data;
      return [stateNote(r.meta), r.meta.scope_note && note(r.meta.scope_note, 'info'), table([{ h: 'Time (UTC)', f: (e) => (e.airstamp || '').slice(11, 16) || 'N/A' }, { h: 'Service', f: (e) => { const w = e._embedded && e._embedded.show && e._embedded.show.webChannel; return w ? U.WithLogo(w.name, { size: 'table', kind: 'streaming' }) : 'N/A'; } },
        { h: 'Country', f: (e) => { const w = e._embedded && e._embedded.show && e._embedded.show.webChannel; return w ? (w.country ? w.country.code : 'Global') : 'N/A'; } }, { h: 'Programme', wrap: true, f: (e) => { const s = e._embedded && e._embedded.show; return s ? link(`programme/${s.id}`, s.name) : 'N/A'; } }, { h: 'Episode', wrap: true, f: (e) => link(`episode/${e.id}`, e.name || 'Untitled') }], rows, 'TVmaze lists nothing for this date and scope. That is what TVmaze returned, not proof that nothing was released.')]; };
    async function run() { out.replaceChildren(U.LoadingSkeleton(2, 100)); try { out.replaceChildren(...(await (f.mode === 'live' ? live() : stored()))); } catch (e) { out.replaceChildren(U.ErrorState({ title: 'Streaming schedule unavailable', message: e.message, retry: run })); } }
    const modeSel = h('select', { 'aria-label': 'Source' }, [['stored', 'Stored schedule (selected date range)'], ['live', 'Live from TVmaze (one date)']].map(([v, l]) => h('option', { value: v }, l))); modeSel.value = f.mode; modeSel.addEventListener('change', () => { f.mode = modeSel.value; f.offset = 0; draw(); run(); });
    const scopeSel = h('select', { 'aria-label': 'Availability' }, Object.entries(SCOPES).filter(([k]) => f.mode === 'stored' || ['uk', 'global', 'all'].includes(k)).map(([v, l]) => h('option', { value: v }, l))); scopeSel.value = f.scope; scopeSel.addEventListener('change', () => { f.scope = scopeSel.value; f.offset = 0; run(); });
    const date = h('input', { type: 'date', value: f.date, 'aria-label': 'Date' }); date.addEventListener('change', () => { f.date = date.value; run(); });
    const q = h('input', { type: 'search', value: f.q, placeholder: 'Programme or episode', 'aria-label': 'Search streaming schedule', maxlength: 100 }); q.addEventListener('input', debounce(() => { f.q = q.value.trim(); f.offset = 0; run(); }));
    const bar = h('div', { class: 'filters' });
    function draw() { bar.replaceChildren(h('label', { class: 'fgroup' }, 'Source', modeSel), h('label', { class: 'fgroup' }, 'Availability', scopeSel), f.mode === 'live' ? h('label', { class: 'fgroup' }, 'Date', date) : h('label', { class: 'fgroup' }, icon('search'), q), U.ExportButton((n) => `/api/v1/tvmaze/export?dataset=schedule&format=${n}`)); }
    draw();
    root.replaceChildren(head('Streaming Schedule', 'Linear networks, UK streaming services and global streaming services are kept apart. A global service in the UK schedule is not confirmed as available in the UK.'), bar, out, attribution()); run();
  };
  const scopeTag = (s) => ({ uk: tag('UK service', 'ok', 'check_circle'), global: tag('Global: UK not confirmed', 'warn', 'public'), other_local: tag('Other country', '', 'flag'), unknown: tag('Unknown', '', 'help') }[s] || tag('Not recorded', '', 'help'));
  function covNote(c, meta) {
    const k = c.kinds; const msg = c.state === 'complete' ? `Schedule ingested for all ${c.days} days in this range.` : c.state === 'none' ? `No schedule has been ingested for these ${c.days} days. Empty results here are not a confirmed absence of broadcasts.` : `Schedule ingested for ${k.streaming.complete_days} of ${c.days} days (streaming) and ${k.tv.complete_days} of ${c.days} (linear). Figures are lower bounds.`;
    return note(msg + (meta && meta.note ? '' : ''), c.state === 'complete' ? 'info' : c.state === 'none' ? 'bad' : '');
  }
  ctx.covNote = covNote;

  /* ---------- API Explorer ---------- */
  views['api-explorer'] = async (root) => {
    const cat = await tv('/endpoints'); const flat = cat.groups.flatMap((g) => g.endpoints.map((e) => ({ ...e, group: g.group })));
    const f = (state.filters.explorer ||= { name: flat[0].name, params: {} });
    const out = h('pre', { class: 'json-out', tabindex: '0', 'aria-label': 'Response' }, 'Choose an endpoint and press Send.'); const stat = h('div', { class: 'toolbar' });
    const form = h('div', { class: 'filters' }); const urlLine = h('code', { class: 'mono url-line' });
    const sample = { id: '82', resource: 'shows', page: '0', date: new Date().toISOString().slice(0, 10), q: 'game of thrones', season: '1', number: '1' };
    function build() {
      const e = flat.find((x) => x.name === f.name); const route = e.route.split(' ')[1].split('?')[0]; const pathParams = [...route.matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
      const qkeys = { search_shows: ['q'], search_people: ['q'], singlesearch: ['q'], lookup: ['imdb', 'thetvdb', 'tvrage'], schedule: ['date', 'country'], schedule_web: ['date', 'scope', 'country'], schedule_full: ['country', 'limit', 'offset'], show_index: ['page'], show: ['embed'], show_episodes: ['specials'], alternateepisodes: ['embed'], episodebynumber: ['season', 'number'], episodesbydate: ['date'], episode: ['embed'], person: ['embed'], castcredits: ['embed'], crewcredits: ['embed'], guestcastcredits: ['embed'], people_index: ['page'], updates_shows: ['since', 'limit'], updates_people: ['since', 'limit'] }[e.name] || [];
      const keys = [...pathParams, ...qkeys]; form.replaceChildren(...keys.map((k) => { const i = h('input', { value: f.params[k] ?? (pathParams.includes(k) ? sample[k] || '1' : ''), placeholder: k === 'embed' ? 'episodes,cast' : k === 'since' ? 'day | week | month' : sample[k] || '', 'aria-label': k, maxlength: 100 }); i.addEventListener('input', () => { f.params[k] = i.value; paint(); }); return h('label', { class: 'fgroup' }, k + (pathParams.includes(k) ? ' (path)' : ''), i); }));
      const paint = () => { let p = route; pathParams.forEach((k) => { p = p.replace(`{${k}}`, encodeURIComponent((f.params[k] ?? sample[k] ?? '1'))); }); const params = new URLSearchParams(); qkeys.forEach((k) => { const v = (f.params[k] ?? '').trim(); if (v) params.set(k, v); }); const text = p + (params.toString() ? '?' + params.toString() : ''); urlLine.textContent = 'GET ' + text; urlLine.dataset.path = text; };
      paint();
    }
    const send = async () => { const path = urlLine.dataset.path.replace('/api/v1', ''); out.textContent = 'Loading…'; const t0 = performance.now();
      try { const res = await fetch('/api/v1' + path, { headers: { Accept: 'application/json' } }); const body = await res.json().catch(() => ({})); const text = JSON.stringify(body, null, 2);
        stat.replaceChildren(tag(`HTTP ${res.status}`, res.ok ? 'ok' : 'bad'), tag(`${Math.round(performance.now() - t0)} ms`), body.meta && body.meta.state ? tag(`source: ${body.meta.state}`) : null, tag(`${fmt(text.length)} characters`));
        out.textContent = text.length > 40000 ? text.slice(0, 40000) + '\n… truncated for display (use Copy or the API docs for the full response)' : text; out.dataset.full = text;
      } catch (e) { out.textContent = 'Request failed: ' + e.message; } };
    const sel = h('select', { 'aria-label': 'Endpoint' }, cat.groups.map((g) => h('optgroup', { label: g.group }, g.endpoints.map((e) => h('option', { value: e.name }, `${e.upstream} → ${e.route.split(' ')[1].replace('/api/v1/tvmaze', '')}`))))); sel.value = f.name;
    sel.addEventListener('change', () => { f.name = sel.value; f.params = {}; build(); });
    build();
    const cur = () => flat.find((x) => x.name === f.name);
    root.replaceChildren(head('API Explorer', 'Try each supported TVmaze endpoint through this platform\'s validated, cached API. Only these endpoints can be called; invalid parameters are rejected before any upstream request.', h('a', { class: 'btn', href: '/docs', target: '_blank', rel: 'noopener' }, icon('api'), 'Swagger UI')),
      h('div', { class: 'card' }, h('div', { class: 'filters' }, h('label', { class: 'fgroup fgrow' }, 'Endpoint (TVmaze → this platform)', sel)), form, h('div', { class: 'toolbar' }, urlLine),
        h('div', { class: 'toolbar' }, h('button', { class: 'btn primary', type: 'button', onclick: send }, icon('play_arrow'), 'Send'), h('button', { class: 'btn', type: 'button', onclick: async () => { try { await navigator.clipboard.writeText(out.dataset.full || out.textContent); U.Toast('Response copied', 'ok'); } catch { U.Toast('Copy is not available here', 'info'); } } }, icon('content_copy'), 'Copy response'),
          h('button', { class: 'btn', type: 'button', onclick: () => { const t = urlLine.dataset.path; navigator.clipboard && navigator.clipboard.writeText(`curl -s '${location.origin}${t}'`).then(() => U.Toast('curl command copied', 'ok'), () => {}); } }, icon('terminal'), 'Copy curl')),
        h('p', { class: 'sub', id: 'ex-notes' }, ''), stat, out),
      h('h3', {}, 'All supported endpoints'), table([{ h: 'Family', k: 'group' }, { h: 'TVmaze endpoint', f: (e) => h('code', {}, e.upstream) }, { h: 'This platform', f: (e) => h('code', {}, e.route) }, { h: 'Cache', f: (e) => (e.cache === 'long' ? '24 h (index / full schedule)' : 'API_CACHE_TTL') }, { h: 'Status', f: (e) => tag(e.status, e.status === 'implemented' ? 'ok' : 'warn') }, { h: 'Notes', wrap: true, k: 'notes' }], flat, ''),
      attribution());
    const notes = () => { const n = $('#ex-notes'); if (n) n.textContent = cur().notes || ''; };
    sel.addEventListener('change', notes); setTimeout(notes, 0);
  };
  const $ = (s, r = document) => r.querySelector(s);

  /* ---------- Data Sources ---------- */
  views['data-sources'] = async (root) => {
    const [pv, sync, cat] = await Promise.all([api('/providers'), tv('/sync/status'), tv('/endpoints')]);
    const counts = sync.counts; const rows = [['Programmes', counts.tv_programmes], ['Schedule entries', counts.tv_episodes], ['Catalogue episodes', counts.tv_show_episodes], ['Seasons', counts.tv_seasons], ['People', counts.tv_people], ['Credits', counts.tv_credits], ['Alternative titles', counts.tv_akas], ['Images', counts.tv_images]];
    root.replaceChildren(head('Data Sources', 'Where every figure comes from, how it is licensed and how fresh it is.'),
      h('div', { class: 'cards' }, rows.map(([k, v]) => metric(k, fmt(v), 'database'))),
      h('section', { class: 'card', style: 'margin-top:16px' }, h('h3', {}, 'TVmaze (programme, schedule and people metadata)'), h('p', {}, 'Public REST API at api.tvmaze.com. No API key is used. Provides programmes, episodes, seasons, people, credits, artwork and schedules. It does not provide audience viewing figures; its ratings are community scores.'),
        h('dl', { class: 'kv' }, h('dt', {}, 'Endpoints supported'), h('dd', {}, String(cat.groups.reduce((n, g) => n + g.endpoints.length, 0))), h('dt', {}, 'Standard cache'), h('dd', {}, 'API_CACHE_TTL (default 60 minutes)'), h('dt', {}, 'Full schedule and indexes'), h('dd', {}, '24 hours (as TVmaze caches them)'), h('dt', {}, 'Schedule dates ingested'), h('dd', {}, `${sync.coverage.complete} (${sync.coverage.first || 'none'} to ${sync.coverage.last || 'none'})`)),
        h('p', {}, 'Data licence: ', h('a', { href: 'https://creativecommons.org/licenses/by-sa/4.0/', target: '_blank', rel: 'noopener noreferrer' }, 'CC BY-SA 4.0'), ' (attribution and ShareAlike). This is separate from the platform software licence (MIT). Source: ', h('a', { href: TVMAZE, target: '_blank', rel: 'noopener noreferrer' }, 'tvmaze.com'), '.'),
        note('TVmaze Enterprise API access is an optional commercial arrangement. It is not enabled and no enterprise credentials are configured.', 'info')),
      h('h3', {}, 'All data providers'), h('div', { class: 'cards provgrid' }, pv.providers.map(U.ProviderCard)), h('p', { class: 'sub' }, pv.note),
      h('h3', {}, 'Recent synchronisation runs'), table([{ h: 'Started (London)', f: (r) => when(r.started_at) }, { h: 'Resource', k: 'resource' }, { h: 'Mode', k: 'mode' }, { h: 'Status', f: (r) => tag(r.status, r.status === 'success' ? 'ok' : r.status === 'failed' ? 'bad' : 'warn') }, { h: 'Examined', k: 'examined' }, { h: 'Refreshed', k: 'refreshed' }, { h: 'Unchanged', k: 'unchanged' }, { h: 'Not held (skipped)', k: 'skipped' }, { h: 'Errors', k: 'errors' }], sync.recent, 'No incremental syncs have run yet'),
      h('h3', {}, 'Recent changes'), table([{ h: 'When (London)', f: (r) => when(r.changed_at) }, { h: 'Entity', k: 'entity_type' }, { h: 'Id', k: 'entity_id' }, { h: 'Change', k: 'change' }], sync.changes, 'No changes recorded yet'),
      h('div', { class: 'toolbar', style: 'margin-top:12px' }, U.ExportButton((n) => `/api/v1/tvmaze/export?dataset=sync_log&format=${n}`)), attribution());
  };

  /* ---------- API Monitoring ---------- */
  views.monitoring = async (root) => {
    const m = await tv('/monitoring'); const u = m.upstream; const ing = m.ingestion; const c = m.cache;
    const stateTag = { connected: tag('Connected', 'ok', 'cloud_done'), degraded: tag('Degraded', 'warn', 'warning'), unknown: tag('No requests yet', '', 'help'), disabled: tag('Disabled', 'bad', 'block') }[u.state];
    const ok = ing.last_run_status === 'success';
    root.replaceChildren(head('API Monitoring', 'Upstream connectivity (can TVmaze be reached?) is reported separately from data ingestion (was data actually stored?).', U.ExportButton((n) => `/api/v1/tvmaze/export?dataset=requests&format=${n}`)),
      h('h3', {}, 'Upstream connectivity ', stateTag),
      h('div', { class: 'cards' }, metric('Availability', u.availability_pct == null ? 'N/A' : `${u.availability_pct}%`, 'cloud_done', `${fmt(u.requests)} requests sampled`), metric('Average response', u.avg_latency_ms == null ? 'N/A' : `${fmt(u.avg_latency_ms)} ms`, 'speed'), metric('P95 latency', u.p95_latency_ms == null ? 'N/A' : `${fmt(u.p95_latency_ms)} ms`, 'timer'),
        metric('Failed requests', fmt(u.failed), 'error'), metric('Rate-limit responses (429)', fmt(u.rate_limited), 'hourglass_top', `Budget ${u.budget_per_10s} per 10 s`), metric('Cache hits / misses', `${c.hits} / ${c.misses}`, 'cached', c.hit_rate_pct == null ? 'No lookups yet' : `${c.hit_rate_pct}% hit rate · ${c.stale_served} stale served`)),
      h('h3', {}, 'Data ingestion ', ok ? tag('Last run succeeded', 'ok', 'check_circle') : ing.last_run_status ? tag(`Last run ${ing.last_run_status}`, 'bad', 'error') : tag('No runs yet', '', 'help')),
      h('div', { class: 'cards' }, metric('Last successful sync', ing.last_successful_sync ? when(ing.last_successful_sync) : 'never', 'sync'), metric('Programmes ingested', fmt(ing.records_ingested.programmes), 'movie'), metric('Schedule entries ingested', fmt(ing.records_ingested.episodes), 'event'),
        metric('Duplicates prevented', fmt(ing.duplicates_prevented), 'content_copy'), metric('Records rejected', fmt(ing.rejected), 'rule'), metric('Historical date coverage', m.coverage.first ? `${m.coverage.first} → ${m.coverage.last}` : 'None', 'date_range', `${m.coverage.complete} complete, ${m.coverage.failed} failed days`)),
      note(m.note, 'info'),
      h('h3', {}, 'Requests per endpoint'), table([{ h: 'Endpoint', sort: (e) => e.endpoint, f: (e) => h('code', {}, e.endpoint) }, { h: 'Requests', num: true, sort: (e) => e.requests, f: (e) => fmt(e.requests) }, { h: 'Failed', num: true, f: (e) => fmt(e.failed) }, { h: '429', num: true, f: (e) => fmt(e.rate_limited) },
        { h: 'Avg ms', num: true, f: (e) => fmt(e.avg_latency_ms) }, { h: 'P95 ms', num: true, f: (e) => fmt(e.p95_latency_ms) }, { h: 'Cache hits', num: true, f: (e) => fmt((c.by_endpoint[e.endpoint] || {}).hits) }, { h: 'Cache misses', num: true, f: (e) => fmt((c.by_endpoint[e.endpoint] || {}).misses) }], m.endpoints, 'No upstream requests recorded yet'),
      h('h3', {}, 'HTTP status codes (retained request log)'), table([{ h: 'Status', k: 'status' }, { h: 'Requests', num: true, f: (r) => fmt(r.requests) }], Object.entries(m.status_codes).map(([k, v]) => ({ status: k, requests: v })), 'No requests yet'),
      h('h3', {}, 'Incremental update checkpoints'), table([{ h: 'Resource', f: (r) => r.resource }, { h: 'Status', f: (r) => tag(r.status, r.status === 'idle' || r.status === 'complete' ? 'ok' : r.status === 'failed' ? 'bad' : 'warn') }, { h: 'Updated', f: (r) => (r.updated_at ? when(r.updated_at) : 'never') }, { h: 'Cursor', wrap: true, f: (r) => (r.cursor ? (r.cursor.pending ? `${r.cursor.pending.length} queued` : `page ${r.cursor.page}`) : 'N/A') }],
        [...Object.values(m.sync.updates), ...Object.values(m.sync.index)], ''), attribution());
  };

  // replaceChildren(null) would print "null": drop empty children for every view.
  const wrapped = {};
  for (const [k, fn] of Object.entries(views)) wrapped[k] = (root, ...a) => { const orig = root.replaceChildren.bind(root); root.replaceChildren = (...kids) => orig(...kids.flat().filter((x) => x != null && x !== false)); return fn(root, ...a); };
  return { views: wrapped, covNote };
};
})();
