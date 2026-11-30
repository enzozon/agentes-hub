// Ref: IMG_0003 "Trading Desk · 12 agents orchestrator" · vídeo 1:49–1:55 → 12 agentes coordenados pela IA + hemisfério de score.
import { esc, page, W, sim, onTick, onSlow, TYPES, ORD7, notes, R, G, rgba, svg, invader, nn, ts, ACT } from '../kit.js';
const O = '#ff7a45';
const AG = [['TREND SCOUT', 'search', '#ff7a45', 'acha regra +1.2% 48h'], ['FUNDING WATCH', 'chart', '#5aa9ff', 'fontes novas · +0.8%'], ['LIQ MAPPER', 'map', '#f472b6', '1.208 notas lidas'], ['WHALE WATCH', 'eye', '#a78bfa', '4 seguradoras · auto'], ['VOLUME FLOW', 'flow', '#5aa9ff', 'perguntas/h · 2.6x'], ['RISK GATE', 'shield', '#ff5d5d', 'lgpd 0 · PASS'], ['NEWS FILTER', 'inbox', '#f472b6', '4 manuais · calmo'], ['COIN PICKER', 'tag', '#facc15', 'escolhe nota · 0.94'], ['SIZER', 'scale', '#a78bfa', 'peso · 20x'], ['EXECUTOR', 'send', '#3ee0a1', 'publica · post-only'], ['TP MANAGER', 'check', '#facc15', 'revisar-em +90d'], ['STOP GUARD', 'lock', '#ff7a45', 'restrito · trava']];
const B = page({
  vars: { '--acc': O, '--bg': '#100806', '--pn': '#170c09', '--bd': '#33180f', '--bd2': '#4a2417', '--mu': '#9a7a6e', '--tx': '#f3e3da' },
  logo: 'invader', logoColor: O, title: 'SCHMID <span style="color:' + O + '">Knowledge</span> Desk', sub: '48h · nov 26 → nov 28 · Conhecimento · respostas', tags: [['12 AGENTES', O], ['12/12 ONLINE', '#3ee0a1']],
  kpis: [{ l: 'respostas', v: () => `<span style="font-size:28px">${(150 + sim.n * .9).toFixed(2)}</span>`, w: () => `1.${(sim.n % 9)}x de 150 · ${Math.floor(sim.n / 8)} perguntas` }],
  cols: '1fr 1fr 1fr 1fr 1fr', rows: '400px 170px 250px', areas: '"o o o o o" "c1 c2 c3 c4 c5" "d h h h h"',
  panels: { o: { t: '12 AGENTES · CLAUDE · ORQUESTRADOR', sb: '', r: '● 12/12 online', rc: '#3ee0a1', c: O }, d: { t: 'DOM · LADDER', sb: '', r: () => '', c: O }, h: { t: 'SELEÇÃO DE NOTA · HEMISFÉRIO DE SCORE', sb: '', r: '15 notas pontuadas', c: O },
    c1: { t: '', c: O }, c2: { t: '', c: O }, c3: { t: '', c: O }, c4: { t: '', c: O }, c5: { t: '', c: O } },
});
// cartões dos agentes
const st = B.o; st.style.background = 'radial-gradient(ellipse at 50% 50%,#2a120a,#120806 70%)'; const cards = [];
AG.forEach(([n, ic, c, s], i) => { const d = document.createElement('div'); d.className = 'ov'; d.style.cssText = `left:0;top:0;width:150px;border:1px solid ${rgba(c, .5)};background:rgba(18,8,6,.92);padding:4px 7px;transition:box-shadow .3s,border-color .3s,transform .3s`; d.innerHTML = `<div style="display:flex;gap:6px;align-items:center"><span style="width:20px;height:20px;display:grid;place-items:center;background:${rgba(c, .2)};border:1px solid ${c}">${svg(ic, c, 12)}</span><b style="color:${c};font-size:9.5px">${n}</b></div><div class="s" style="color:var(--mu);font-size:9px;margin-top:2px">${s}</div>`; st.appendChild(d); cards.push({ d, c, on: 0, i }); });
const core = document.createElement('div'); core.className = 'ov'; core.style.cssText = 'left:0;top:0;width:90px;height:90px;display:grid;place-items:center'; core.appendChild(invader(O, 5)); st.appendChild(core);
const cl = document.createElement('div'); cl.className = 'ov'; cl.style.cssText = 'left:0;top:0;text-align:center;width:200px;font-weight:800'; st.appendChild(cl); cl.innerHTML = `CLAUDE · <span style="color:var(--mu)">ouvindo</span>`;
W.anim(st, (g, w, h, t, dt) => { const cx = w / 2, cy = h / 2 + 4, rx = w * .4, ry = h * .38;
  [70, 52, 36].forEach((r, k) => { g.strokeStyle = rgba(O, .2 + k * .12); g.lineWidth = 1.2; g.beginPath(); g.arc(cx, cy, r + Math.sin(t * 2 + k) * 2, 0, 6.283); g.stroke(); });
  g.strokeStyle = rgba(O, .5); g.setLineDash([3, 5]); g.beginPath(); g.arc(cx, cy, 86, t * .6, t * .6 + 4); g.stroke(); g.setLineDash([]);
  cards.forEach(k => { const a = k.i / 12 * 6.283 - 1.3, x = cx + Math.cos(a) * rx, y = cy + Math.sin(a) * ry; k.x = x; k.y = y; k.on = Math.max(0, k.on - dt * .5);
    g.strokeStyle = rgba(k.c, .18 + k.on * .8); g.lineWidth = 1 + k.on * 2; g.beginPath(); g.moveTo(cx, cy); g.lineTo(x, y); g.stroke();
    if (k.on > .05) { const f = (t * 1.4) % 1; const px = cx + (x - cx) * f, py = cy + (y - cy) * f; const gr = g.createRadialGradient(px, py, 0, px, py, 8); gr.addColorStop(0, k.c); gr.addColorStop(1, rgba(k.c, 0)); g.fillStyle = gr; g.fillRect(px - 8, py - 8, 16, 16); }
    const key = `${x | 0},${y | 0},${k.on > .05}`; if (k.key !== key) { k.key = key; k.d.style.transform = `translate(${x - 75}px,${y - 18}px)`; k.d.style.boxShadow = k.on > .05 ? `0 0 22px -2px ${k.c}` : ''; k.d.style.borderColor = k.on > .05 ? k.c : rgba(k.c, .5); } });
  if (core.dataset.k !== `${cx}`) { core.dataset.k = `${cx}`; core.style.transform = `translate(${cx - 45}px,${cy - 45}px)`; cl.style.transform = `translate(${cx - 100}px,${cy + 46}px)`; } }, { fast: true });
