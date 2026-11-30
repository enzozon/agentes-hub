// Kit compartilhado das páginas-protótipo (descartável).
import { THREE, TYPES, ORD7, notes, byName, AGENTS, QS, R, G, pick, svg, UNI } from './lib.js';
export * from './lib.js';
export const $ = (s, r = document) => r.querySelector(s);
export const css = v => getComputedStyle(document.body).getPropertyValue(v).trim();
export const rgba = (h, a) => { const n = parseInt(h.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
export const ts = () => new Date().toTimeString().slice(0, 8);
export const lerp = (a, b, k) => a + (b - a) * k;
const DPR = Math.min(devicePixelRatio || 1, 1.5);
export function fitc(cv) { const w = cv.clientWidth, h = cv.clientHeight; if (!w || !h) return null; if (cv.width !== Math.round(w * DPR) || cv.height !== Math.round(h * DPR)) { cv.width = Math.round(w * DPR); cv.height = Math.round(h * DPR); } const g = cv.getContext('2d'); g.setTransform(DPR, 0, 0, DPR, 0, 0); return [g, w, h]; }
const mkc = el => { const c = document.createElement('canvas'); c.className = 'fill'; el.appendChild(c); return c; };

// ---------- simulador de eventos dos agentes ----------
// ---------- fonte de eventos: simulada (padrão, para demonstração) ou ao vivo (?src=live) ----------
// Esquema do evento ao vivo (events.jsonl): {ts, agent, provider, action: read|write|create|search|answer|publish, path, query?, text?, score?}
// Nunca contém conteúdo de nota: só caminho, tipo e metadados (regra LGPD do design).
export const QP = new URLSearchParams(location.search);
export const LIVE = QP.get('src') === 'live';
const subs = []; export const sim = { on: f => subs.push(f), n: 0, live: LIVE };
const emit = ev => { if (QP.has('noev')) return; sim.n++; subs.forEach(f => { try { f(ev); } catch (e) { console.error(e); } }); };
export const PROVIDERS = { anthropic: { c: '#f5b84a', i: 'spark' }, openai: { c: '#5aa9ff', i: 'terminal' }, google: { c: '#f472b6', i: 'rocket' }, outro: { c: '#cfd6e2', i: 'users' } };
const FOLDER_TYPE = { seguradoras: 'seguradora', produtos: 'produto', regras: 'regra', processos: 'processo', conceitos: 'conceito', corretoras: 'corretora', faq: 'faq', mocs: 'moc' };
export const typeOf = (path, fmType) => { const top = (path || '').split(/[\/]/)[0].toLowerCase(); return FOLDER_TYPE[top] || (TYPES[fmType] ? fmType : ORD7[Math.abs([...(path || 'x')].reduce((h, c) => h * 31 + c.charCodeAt(0) | 0, 7)) % ORD7.length]); };
const noteOf = path => { const name = (path || '').split(/[\/]/).pop().replace(/\.md$/, ''); let n = notes.find(x => x.path === path || x.n === name); if (!n) { n = { id: notes.length, n: name, t: typeOf(path), path }; notes.push(n); } return n; };
const agentOf = e => { const pv = PROVIDERS[e.provider] || PROVIDERS.outro; return { n: e.agent || e.provider || 'agente', c: pv.c, i: pv.i }; };
if (LIVE) {
  try { const r = await fetch('/api/notes', { cache: 'no-store' }); const list = await r.json(); if (list.length) { notes.length = 0; list.forEach((x, i) => notes.push({ id: i, n: x.name, t: typeOf(x.path, x.type), path: x.path })); } } catch (e) { console.warn('live: /api/notes indisponível', e); }
  let lastQ = null; const es = new EventSource('/api/events');
  es.onmessage = m => { let e; try { e = JSON.parse(m.data); } catch { return; } const ag = agentOf(e);
    if (e.action === 'search') { lastQ = { q: e.query || '(busca)', a: '', h: [] }; return emit({ kind: 'ask', q: lastQ, ag, n: sim.n }); }
    if (e.action === 'answer') return emit({ kind: 'answer', q: { ...(lastQ || { q: '', h: [] }), a: e.text || 'respondido' }, ag });
    const kind = e.action === 'publish' ? 'publish' : (e.action === 'write' || e.action === 'create') ? 'create' : 'read';
    emit({ kind, ag, note: noteOf(e.path), score: Number.isFinite(e.score) ? e.score.toFixed(2) : '' }); };
} else {
  let busy = false, qn = 0, k = 0;
  function askFlow() { busy = true; const q = QS[qn++ % QS.length], ag = AGENTS[0]; emit({ kind: 'ask', q, ag, n: qn }); q.h.forEach((h, i) => setTimeout(() => emit({ kind: 'read', ag, note: byName(h), score: (.95 - i * .08 - R() * .03).toFixed(2), rank: i, q }), 600 * (i + 1))); setTimeout(() => { emit({ kind: 'answer', q, ag, n: qn }); busy = false; }, 600 * (q.h.length + 1)); }
  setInterval(() => { if (busy || document.hidden) return; k++; if (k % 8 === 0) return askFlow(); const ag = pick(AGENTS), note = pick(notes);
    if (k % 11 === 0) return emit({ kind: 'create', ag: AGENTS[1], note, score: 'novo' }); if (k % 13 === 0) return emit({ kind: 'publish', ag: AGENTS[0], note, score: 'ok' });
    emit({ kind: 'read', ag, note, score: (.55 + R() * .43).toFixed(2) }); }, 1050);
  setTimeout(() => askFlow(), 900);
}
export const ACT = { read: ['LEU', '#5aa9ff'], create: ['CRIOU', '#3ee0a1'], publish: ['PUBLICOU', '#f5b84a'], ask: ['BUSCOU', '#a78bfa'], answer: ['RESPONDEU', '#3ee0a1'] };

// ---------- laços ----------
const ticks = []; export const onTick = f => { if (!QP.has('notick')) ticks.push(f); }; setInterval(() => ticks.forEach(f => { try { f(); } catch (e) { console.error(e); } }), 160);
const slow = []; export const onSlow = f => { if (!QP.has('noslow')) slow.push(f); }; setInterval(() => { const t = UNI.uTime.value; slow.forEach(f => { try { f(t, .066); } catch (e) { console.error(e); } }); }, 66);
const anims = []; let last = performance.now(), fr = [], fpsEl;
export const onFrame = f => anims.push(f);
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches; let lastDraw = 0;
function loop(now) { if (document.hidden || (REDUCED && now - lastDraw < 160)) { requestAnimationFrame(loop); last = now; return; } lastDraw = now; const dt = Math.min(.05, (now - last) / 1000); fr.push(now - last); last = now; UNI.uTime.value += dt; const t = UNI.uTime.value;
  anims.forEach(f => { try { f(t, dt); } catch (e) { console.error(e); } });
  if (fr.length >= 60) { const a = fr.reduce((x, y) => x + y) / fr.length, s = fr.slice().sort((x, y) => x - y); window.__fps = { fps: 1000 / a, p95: s[Math.floor(s.length * .95)] }; (window.__fpsHist ||= []).push(window.__fps); fr = []; if (fpsEl) fpsEl.textContent = `${Math.round(1000 / a)} fps`; }
  requestAnimationFrame(loop); }
requestAnimationFrame(loop);

// ---------- página ----------
export function invader(c = '#ff7a45', s = 4) { const cv = document.createElement('canvas'), px = ['..X....X..', '...X..X...', '..XXXXXX..', '.XX.XX.XX.', 'XXXXXXXXXX', 'X.XXXXXX.X', 'X.X....X.X', '...XX.XX..']; cv.width = 10 * s; cv.height = 8 * s; const g = cv.getContext('2d'); g.fillStyle = c; px.forEach((r, y) => [...r].forEach((ch, x) => { if (ch === 'X') g.fillRect(x * s, y * s, s - .5, s - .5); })); return cv; }
export function page(o) {
  document.title = o.doc || (o.title || 'Schmid').replace(/<[^>]+>/g, '');
  if (o.theme) document.body.classList.add(...o.theme.split(' '));
  Object.entries(o.vars || {}).forEach(([k, v]) => document.body.style.setProperty(k, v));
  const w = document.createElement('div'); w.className = 'wrap'; document.body.appendChild(w);
  if (o.header !== false) {
    const h = document.createElement('div'); h.className = 'hdr'; w.appendChild(h);
    const lg = document.createElement('div'); lg.className = 'lg'; h.appendChild(lg);
    if (o.logo === 'invader' || !o.logo) lg.appendChild(invader(o.logoColor || css('--acc'), 4)); else if (o.logo.startsWith('<')) lg.innerHTML = o.logo; else lg.innerHTML = `<div style="width:42px;height:42px;display:grid;place-items:center;border:1px solid var(--bd2);background:var(--pn2)">${svg(o.logo, o.logoColor || css('--acc'), 24)}</div>`;
    const tt = document.createElement('div'); tt.className = 'tt'; tt.innerHTML = `<b>${o.title}</b><div class="s1">${o.sub || ''}</div>${o.tags ? `<div class="tags">${o.tags.map(([t, c, f]) => `<span class="tag ${f ? 'f' : ''}" style="color:${c}">${f ? `<span>${t}</span>` : t}</span>`).join('')}</div>` : ''}`; h.appendChild(tt);
    const kp = document.createElement('div'); kp.className = 'kp'; h.appendChild(kp);
    (o.kpis || []).forEach(q => { const d = document.createElement('div'); d.innerHTML = `<div class="lb">${q.l}</div><div class="v" style="color:${q.c || 'var(--tx)'}"></div><div class="w">${q.w || ''}</div>`; kp.appendChild(d); const v = d.querySelector('.v'); const up = () => v.innerHTML = typeof q.v === 'function' ? q.v() : q.v; up(); if (typeof q.v === 'function') onTick(up); });
    if (o.clock !== false) { const ck = document.createElement('div'); ck.className = 'ck'; ck.innerHTML = `<div class="v"></div><div class="lb">BRT · NOV 28</div>`; h.appendChild(ck); const v = ck.firstChild; setInterval(() => v.textContent = ts(), 1000); v.textContent = ts(); }
  }
  if (o.ticker) { const t = document.createElement('div'); t.className = 'tick'; t.innerHTML = `<span class="lv">● ${o.tickerLabel || 'LIVE FEED'}</span><span class="tr">${(o.ticker === true ? defTicker() : o.ticker).repeat(3)}</span>`; w.appendChild(t); }
  const g = document.createElement('div'); g.className = 'grid'; g.style.gridTemplateColumns = o.cols; g.style.gridTemplateRows = o.rows; g.style.gridTemplateAreas = o.areas; w.appendChild(g);
  const B = {};
  Object.entries(o.panels).forEach(([key, p]) => {
    const pn = document.createElement('div'); pn.className = 'pn'; pn.style.gridArea = key; if (p.nc) pn.style.setProperty('--nc', p.nc); if (p.style) pn.style.cssText += p.style; g.appendChild(pn);
    if (p.t !== undefined) { const c = p.c || css('--acc'); pn.innerHTML = `<div class="ph"><span class="no ${p.nf ? 'f' : ''}" style="color:${c};${p.nf ? `background:${c}` : ''}">${p.no || ''}</span><b>${p.t}</b><span class="sb">${p.sb || ''}</span><span class="r" style="color:${p.rc || c}">${p.r || ''}</span></div>`; }
    const b = document.createElement('div'); b.className = 'pb' + (p.pad ? ' pad' : ''); pn.appendChild(b); B[key] = b; B[key + 'Panel'] = pn;
  });
  if (o.foot) { const f = document.createElement('div'); f.className = 'foot'; f.innerHTML = o.foot; w.appendChild(f); }
  fpsEl = document.createElement('div'); fpsEl.className = 'fps'; fpsEl.textContent = '— fps'; if (QP.has('debug')) document.body.appendChild(fpsEl);
  if (QP.has('pres')) { document.body.classList.add('pres'); document.body.style.overflow = 'hidden'; const fit = () => { w.style.transform = ''; const k = Math.min(1, innerHeight / w.scrollHeight, innerWidth / w.scrollWidth); w.style.transformOrigin = 'top center'; w.style.transform = k < 1 ? `scale(${k})` : ''; }; requestAnimationFrame(fit); setTimeout(fit, 400); addEventListener('resize', fit); }
  if (LIVE) { const lv = document.createElement('div'); lv.className = 'livebadge'; lv.textContent = '● AO VIVO · events.jsonl'; document.body.appendChild(lv); }
  return B;
}
export function defTicker() { return ORD7.map(t => `<span><b style="color:${TYPES[t].c}">●</b> ${TYPES[t].l.toUpperCase()} ${notes.filter(n => n.t === t).length} <b style="color:#3ee0a1">▲${1 + Math.floor(R() * 3)}</b></span>`).join('') + `<span>INGEST raw/manual-auto-porto.pdf → 6 notas</span><span>PUBLICADO comercial 09:12</span><span style="color:#ff6b6b">VENCIDA regras/cep-restrito</span><span>LGPD-GUARD 0 bloqueios</span>`; }
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
export const nn = n => `${svg(TYPES[n.t].i, TYPES[n.t].c, 10)} ${esc(n.n)}`;

// ---------- widgets ----------
export const W = {};
W.html = (el, h) => { el.innerHTML = h; return el; };
W.big = (el, o) => { el.classList.add('pad'); el.innerHTML = `<div class="lb">${o.l}</div><div class="big" style="color:${o.c}"></div><div class="lb" style="margin-top:4px">${o.sub || ''}</div>${o.row3 ? `<div class="row3">${o.row3.map(([a, b, c]) => `<div><div class="lb">${a}</div><div class="v" style="color:${c || 'var(--tx)'}">${b}</div></div>`).join('')}</div>` : ''}`; const v = el.querySelector('.big'); let x = o.start ?? 412; const up = () => { if (o.step) x += o.step(); v.textContent = o.fmt ? o.fmt(x) : Math.round(x).toLocaleString('pt-BR'); }; up(); onTick(up); return el; };
W.kv = (el, rows) => { el.classList.add('pad'); el.innerHTML = rows.map(([a, b, c]) => `<div class="kv"><span>${a}</span><span style="color:${c || 'var(--tx)'}">${b}</span></div>`).join(''); return el; };
// série com área
W.line = (el, o = {}) => { const c = mkc(el), col = o.c || css('--up'), n = o.n || 90, s = []; let v = 100; for (let i = 0; i < n; i++) { v += (o.drift ?? .4) + G() * (o.vol ?? 1.6); s.push(v); }
  onTick(() => { if (R() < .5) { v += (o.drift ?? .4) + G() * (o.vol ?? 1.6); s.push(v); s.shift(); } const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h);
    const mn = Math.min(...s), mx = Math.max(...s), X = i => 4 + i / (n - 1) * (w - (o.label ? 52 : 10)), Y = y => h - 8 - (y - mn) / (mx - mn || 1) * (h - 18);
    g.strokeStyle = 'rgba(255,255,255,.05)'; for (let i = 1; i < 4; i++) { g.beginPath(); g.moveTo(0, h * i / 4); g.lineTo(w, h * i / 4); g.stroke(); }
    if (o.fill !== false) { const gr = g.createLinearGradient(0, 0, 0, h); gr.addColorStop(0, rgba(col, .35)); gr.addColorStop(1, rgba(col, 0)); g.beginPath(); s.forEach((y, i) => i ? g.lineTo(X(i), Y(y)) : g.moveTo(X(i), Y(y))); g.lineTo(X(n - 1), h); g.lineTo(X(0), h); g.fillStyle = gr; g.fill(); }
    g.beginPath(); s.forEach((y, i) => i ? g.lineTo(X(i), Y(y)) : g.moveTo(X(i), Y(y))); g.strokeStyle = col; g.lineWidth = 1.5; g.stroke();
    const lx = X(n - 1), ly = Y(s[n - 1]); g.fillStyle = col; g.beginPath(); g.arc(lx, ly, 2.5, 0, 7); g.fill();
    if (o.label) { const t = o.label(s[n - 1]); g.font = '700 9px JetBrains Mono'; const tw = g.measureText(t).width + 8; g.fillStyle = col; g.fillRect(lx + 4, ly - 7, tw, 13); g.fillStyle = '#000'; g.fillText(t, lx + 8, ly + 3); } }); return el; };
// várias ondas (router load / discovery load)
W.waves = (el, o = {}) => { const c = mkc(el), cols = o.cols || ['#ff5d5d', '#f5b84a']; let ph = 0; onSlow((t) => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); cols.forEach((col, k) => { g.beginPath(); for (let x = 0; x <= w; x += 3) { const y = h / 2 + Math.sin(x / (9 + k * 4) + t * (2 + k)) * h * .28 * (1 - k * .3) + Math.sin(x / 31 + t) * h * .1; x ? g.lineTo(x, y) : g.moveTo(x, y); } g.strokeStyle = col; g.lineWidth = 1.3; g.stroke(); }); }); return el; };
// barras verticais segmentadas por categoria
W.bars = (el, o) => { const c = mkc(el), it = o.items, val = it.map(() => 3 + R() * 6), seg = o.seg || 14; sim.on(ev => { const i = it.findIndex(x => x.k === ev.note?.t); if (i >= 0) val[i] += 2; });
  onTick(() => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const mx = Math.max(...val, 10), bw = (w - 8) / it.length; g.font = '8.5px JetBrains Mono';
    it.forEach((x, i) => { val[i] = Math.max(1, val[i] * .985); const k = Math.round(val[i] / mx * seg), x0 = 6 + i * bw, sh = (h - 30) / seg; g.fillStyle = '#5b6470'; g.textAlign = 'center'; g.fillText(val[i].toFixed(0), x0 + bw / 2, 10);
      for (let s = 0; s < seg; s++) { g.fillStyle = s < k ? x.c : 'rgba(255,255,255,.05)'; g.globalAlpha = s < k ? .35 + .65 * (s + 1) / k : 1; g.fillRect(x0 + bw * .18, h - 18 - (s + 1) * sh, bw * .64, sh - 1.5); } g.globalAlpha = 1;
      g.fillStyle = x.c; g.fillText(x.l, x0 + bw / 2, h - 5); }); g.textAlign = 'left'; }); return el; };
