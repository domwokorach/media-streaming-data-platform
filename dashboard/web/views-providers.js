/* Data-provider status components and the YouTube Live view. DOM/SVG only; no markup strings. */
(() => {
'use strict';
const U = window.UI;
const { h, icon, fmt } = U;

/* ---------------- components ---------------- */
// Severity classes give colour, but every state also has its own icon and a text label (never colour alone).
function ProviderBadge(p, opts = {}) {
  return h('span', { class: `pill sev-${p.severity}${p.syncing ? ' spin' : ''}`, role: 'status', title: `${p.name}: ${p.message}` },
    icon(p.icon), h('span', {}, opts.withName ? `${p.name} · ${p.state_label}` : p.state_label));
}

function ProviderCard(p) {
  const rows = [
    ['Source', p.source], ['Data classification', p.classification], ['Refresh frequency', p.refresh_frequency],
    ['Last successful sync', p.last_success_local ? `${p.last_success_local} (London)` : 'Never'],
    p.published_at ? ['Published', U.londonDateTime(p.published_at)] : null,
    p.licence ? ['Licence', p.licence] : null,
  ].filter(Boolean);
  return h('article', { class: `card provider sev-${p.severity}`, 'aria-label': `${p.name} connection status` },
    h('div', { class: 'ph' }, h('h3', {}, p.name), ProviderBadge(p)),
    h('p', { class: 'pmsg' }, p.message),
    h('dl', { class: 'kv small' }, rows.flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v)])),
    p.attribution ? h('small', { class: 'attr' }, p.attribution) : null);
}

function ProvidersStrip(providers) {
  return h('section', { class: 'card sources-strip', 'aria-label': 'Data sources' },
    h('h3', {}, icon('hub'), 'Data sources'),
    h('div', { class: 'chips' }, providers.map((p) => h('a', { class: 'chip', href: '#/health', title: p.message }, ProviderBadge(p, { withName: true })))));
}

function QuotaMeter(q) {
  const pct = Math.min(100, Math.round((100 * q.used) / q.limit)), guard = Math.round((100 * q.guard_at) / q.limit);   // guard = share of quota at which polling pauses
  return h('div', { class: 'quota' },
    h('div', { class: 'qhead' }, h('b', {}, 'YouTube API quota'), h('small', {}, `${fmt(q.used)} of ${fmt(q.limit)} units used today · polling pauses at ${fmt(q.guard_at)} (${guard}%) · resets ${U.londonTime(q.resets_at) || ''} London`)),
    U.ProgressIndicator(q.used, q.limit, 'API quota used', `${pct}%`));
}

function YouTubeChannelCard(c) {
  const live = c.state === 'connected';
  const total = c.total_viewers == null ? 'N/A' : fmt(c.total_viewers);
  return h('article', { class: `card ytchan${live ? ' live' : ''}`, 'aria-label': `${c.name} YouTube livestream` },
    h('div', { class: 'top' }, U.BrandLogo({ name: c.name, domain: c.domain, logo: c.logo }, { size: 'lg' }),
      h('div', { style: 'min-width:0' }, h('h3', {}, c.name), c.url ? h('a', { href: c.url, target: '_blank', rel: 'noopener noreferrer', class: 'small' }, c.handle, ' ', icon('open_in_new')) : h('small', {}, c.handle))),
    h('div', { class: 'big' }, h('b', {}, total), h('small', {}, c.total_viewers == null ? '' : `concurrent viewers${c.stream_count > 1 ? ` across ${c.stream_count} streams` : ''}`)),
    h('p', { class: 'pmsg' }, icon(live ? 'sensors' : c.state === 'no_active_livestream' ? 'videocam_off' : 'info'), c.message),
    c.streams.length ? h('ul', { class: 'streams' }, c.streams.slice(0, 5).map((s) => h('li', {},
      h('a', { href: s.url, target: '_blank', rel: 'noopener noreferrer' }, s.title || s.video_id),
      h('span', { class: 'v' }, s.viewers == null ? 'count hidden' : fmt(s.viewers)),
      s.started_at ? h('small', {}, ` since ${U.londonTime(s.started_at)}`) : null))) : null,
    c.streams.length > 5 ? h('small', {}, `+${c.streams.length - 5} more live streams`) : null);
}

Object.assign(U, { ProviderBadge, ProviderCard, ProvidersStrip, QuotaMeter, YouTubeChannelCard });

/* ---------------- views ---------------- */
window.ProviderViews = (ctx) => {
  const { api, panel, note, state } = ctx;
  const views = {};
  const head = (title, desc, ...actions) => h('div', { class: 'page-head' }, h('div', {}, h('h2', {}, title), desc && h('p', {}, desc)), h('div', { class: 'toolbar' }, ...actions));
  let gran = 'day';

  views.youtube = async (root) => {
    const [live, hist] = await Promise.all([api('/analytics/youtube/live'), api(`/analytics/youtube/history?granularity=${gran}`)]);
    const p = live.provider;
    const seg = U.PeriodSelector(gran, (g) => { gran = g; ctx.render(); });
    const labels = hist.labels;
    const chart = (key, name) => (hist.series.length ? panel(name, U.SeriesChart({ type: 'line', labels, series: hist.series.map((s) => ({ name: s.name, values: s[key] })), unit: 'viewers', label: name }), `Per ${gran}`) : null);
    root.replaceChildren(
      head('YouTube livestreams', 'Concurrent viewers of live streams on the official UK news channels. Updated by the server every minute; this page refreshes every 30 seconds.'),
      h('div', { class: 'notice warn', role: 'note' }, icon('info'), ' ', live.not_audience_note),
      h('div', { class: 'grid2' }, U.ProviderCard(p), h('div', { class: 'card' }, U.QuotaMeter(live.quota),
        h('small', { class: 'attr' }, `Last poll: ${live.polled_at ? U.londonDateTime(live.polled_at) + ' (London)' : 'none yet'}. ${live.refresh_frequency}.`))),
      h('h2', {}, 'Channels'),
      h('div', { class: 'cards ytgrid' }, live.channels.map(U.YouTubeChannelCard)),
      h('div', { class: 'page-head', style: 'margin-top:24px' }, h('div', {}, h('h2', {}, 'History'), h('p', {}, 'Stored daily roll-ups of the viewer counts above. Average = mean across polls while live; Peak = highest poll.')), h('div', { class: 'toolbar' }, seg)),
      hist.series.length
        ? h('div', { class: 'grid2' }, chart('peak', 'Peak concurrent viewers'), chart('average', 'Average concurrent viewers'))
        : U.EmptyState('No livestream history stored yet', 'history', `History builds from the first successful poll${hist.coverage.first_day ? '' : ' while a channel is live'}. Earlier periods are left empty, never estimated.`),
      hist.coverage.days_with_data ? note(`History covers ${hist.coverage.first_day} to ${hist.coverage.last_day} (${hist.coverage.days_with_data} day${hist.coverage.days_with_data === 1 ? '' : 's'} with data), shown in ${hist.timezone}.`, 'info') : null,
      h('p', { class: 'attr' }, live.attribution));
    state.youtube = live;
  };
  return views;
};
})();