const fire = (i, msg) => { const k = cards[i]; k.on = 1; k.d.querySelector('.s').innerHTML = `<span style="color:#fff">${msg}</span>`; setTimeout(() => k.d.querySelector('.s').textContent = AG[i][3], 2600); };
// notas em foco (mini candles)
const FO = ['porto', 'allianz', 'tokio-marine', 'hdi', 'yelum']; let foc = 0;
FO.forEach((n, i) => { const el = B['c' + (i + 1)]; el.parentElement.querySelector('.ph').innerHTML = `<b>${svg('building', '#f5b84a', 11)} ${n}</b><span class="r" style="color:#3ee0a1">+${(R() * 2).toFixed(1)}%</span>`; W.candles(el, { n: 26, p: 50 + i * 10 }); });
onTick(() => { if (R() < .08) { foc = Math.floor(R() * 5); FO.forEach((_, i) => { const p = B['c' + (i + 1) + 'Panel']; p.style.borderColor = i === foc ? O : ''; p.style.boxShadow = i === foc ? `0 0 16px -4px ${O}` : ''; }); } });
// ladder
B.d.innerHTML = `<div class="log" id="ld" style="font-size:9.5px"></div>`; const ld = document.getElementById('ld'); onTick(() => { if (R() < .5) return; ld.innerHTML = Array.from({ length: 16 }, (_, i) => { const ask = i < 8, v = R(); return `<div style="display:grid;grid-template-columns:40px 1fr 30px;gap:4px;align-items:center"><span style="color:${ask ? '#ff8a8a' : '#8cc4ff'}">${(1.59 + (8 - i) * .001).toFixed(3)}</span><div style="height:8px;background:${ask ? '#c0392b' : '#2563eb'};width:${v * 100}%;justify-self:${ask ? 'end' : 'start'}"></div><span style="color:var(--mu)">${(v * 60) | 0}</span></div>`; }).join(''); });
// hemisfério
const pts = []; const pick = document.createElement('div'); pick.className = 'ov'; pick.style.cssText = 'left:8px;right:8px;bottom:6px;display:flex;gap:6px;align-items:center'; B.h.appendChild(pick);
W.anim(B.h, (g, w, h, t) => { const cx = w / 2, cy = h - 34, R0 = Math.min(w * .42, h - 46);
  g.strokeStyle = rgba(O, .25); g.lineWidth = 1; [.25, .5, .75, 1].forEach(k => { g.beginPath(); g.arc(cx, cy, R0 * k, Math.PI, 0); g.stroke(); }); for (let i = 0; i <= 12; i++) { const a = Math.PI + i / 12 * Math.PI; g.beginPath(); g.moveTo(cx, cy); g.lineTo(cx + Math.cos(a) * R0, cy + Math.sin(a) * R0); g.stroke(); }
  const wa = Math.PI + ((Math.sin(t * .7) * .5 + .5) * (Math.PI - .4)); g.fillStyle = rgba(O, .28); g.beginPath(); g.moveTo(cx, cy); g.arc(cx, cy, R0, wa, wa + .4); g.closePath(); g.fill();
  g.font = '700 9px JetBrains Mono'; pts.forEach(p => { const x = cx + Math.cos(p.a) * R0 * (1 - p.s * .9), y = cy + Math.sin(p.a) * R0 * (1 - p.s * .9); p.x = x; p.y = y; g.fillStyle = p.best ? O : TYPES[p.n.t].c; g.beginPath(); g.arc(x, y, p.best ? 6 : 4, 0, 6.283); g.fill(); g.fillStyle = '#f3e3da'; g.fillText(`${p.n.n} ${p.s.toFixed(2)}`, x + 8, y + 3); });
  const b = pts.find(p => p.best); if (b) { g.strokeStyle = O; g.lineWidth = 2; g.beginPath(); g.moveTo(cx, cy); g.lineTo(b.x, b.y); g.stroke(); g.lineWidth = 1; }
  g.fillStyle = O; g.beginPath(); g.arc(cx, cy, 5, 0, 6.283); g.fill(); }, { fast: false });