// histograma colorido (confiança, transcript, score ladder)
W.hist = (el, o = {}) => { const c = mkc(el), n = o.n || 40, v = Array.from({ length: n }, (_, i) => o.shape ? o.shape(i / n) : R());
  onTick(() => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); for (let i = 0; i < n; i++) { v[i] = Math.max(.03, Math.min(1, v[i] + G() * .04)); const bw = w / n, x = i * bw, bh = v[i] * (h - 4);
    g.fillStyle = o.color ? o.color(i / n, v[i]) : css('--acc'); if (o.horiz) g.fillRect(0, i * (h / n), v[i] * w, h / n - 1); else g.fillRect(x + .5, h - bh, bw - 1.5, bh); } }); return el; };
// candles + ladder
W.candles = (el, o = {}) => { const c = mkc(el), n = o.n || 70, d = []; let p = o.p || 100; for (let i = 0; i < n; i++) { const op = p; p += G() * 1.2 + .05; d.push([op, p, Math.max(op, p) + R(), Math.min(op, p) - R()]); }
  onTick(() => { if (R() < .3) { const op = d[n - 1][1]; const cl = op + G() * 1.2 + .05; d.push([op, cl, Math.max(op, cl) + R(), Math.min(op, cl) - R()]); d.shift(); } else { const L = d[n - 1]; L[1] += G() * .3; L[2] = Math.max(L[2], L[1]); L[3] = Math.min(L[3], L[1]); }
    const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const lw = o.ladder ? 58 : 0, mn = Math.min(...d.map(x => x[3])), mx = Math.max(...d.map(x => x[2])), Y = y => 6 + (mx - y) / (mx - mn) * (h - 14), cw = (w - lw - 8) / n;
    g.strokeStyle = 'rgba(255,255,255,.04)'; for (let i = 1; i < 5; i++) { g.beginPath(); g.moveTo(0, h * i / 5); g.lineTo(w - lw, h * i / 5); g.stroke(); }
    d.forEach(([op, cl, hi, lo], i) => { const up = cl >= op, x = 4 + i * cw; g.strokeStyle = g.fillStyle = up ? (o.up || css('--up')) : (o.dn || css('--dn')); g.beginPath(); g.moveTo(x + cw / 2, Y(hi)); g.lineTo(x + cw / 2, Y(lo)); g.stroke(); g.fillRect(x + 1, Y(Math.max(op, cl)), Math.max(1, cw - 2), Math.max(1, Math.abs(Y(op) - Y(cl)))); });
    const ly = Y(d[n - 1][1]); g.setLineDash([3, 3]); g.strokeStyle = '#fff6'; g.beginPath(); g.moveTo(0, ly); g.lineTo(w - lw, ly); g.stroke(); g.setLineDash([]); g.fillStyle = '#fff'; g.fillRect(w - lw - 44, ly - 7, 42, 13); g.fillStyle = '#000'; g.font = '700 9px JetBrains Mono'; g.fillText(d[n - 1][1].toFixed(2), w - lw - 41, ly + 3);
    if (lw) { g.font = '8.5px JetBrains Mono'; for (let i = 0; i < 18; i++) { const y = 4 + i * (h - 8) / 18, ask = i < 9, sz = R() * 40; g.fillStyle = ask ? rgba('#ff5d5d', .55) : rgba('#5aa9ff', .55); g.fillRect(w - lw + 26, y, sz * .7, (h - 8) / 18 - 2); g.fillStyle = ask ? '#ff8a8a' : '#8cc4ff'; g.fillText((d[n - 1][1] + (9 - i) * .07).toFixed(2), w - lw, y + 7); } } }); return el; };
