/* Harry desktop shell: connects the design's window to the native app (harry.py).
   Window controls, dragging, resizing, window title, saved theme, external links. */
(() => {
  const post = (o) => {
    try { window.webkit.messageHandlers.harry.postMessage(JSON.stringify(o)); } catch (e) { /* opened in a browser */ }
  };
  const cfg = window.HARRY_CFG || {};

  /* ---- window controls (titlebar) ---- */
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-win]');
    if (b) { e.stopPropagation(); post({ cmd: b.dataset.win }); }
  }, true);

  /* ---- drag the window by the titlebar, double-click to maximise ---- */
  const dragZone = (t) => t.closest('[data-drag]') || t.closest('.titlebar .app');
  document.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    if (e.detail === 1 && dragZone(e.target)) { post({ cmd: 'drag' }); return; }
    const rz = e.target.closest('[data-rz]');
    if (rz) { e.preventDefault(); post({ cmd: 'resize', edge: rz.dataset.rz }); }
  });
  document.addEventListener('dblclick', (e) => { if (dragZone(e.target)) post({ cmd: 'max' }); });

  /* ---- native window title follows the title shown in the titlebar ---- */
  const wt = document.querySelector('[data-wintitle]');
  const sendTitle = () => post({ cmd: 'title', text: wt.textContent.trim() });
  new MutationObserver(sendTitle).observe(wt, { childList: true, characterData: true, subtree: true });
  sendTitle();

  /* ---- theme: Dark / Light / System, saved on this PC ---- */
  /* "System" follows the desktop's dark/light setting, which harry.py reads
     (WebKit's prefers-color-scheme doesn't see Mint's dark themes). */
  let choice = cfg.theme || 'dark';
  let sysDark = cfg.systemDark !== undefined ? !!cfg.systemDark
    : !matchMedia('(prefers-color-scheme: light)').matches;   // opened in a browser
  const designSetTheme = window.setTheme;          // from the design script
  const apply = (t) => {
    designSetTheme(t === 'system' ? (sysDark ? 'dark' : 'light') : t);
    document.querySelectorAll('[data-th]').forEach((b) => b.classList.toggle('on', b.dataset.th === t));
  };
  window.setTheme = (t) => { choice = t; apply(t); post({ cmd: 'save', key: 'theme', value: t }); };
  window.harrySystemDark = (on) => { sysDark = !!on; if (choice === 'system') apply('system'); };
  apply(choice);

  /* ---- links that open in the browser ---- */
  document.addEventListener('click', (e) => {
    if (e.target.closest('[data-open-studio]')) post({ cmd: 'open', url: 'https://aistudio.google.com/apikey' });
  }, true);

  /* ---- maximised state from the app (hides resize edges) ---- */
  window.harrySetMaxed = (on) => document.documentElement.classList.toggle('maxed', !!on);
})();
