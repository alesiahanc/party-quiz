const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
let endsAt = null;                       // when the current team's time runs out, on this device's clock
const secondsLeft = () => endsAt === null ? null : Math.max(0, (endsAt - performance.now()) / 1000);

async function post(path, data) {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || 'Something went wrong');
  return j;
}

/* Live updates. Reconnects by itself when the Wi-Fi drops or a phone wakes up. */
function live(role, token, onState, onLink) {
  let es, last = 0;
  const open = () => {
    if (es) es.close();
    last = performance.now();
    es = new EventSource(`/events?role=${role}&token=${encodeURIComponent(token || '')}`);
    es.onmessage = e => {
      last = performance.now(); onLink(true);
      const s = JSON.parse(e.data), left = s.current && s.current.left;
      endsAt = left === null || left === undefined ? null : performance.now() + left * 1000;
      onState(s);
    };
    es.addEventListener('ping', () => { last = performance.now(); onLink(true); });
  };
  open();
  setInterval(() => { if (performance.now() - last > 6000) { onLink(false); open(); } }, 1000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) open(); });
  addEventListener('online', open);
  addEventListener('pageshow', e => { if (e.persisted) open(); });
  return open;
}

/* ---- themes ---- */
let theme = '';
function setTheme(t) {
  if (t === theme) return false;
  theme = t; document.documentElement.dataset.theme = t;
  const m = $('meta[name=theme-color]'); if (m) m.content = getComputedStyle(document.documentElement).getPropertyValue('--night').trim();
  return true;
}
const cast = () => (typeof CAST === 'undefined' ? null : CAST[theme]) || [];
/* one creature; size is a CSS length */
const creature = (i, mood, size) => { const c = cast(); return c.length ? `<div class="cr" style="width:${size};height:calc(${size}*1.1)">${c[i % c.length][mood]}</div>` : ''; };
const TILT = [-4, 4, 0];
/* a creature hiding behind something: left, top, size, how far it pops up */
const peeker = (i, left, top, size, up) => cast().length ? `<div class="pk" aria-hidden="true" style="left:${left};top:${top};--u:${up};--r:${TILT[i % 3]}deg">${creature(i, 'peek', size)}</div>` : '';
(function hide() {
  const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
  document.querySelectorAll('.pk.up').forEach(p => p.classList.remove('up'));
  setTimeout(() => {
    const all = [...document.querySelectorAll('.pk:not(.last)')].filter(p => p.offsetParent), p = all[Math.floor(Math.random() * all.length)];
    document.querySelectorAll('.pk.last').forEach(x => x.classList.remove('last'));
    if (p) p.classList.add('up', 'last');
    setTimeout(hide, still ? 8000 : 1500 + Math.random() * 2000);
  }, still ? 0 : 700 + Math.random() * 2600);
})();
/* party = someone just scored: stars at Christmas, petals in the meadow */
let fallKey = '';
function falling(party, n) {
  const key = theme + party + n, box = $('#falling'); if (key === fallKey || !box) return; fallKey = key;
  const R = (a, b) => a + Math.random() * (b - a), pick = a => a[Math.floor(Math.random() * a.length)];
  const one = () => {
    if (theme === 'christmas' && !party) { const z = R(6, 15); return [`width:${z}px;height:${z}px;border-radius:50%;background:#f7f4ec;opacity:${pick([.55, .75, .9])}`, R(9, 17)]; }
    if (theme === 'christmas') { const z = R(14, 30); return [`width:${z}px;height:${z}px;background:${pick(['#f7f4ec', '#f2b84b', '#ffd9d4', '#8fe3d0', '#d1425a'])};clip-path:polygon(50% 0,61% 36%,100% 50%,61% 64%,50% 100%,39% 64%,0 50%,39% 36%)`, R(4.2, 8)]; }
    const z = R(16, 33); return [`width:${z}px;height:${z * .7}px;border-radius:80% 20% 70% 30%;background:${pick(['#ffb298', '#f8afc3', '#ee7fa2', '#ffc24b', '#fff3e6'])}`, R(4, 7.8)];
  };
  box.innerHTML = theme === 'christmas' || (theme === 'meadow' && party) ? Array.from({length: n}, () => { const [css, t] = one(); return `<i style="left:${R(0, 99)}%;${css};animation-duration:${t}s;animation-delay:-${R(0, t)}s"></i>`; }).join('') : '';
}