// heatmap rolante
W.heat = (el, o = {}) => { const c = mkc(el), rows = o.rows || 7, cols = o.cols || 34, pal = o.pal || ORD7.map(t => TYPES[t].c), m = Array.from({ length: cols }, () => Array.from({ length: rows }, () => R() < (o.dens || .25) ? R() : 0));
  sim.on(ev => { if (ev.note) m[cols - 1][ORD7.indexOf(ev.note.t) % rows] = 1; }); let k = 0;
  onTick(() => { if (++k % 6 === 0) { m.shift(); m.push(Array.from({ length: rows }, () => R() < (o.dens || .25) * .6 ? R() : 0)); } const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const cw = w / cols, ch = h / rows;
    m.forEach((col, x) => col.forEach((v, y) => { g.fillStyle = v ? pal[y % pal.length] : 'rgba(255,255,255,.035)'; g.globalAlpha = v ? .2 + v * .8 : 1; g.fillRect(x * cw + .5, y * ch + .5, cw - 1.5, ch - 1.5); })); g.globalAlpha = 1; }); return el; };
// fita de acessos
W.tape = (el, o = {}) => { el.innerHTML = `<table class="t"><thead><tr><th>HORA</th><th>AGENTE</th><th>AÇÃO</th><th>NOTA</th><th>TIPO</th><th style="text-align:right">${o.last || 'SCORE'}</th></tr></thead><tbody></tbody></table>`; const tb = el.querySelector('tbody');
  sim.on(ev => { if (ev.kind === 'answer') return; const [a, ac] = ACT[ev.kind], n = ev.note; const tr = document.createElement('tr'); tr.className = 'nw';
    tr.innerHTML = `<td style="color:var(--mu)">${ts()}</td><td style="color:${ev.ag.c}">${esc(ev.ag.n)}</td><td><span class="badge" style="color:${ac}">${a}</span></td><td>${n ? nn(n) : `"${esc(ev.q.q.slice(0, 26))}…"`}</td><td style="color:${n ? TYPES[n.t].c : '#888'}">${n ? n.t : ''}</td><td style="text-align:right;color:var(--up)">${ev.score || ''}</td>`;
    tb.prepend(tr); while (tb.children.length > (o.max || 12)) tb.lastChild.remove(); }); return el; };
