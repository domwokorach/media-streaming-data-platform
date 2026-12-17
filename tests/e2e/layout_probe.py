"""Browser layout probes shared by the responsive end-to-end test and the manual screenshot script.

The probes never hide a defect: they report page-level horizontal overflow, elements that extend past the card or
panel that contains them, sibling cards that overlap, and logos that did not render.
"""

ROUTES = ["overview", "weekly", "monthly", "yearly", "population", "channels", "streaming", "schedule", "news", "monitoring",
          "data-catalogue", "pipelines", "quality", "health", "settings"]
VIEWPORTS = [(320, 568), (375, 667), (390, 844), (768, 1024), (1024, 768), (1280, 800), (1440, 900), (1484, 920), (1920, 1080)]

PROBE_JS = r"""
() => {
  const de = document.documentElement, out = {page: [], escapes: [], overlaps: [], logos: []};
  const vw = de.clientWidth;
  if (de.scrollWidth > vw + 1) out.page.push(`document scrollWidth ${de.scrollWidth} > viewport ${vw}`);
  if (document.body.scrollWidth > vw + 1) out.page.push(`body scrollWidth ${document.body.scrollWidth} > viewport ${vw}`);
  const name = (e) => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  // Anything that is clipped on purpose by its own scroll container is not a defect.
  const scrolls = (e) => { const o = getComputedStyle(e); return /(auto|scroll)/.test(o.overflowX); };
  const inScroller = (e) => { for (let p = e.parentElement; p; p = p.parentElement) if (scrolls(p)) return true; return false; };
  for (const e of document.querySelectorAll('main *, .filterbar *, header *')) {
    const r = e.getBoundingClientRect(); if (!r.width || !r.height) continue;
    if (inScroller(e) || scrolls(e) || e.closest('svg') || e.closest('.sr') || e.classList.contains('sr')) continue;   // .sr = visually hidden text; scrollers clip on purpose
    if (r.right > vw + 1 || r.left < -1) out.escapes.push(`${name(e)} spans ${Math.round(r.left)}..${Math.round(r.right)} (viewport ${vw})`);
    const p = e.parentElement; if (!p || p === document.body) continue;
    const pr = p.getBoundingClientRect(), ps = getComputedStyle(p);
    if (/^(card|bcard|metric|chart-card|panel)/.test((p.className || '').toString().split(' ')[0] || '') || p.classList.contains('card')) {
      if (r.right > pr.right + 1 || r.left < pr.left - 1) out.escapes.push(`${name(e)} exceeds ${name(p)} (${Math.round(r.right - pr.right)}px right)`);
    }
    if (e.scrollWidth > e.clientWidth + 1 && ps.display !== 'inline' && /hidden|clip/.test(getComputedStyle(e).overflowX) === false && e.clientWidth > 0 && !/^(svg|path|input|select|button|a|img|td|th|tr|table)$/i.test(e.tagName) && getComputedStyle(e).whiteSpace !== 'nowrap')
      out.escapes.push(`${name(e)} content wider than box (${e.scrollWidth} > ${e.clientWidth})`);
  }
  for (const grid of document.querySelectorAll('.broadcaster-grid, .chgrid')) {
    const cards = [...grid.children].map((c) => c.getBoundingClientRect());
    for (let i = 0; i < cards.length; i++) for (let j = i + 1; j < cards.length; j++) {
      const a = cards[i], b = cards[j];
      if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) out.overlaps.push(`cards ${i} and ${j} overlap`);
    }
  }
  for (const w of document.querySelectorAll('.brand-logo')) {
    const img = w.querySelector('img'); const r = w.getBoundingClientRect();
    out.logos.push({ size: [Math.round(r.width), Math.round(r.height)], img: !!img && img.complete && img.naturalWidth > 0, fallback: !img });
  }
  return out;
}
"""