sim.on(ev => {
  const map = { read: 7, create: 6, publish: 9, ask: 0, answer: 10 }; const i = map[ev.kind] ?? 0; fire(i, ev.note ? esc(ev.note.n) : ev.kind === 'ask' ? 'buscando…' : 'respondeu'); if (ev.kind === 'publish') fire(5, '0 bloqueios · PASS'); if (ev.kind === 'read' && R() < .4) fire(Math.floor(R() * 12), 'conferindo');
  cl.innerHTML = `CLAUDE · <span style="color:var(--mu)">${ev.kind === 'ask' ? 'buscando regra' : ev.note ? 'leu ' + esc(ev.note.n) : 'respondendo'}</span>`;
  if (ev.kind === 'ask') { pts.length = 0; pick.innerHTML = `<span class="badge" style="color:var(--mu)">VARRENDO</span><span style="color:var(--mu)">${esc(ev.q.q.slice(0, 60))}…</span>`; }
  if (ev.rank !== undefined) { pts.forEach(p => p.best = false); pts.push({ n: ev.note, s: +ev.score, a: Math.PI + (.1 + R() * .8) * Math.PI }); pts.sort((a, b) => b.s - a.s)[0].best = true; }
  if (ev.kind === 'answer' && pts.length) { const b = pts[0]; pick.innerHTML = `<span class="badge f" style="color:${O}"><span>ESCOLHA</span></span><b>${nn(b.n)}</b><span>score ${b.s.toFixed(2)}</span><span style="margin-left:auto;color:var(--mu)">${pts.slice(1, 4).map(p => esc(p.n.n) + ' ' + p.s.toFixed(2)).join(' · ')}</span>`; }
});