// trace do agente
W.trace = (el, o = {}) => { el.innerHTML = `<div class="log"></div>`; const L = el.firstChild; const add = h => { const d = document.createElement('div'); d.innerHTML = `<span class="tm">${ts().slice(3)}</span> ${h}`; L.appendChild(d); while (L.children.length > (o.max || 14)) L.firstChild.remove(); };
  sim.on(ev => { if (ev.kind === 'ask') add(`<span style="color:#a78bfa">?</span> vault.search "${esc(ev.q.q)}"`); else if (ev.kind === 'answer') add(`<span style="color:var(--up)">→</span> resposta: ${esc(ev.q.a)}`); else add(`<span style="color:${ev.ag.c}">✓</span> ${ACT[ev.kind][0].toLowerCase()} <span style="color:${TYPES[ev.note.t].c}">${esc(ev.note.path || `${TYPES[ev.note.t].l}/${ev.note.n}.md`)}</span>${o.reason ? ` <span style="color:var(--mu)">· ${pick(['score alto', 'regra vigente', 'citado na FAQ', 'revisar-em ok', 'mesmo ramo'])}</span>` : ''}`); }); return el; };
// ranking de notas
W.rank = (el, o = {}) => { el.classList.add('pad'); const cnt = new Map(); const draw = () => { const top = [...cnt.entries()].sort((a, b) => b[1] - a[1]).slice(0, o.n || 8), m = top[0]?.[1] || 1;
  el.innerHTML = top.map(([n, v], i) => `<div class="rk"><span style="color:var(--mu)">${i + 1}</span><span style="color:${TYPES[n.t].c}">${nn(n)}</span><div class="bar"><i style="width:${v / m * 100}%;background:${TYPES[n.t].c}"></i></div><span>${v}</span><span class="badge" style="color:${i < 3 ? 'var(--up)' : 'var(--mu)'}">${i < 3 ? 'LENDO' : 'idle'}</span></div>`).join(''); };
  sim.on(ev => { if (ev.note) { cnt.set(ev.note, (cnt.get(ev.note) || 0) + 1); draw(); } }); return el; };
