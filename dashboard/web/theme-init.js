/* Runs before first paint (loaded synchronously in <head>) so the saved theme never flashes. Modes: system | light | dark. */
(() => {
  let mode = 'system';
  try { mode = localStorage.getItem('theme-mode') || localStorage.getItem('theme') || 'system'; } catch { /* storage blocked */ }
  if (!['system', 'light', 'dark'].includes(mode)) mode = 'system';
  const dark = mode === 'dark' || (mode === 'system' && !matchMedia('(prefers-color-scheme: light)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  document.documentElement.dataset.themeMode = mode;
  try {
    const nav = localStorage.getItem('nav-collapsed');
    if (nav === '1') document.documentElement.dataset.nav = 'collapsed';
  } catch { /* ignore */ }
})();