// pergunte às notas
W.ask = (el) => { el.classList.add('pad'); el.innerHTML = `<div style="border:1px solid var(--bd2);padding:4px 7px;min-height:22px" class="q">—</div><div class="rr" style="margin-top:4px"></div>`; const q = el.querySelector('.q'), rr = el.querySelector('.rr');
  sim.on(ev => { if (ev.kind === 'ask') { q.innerHTML = `› ${esc(ev.q.q)} <span class="cur"></span>`; rr.innerHTML = ''; } if (ev.rank !== undefined) { const n = ev.note, d = document.createElement('div'); d.className = 'rk'; d.style.gridTemplateColumns = '14px 1fr 70px 34px'; d.innerHTML = `<span style="color:var(--mu)">${ev.rank + 1}</span><span style="color:${TYPES[n.t].c}">${nn(n)}</span><div class="bar"><i style="width:0;background:${TYPES[n.t].c}"></i></div><span>${ev.score}</span>`; rr.appendChild(d); setTimeout(() => d.querySelector('i').style.width = ev.score * 100 + '%', 30); } }); return el; };
// oscilador com preenchimento verde/vermelho
W.osc = (el, o = {}) => { const c = mkc(el); onSlow(t => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const m = h / 2, Y = x => m + (Math.sin(x / 40 + t * .8) * .55 + Math.sin(x / 13 + t * 1.7) * .25) * h * .4;
  g.strokeStyle = 'rgba(255,255,255,.12)'; g.beginPath(); g.moveTo(0, m); g.lineTo(w, m); g.stroke(); for (let x = 0; x < w; x += 2) { const y = Y(x); g.fillStyle = y < m ? rgba(o.up || '#3ee0a1', .45) : rgba(o.dn || '#ff5d5d', .45); g.fillRect(x, Math.min(y, m), 2, Math.abs(y - m)); }
  g.beginPath(); for (let x = 0; x < w; x += 2) x ? g.lineTo(x, Y(x)) : g.moveTo(x, Y(x)); g.strokeStyle = o.line || '#f5b84a'; g.lineWidth = 1.4; g.stroke(); }); return el; };
// coxcomb arco-íris
W.coxcomb = (el, o = {}) => { const c = mkc(el), n = o.n || 28, v = Array.from({ length: n }, () => .3 + R() * .7); let hi = 0;
  onSlow(t => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const cx = o.cx ? o.cx * w : w / 2, cy = h / 2, R0 = Math.min(w, h) * .14, R1 = Math.min(w, h) * .46; hi = Math.floor(t * 2) % n;
    for (let i = 0; i < n; i++) { const a0 = i / n * 6.283 - 1.57, a1 = a0 + 6.283 / n * .9, r = R0 + v[i] * (R1 - R0); g.beginPath(); g.arc(cx, cy, r, a0, a1); g.arc(cx, cy, R0, a1, a0, true); g.closePath(); g.fillStyle = o.mono ? (i === hi ? '#fff' : rgba(o.mono, .35 + v[i] * .5)) : `hsla(${i / n * 360},85%,${i === hi ? 72 : 58}%,${i === hi ? 1 : .85})`; g.fill(); }
    g.fillStyle = '#0b0e11'; g.beginPath(); g.arc(cx, cy, R0 - 2, 0, 7); g.fill(); g.fillStyle = '#fff'; g.font = '800 11px JetBrains Mono'; g.textAlign = 'center'; g.fillText(o.center || sim.n + 400, cx, cy + 4); g.textAlign = 'left'; }); return el; };
// stream (área empilhada fluindo)
W.stream = (el, o = {}) => { const c = mkc(el), k = o.k || 6, pal = o.pal || ['#a78bfa', '#5aa9ff', '#3ee0a1', '#facc15', '#ff7a45', '#f472b6'];
  onSlow(t => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const N = 60, base = new Array(N + 1).fill(0), lay = [];
    for (let j = 0; j < k; j++) { const L = []; for (let i = 0; i <= N; i++) L.push(.4 + .6 * Math.abs(Math.sin(i / (6 + j) + t * (.6 + j * .13) + j))); lay.push(L); } const tot = []; for (let i = 0; i <= N; i++) tot.push(lay.reduce((s, L) => s + L[i], 0));
    lay.forEach((L, j) => { g.beginPath(); for (let i = 0; i <= N; i++) { const x = i / N * w, y0 = h - base[i] / tot[i] * (h - 4) * .95; i ? g.lineTo(x, y0) : g.moveTo(x, y0); } const top = []; for (let i = N; i >= 0; i--) { base[i] += L[i]; top.push([i / N * w, h - base[i] / tot[i] * (h - 4) * .95]); } top.forEach(([x, y]) => g.lineTo(x, y)); g.closePath(); g.fillStyle = rgba(pal[j % pal.length], .75); g.fill(); }); }); return el; };
// sliders antes→depois
W.sliders = (el, rows) => { el.classList.add('pad'); el.innerHTML = rows.map(([l, a, b, c]) => `<div style="display:grid;grid-template-columns:110px 1fr 46px;gap:6px;align-items:center;line-height:1.9"><span style="color:var(--mu)">${l}</span><div style="position:relative;height:2px;background:rgba(255,255,255,.12)"><span style="position:absolute;left:${a}%;top:-3px;width:7px;height:7px;border-radius:50%;background:#666"></span><span class="sl" style="position:absolute;left:${b}%;top:-4px;width:9px;height:9px;border-radius:50%;background:${c || 'var(--up)'};box-shadow:0 0 8px ${c || 'var(--up)'}"></span></div><span style="color:${c || 'var(--up)'};text-align:right">${b > a ? '+' : ''}${(b - a).toFixed(1)}%</span></div>`).join(''); onTick(() => el.querySelectorAll('.sl').forEach(s => s.style.transform = `translateX(${G() * 1.5}px)`)); return el; };
// pareto
W.pareto = (el, o = {}) => { const c = mkc(el), n = o.n || 10, v = Array.from({ length: n }, (_, i) => 1 / (i + 1.2) + R() * .1); let hi = 0;
  onTick(() => { if (R() < .1) hi = Math.floor(R() * n); const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const tot = v.reduce((a, b) => a + b), bw = (w - 10) / n; let acc = 0; g.beginPath();
    v.forEach((x, i) => { const bh = x / v[0] * (h - 14); g.fillStyle = i === hi ? (o.hc || '#ff3d8b') : rgba(o.c || '#a78bfa', .55); g.fillRect(6 + i * bw, h - bh, bw - 3, bh); acc += x; const y = h - acc / tot * (h - 8); i ? g.lineTo(6 + i * bw + bw / 2, y) : g.moveTo(6 + bw / 2, y); });
    g.strokeStyle = '#fff'; g.lineWidth = 1.2; g.stroke(); }); return el; };
// curva de sino
W.bell = (el, o = {}) => { const c = mkc(el); onSlow(t => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const mu = .5 + Math.sin(t * .4) * .06; g.beginPath(); for (let x = 0; x <= w; x += 2) { const u = (x / w - mu) / .14, y = h - 6 - Math.exp(-u * u / 2) * (h - 14); x ? g.lineTo(x, y) : g.moveTo(x, y); }
  const gr = g.createLinearGradient(0, 0, w, 0); gr.addColorStop(0, o.a || '#3ee0a1'); gr.addColorStop(1, o.b || '#ff5d5d'); g.strokeStyle = gr; g.lineWidth = 1.8; g.stroke(); g.lineTo(w, h); g.lineTo(0, h); g.fillStyle = rgba(o.a || '#3ee0a1', .12); g.fill();
  g.strokeStyle = '#fff8'; g.setLineDash([2, 3]); g.beginPath(); g.moveTo(mu * w, 4); g.lineTo(mu * w, h); g.stroke(); g.setLineDash([]); }); return el; };
// medidor circular
W.gauge = (el, o = {}) => { const c = mkc(el), ph = R() * 6.283, sp = .3 + R() * .5; onSlow(t => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const r = Math.min(w, h) * .36, cx = o.cx ? o.cx * w : w / 2, cy = h / 2, v = o.v ? o.v(t) : .5 + Math.sin(t * sp + ph) * .35;
  g.lineWidth = 5; g.strokeStyle = 'rgba(255,255,255,.08)'; g.beginPath(); g.arc(cx, cy, r, 0, 6.283); g.stroke(); g.strokeStyle = o.c || css('--acc'); g.beginPath(); g.arc(cx, cy, r, -1.57, -1.57 + v * 6.283); g.stroke();
  g.fillStyle = '#fff'; g.font = '800 12px JetBrains Mono'; g.textAlign = 'center'; g.fillText(o.text ? o.text(v) : 'x' + (1 + v * 2).toFixed(1), cx, cy + 4); g.textAlign = 'left'; }); return el; };
// matriz de pontos
W.matrix = (el, o = {}) => { const c = mkc(el), rows = o.rows || 8, cols = o.cols || 16, m = Array.from({ length: rows * cols }, () => R());
  onTick(() => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); const cw = w / cols, ch = h / rows; m.forEach((v, i) => { m[i] = Math.max(0, Math.min(1, v + G() * .12)); const x = i % cols, y = Math.floor(i / cols); g.fillStyle = m[i] > .55 ? (o.c || css('--acc')) : 'rgba(255,255,255,.08)'; g.globalAlpha = .3 + m[i] * .7; g.fillRect(x * cw + 1, y * ch + 1, cw - 2.5, ch - 2.5); }); g.globalAlpha = 1; }); return el; };
// leque monte carlo pequeno
W.fan = (el, o = {}) => { const c = mkc(el); let seed = 0; onTick(() => { const f = fitc(c); if (!f) return; const [g, w, h] = f; g.clearRect(0, 0, w, h); seed++; g.globalCompositeOperation = 'lighter';
  for (let k = 0; k < (o.n || 60); k++) { let y = h * .6; g.beginPath(); g.moveTo(w * .25, y); for (let x = w * .25; x < w; x += 4) { y += Math.sin(k * 12.9 + x * .07 + seed * .05) * 2 + (k / 60 - .5) * 1.4; g.lineTo(x, y); } g.strokeStyle = rgba(k % 2 ? (o.a || '#ff5d8f') : (o.b || '#f5b84a'), .14); g.stroke(); }
  g.globalCompositeOperation = 'source-over'; g.strokeStyle = '#fff'; g.lineWidth = 1.3; g.beginPath(); let y = h * .7; g.moveTo(0, y); for (let x = 0; x < w * .25; x += 3) { y += G() * 1.5 - .3; g.lineTo(x, y); } g.stroke(); g.lineWidth = 1; }); return el; };
// grade de chips coloridos (fila de tarefas)
W.chips = (el, items) => { el.classList.add('pad'); el.style.display = 'flex'; el.style.flexWrap = 'wrap'; el.style.gap = '3px'; el.style.alignContent = 'flex-start'; el.innerHTML = items.map(([t, c]) => `<span class="chip" style="background:${rgba(c, .25)};border-color:${c};color:#fff">${t}</span>`).join(''); onTick(() => { if (R() < .3) { const ch = el.children[Math.floor(R() * el.children.length)]; ch.style.background = ch.style.borderColor; setTimeout(() => ch.style.background = rgba(rgbToHex(ch.style.borderColor), .25), 400); } }); return el; };
const rgbToHex = s => { const m = s.match(/\d+/g); return m ? '#' + m.slice(0, 3).map(x => (+x).toString(16).padStart(2, '0')).join('') : '#888888'; };
// tags flutuantes sobre um canvas central
export function ftag(el, x, y, a, b, c, ms = 2600) { const d = document.createElement('div'); d.className = 'ftag'; d.style.setProperty('--c', c); d.style.left = x + 'px'; d.style.top = y + 'px'; d.innerHTML = `<div class="a">${a}</div>${b}`; el.appendChild(d); setTimeout(() => d.style.opacity = 0, ms - 500); setTimeout(() => d.remove(), ms); return d; }
// animação canvas 2D genérica (com rastro opcional)
W.anim = (el, draw, o = {}) => { const c = mkc(el); let first = true; const big = o.fast ?? (el.clientWidth * el.clientHeight > 150000); (big ? onFrame : onSlow)((t, dt) => { const f = fitc(c); if (!f) return; const [g, w, h] = f; if (o.trail) { g.globalCompositeOperation = 'source-over'; g.fillStyle = o.trail; g.fillRect(0, 0, w, h); } else g.clearRect(0, 0, w, h); draw(g, w, h, t, dt, first); first = false; }); return c; };
// cena three.js num painel
W.three = (el, build, o = {}) => { if (QP.has('no3d')) return {}; const c = mkc(el); const r = new THREE.WebGLRenderer({ canvas: c, antialias: false, alpha: true, powerPreference: "high-performance" }); r.setPixelRatio(DPR * (o.res ?? .8)); const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(o.fov || 40, 1, .05, 200), root = new THREE.Group(); scene.add(root);
  const S = { scene, cam, root, r, el }; const up = build(S) || (() => { }); let W0 = 0, H0 = 0;
  onFrame((t, dt) => { const w = el.clientWidth, h = el.clientHeight; if (w !== W0 || h !== H0) { W0 = w; H0 = h; r.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); UNI.uPix.value = DPR * h / 900; S.w = w; S.h = h; } up(t, dt); r.render(scene, cam); }); return S; };
// projeta Vector3 (mundo) para pixels do painel
export function proj(S, v) { const p = v.clone().project(S.cam); return [(p.x * .5 + .5) * S.w, (-p.y * .5 + .5) * S.h, p.z]; }

// atalhos de apresentação: setas/espaço/F vão para o deck (página pai)
addEventListener('keydown', e => { if (['ArrowLeft', 'ArrowRight', ' ', 'f', 'F', 'a', 'A'].includes(e.key) && parent !== window) { parent.postMessage({ deckKey: e.key }, '*'); e.preventDefault(); } });
