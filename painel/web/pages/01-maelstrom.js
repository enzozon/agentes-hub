// Ref: IMG_9980 "Maelstrom desk" · vídeo 0:01–0:08 → Desk de conhecimento da Schmid.
import { esc, page, W, sim, onFrame, onTick, TYPES, ORD7, notes, ICONS, R, G, rgba, ftag, invader, ACT, svg } from '../kit.js';
const B = page({
  vars: { '--acc': '#ff7a45', '--bg': '#060a0c', '--pn': '#0a1013', '--bd': '#162127' },
  title: 'SCHMID <em>✱</em> // MAELSTROM DESK', sub: 'fluxo de leitura · 7 tipos de nota · ida e volta · somente dado institucional',
  tags: [['AGENTES · ON', '#3ee0a1', 1], ['CONHECIMENTO', '#ff7a45'], ['DEV', '#5aa9ff'], ['COMERCIAL', '#f5b84a']],
  kpis: [{ l: 'acerto da busca', v: () => (71 + Math.sin(Date.now() / 4e3)).toFixed(1) + '%', c: '#3ee0a1', w: `${sim.n} / ${sim.n + 64}` }, { l: 'leituras', v: () => sim.n, w: 'rolling 60s' }, { l: 'notas', v: notes.length, w: 'na base' }],
  ticker: true, cols: '1fr 1.15fr 1fr', rows: '158px 500px 230px 200px', areas: '"a b c" "d d d" "e e f" "g h i"',
  panels: {
    a: { no: '01', t: 'BASE', sb: 'schmid-conhecimento', r: '<span class="dot"></span> LIVE', c: '#ff7a45' },
    b: { no: '02', t: 'CRESCIMENTO', sb: 'notas · sessão', r: '+14.2% mês', c: '#3ee0a1' },
    c: { no: '03', t: 'ENTRADA POR TIPO', sb: 'leituras / min', r: '1h', c: '#a78bfa' },
    d: { no: '04', t: 'MAELSTROM CORE', sb: '7 tipos · 1 núcleo · os fluxos curvam para a nota lida', r: '<span class="dot"></span> ROUTING', c: '#ff7a45' },
    e: { no: '05', t: 'ACCESS TAPE', sb: 'acessos · mais novos primeiro', r: '', c: '#5aa9ff' },
    f: { no: '06', t: 'AGENT TRACE', sb: 'claude · tools: vault.search vault.read', r: '<span class="dot"></span> THINKING', c: '#f5b84a' },
    g: { no: '07', t: 'LEITURAS / HORA', sb: 'candles 1h · fila', r: '+0.97%', c: '#3ee0a1' },
    h: { no: '08', t: 'NOTE RANK', sb: 'leituras por nota', r: 'LIVE SORT', c: '#3ee0a1' },
    i: { no: '09', t: 'ACCESS MAP', sb: 'tipo × segundo', r: '', c: '#f472b6' },
  },
  foot: '<span>schmid · maelstrom desk · protótipo com dados fictícios</span><span>tipos 7/7 · fluxos 2.600 · núcleo 1</span>',
});
W.big(B.a, { l: 'notas na base', c: '#ff7a45', sub: '+18 hoje · 9 seguradoras · 5 ramos', start: notes.length + 330, step: () => R() < .1 ? 1 : 0, row3: [['fontes raw/', '37'], ['vencidas', '4', '#f5b84a'], ['publicadas', '128', '#3ee0a1']] });
W.line(B.b, { c: '#3ee0a1', label: v => Math.round(v * 3) + ' ●' });
W.bars(B.c, { items: ORD7.map(t => ({ k: t, c: TYPES[t].c, l: TYPES[t].l.slice(0, 4).toUpperCase() })) });
W.tape(B.e); W.trace(B.f, { reason: true }); W.candles(B.g, { ladder: true, p: 120 }); W.rank(B.h); W.heat(B.i);

// ── núcleo: vórtice 2D com rastro + camada de nós ──
const el = B.d; el.style.background = '#05090b';
// partículas descem por 7 braços espirais fixos (um por tipo); o conjunto gira devagar
const N = 2300, P = [], arms = ORD7.map((t, i) => i / 7 * 6.283), boost = {};
const spawn = (p, t) => { p.t = t ?? ORD7[Math.floor(R() * 7)]; p.r = .95 + R() * .1; p.j = G() * .16; p.v = .07 + R() * .09; p.px = null; };
for (let i = 0; i < N; i++) { const p = {}; spawn(p); p.r = R() * .98 + .04; P.push(p); }
const byT = ORD7.map(t => P.filter(p => p.t === t));
const nodes = ORD7.map((t, i) => ({ t, a: i / 7 * 6.283 + .2, pulse: 0, n: notes.filter(x => x.t === t).length }));
let CX, CY, RX, RY, ROT = 0;
W.anim(el, (g, w, h, t, dt) => {
  CX = w / 2; CY = h / 2 + 6; RX = Math.min(w * .44, h * 1.05); RY = RX * .42; ROT += dt * .12; g.globalCompositeOperation = 'lighter';
  ORD7.forEach((tp, k) => { const c = TYPES[tp].c, bs = boost[tp] || 0; boost[tp] = Math.max(0, bs - dt * .6);
    for (const [lo, hi, a, lw] of [[.45, 1.1, .32, 1], [0, .45, .7, 1.6]]) { g.strokeStyle = rgba(c, Math.min(1, a + bs * .5)); g.lineWidth = lw; g.beginPath();
      for (const p of P) { if (p.t !== tp) continue; if (p.r >= lo && p.r < hi) { const an = arms[k] + ROT + 2.7 * (1 - p.r) + p.j * (0.4 + p.r), x = CX + Math.cos(an) * p.r * RX, y = CY + Math.sin(an) * p.r * RY; if (p.px !== null) { g.moveTo(x + (p.px - x) * 3.2, y + (p.py - y) * 3.2); g.lineTo(x, y); } p.nx = x; p.ny = y; } }
      g.stroke(); } });
  for (const p of P) { p.r -= p.v * dt * (.7 + 1.4 * (1 - p.r)); if (p.r < .035) spawn(p); else { p.px = p.nx; p.py = p.ny; } }
  g.globalCompositeOperation = 'source-over'; g.strokeStyle = 'rgba(255,255,255,.025)'; g.lineWidth = 1; [.35, .7, 1.02].forEach(k => { g.beginPath(); g.ellipse(CX, CY, RX * k, RY * k, 0, 0, 6.283); g.stroke(); });
  // nós em órbita (DOM, só transform)
  nodes.forEach(nd => { nd.a += dt * .04; nd.x = CX + Math.cos(nd.a) * RX * 1.08; nd.y = CY + Math.sin(nd.a) * RY * 1.12; nd.el.style.transform = `translate(${nd.x - 13}px,${nd.y - 13}px)`; });
  core.style.transform = `translate(${CX - 70}px,${CY - 70 + Math.sin(t * 3) * 1.5}px)`;
}, { trail: "rgba(5,9,11,.22)" });
// núcleo e nós como DOM leve (um único canvas animado por painel)
const core = document.createElement('div'); core.className = 'ov'; core.style.cssText = 'left:0;top:0;width:140px;height:140px;display:grid;place-items:center;background:radial-gradient(circle,rgba(255,122,69,.5),rgba(255,122,69,0) 65%)'; core.appendChild(invader('#ff7a45', 5)); el.appendChild(core);
const ST = document.createElement('style'); ST.textContent = `.onode{position:absolute;left:0;top:0;width:26px;height:26px;border-radius:50%;background:#071014;border:1.6px solid var(--c);display:grid;place-items:center;z-index:4;pointer-events:none}.onode b{position:absolute;top:29px;left:50%;transform:translateX(-50%);font-size:9px;color:var(--c);white-space:nowrap;text-align:center;line-height:1.2}.onode b i{font-style:normal;color:#6b7480;font-weight:400;display:block}.onode.p{animation:pz 1s ease-out}@keyframes pz{0%{box-shadow:0 0 0 0 var(--c)}100%{box-shadow:0 0 0 22px transparent}}`; document.head.appendChild(ST);
nodes.forEach(nd => { const d = document.createElement('div'); d.className = 'onode'; d.style.setProperty('--c', TYPES[nd.t].c); d.innerHTML = `${svg(TYPES[nd.t].i, TYPES[nd.t].c, 13)}<b>${TYPES[nd.t].l.toUpperCase()}<i>${nd.n} notas</i></b>`; el.appendChild(d); nd.el = d; });
// overlays fixos
el.insertAdjacentHTML('beforeend', `<div class="ov" style="left:8px;top:8px;border:1px solid var(--bd2);background:rgba(5,9,11,.85);padding:6px 8px;width:170px">
<div class="kv"><span>fluxos</span><span>2.600</span></div><div class="kv"><span>roteadas / s</span><span id="rps">0</span></div><div class="kv"><span>pressão do núcleo</span><span id="prs">1.9x</span></div><div class="kv"><span>leituras hoje</span><span id="lhj">0</span></div></div>
<div class="ov" style="left:8px;bottom:8px;display:flex;gap:4px">${['SINAL', 'TIPO', 'NÚCLEO', 'LEITURA'].map((x, i) => `<span class="badge ${i === 2 ? 'f' : ''}" style="color:${i === 2 ? '#ff7a45' : '#6b7480'}">${i === 2 ? `<span>${x}</span>` : x}</span>`).join('')}</div>
<div class="ov" style="right:8px;bottom:8px;color:var(--mu)">post-only · somente leitura · lgpd-guard on</div>`);
let reads = 0; const rps = []; onTick(() => { const now = performance.now(); while (rps.length && now - rps[0] > 5000) rps.shift(); document.getElementById('rps').textContent = (rps.length / 5).toFixed(1); });
sim.on(ev => { if (!ev.note) return; const nd = nodes.find(n => n.t === ev.note.t); if (!nd) return; nd.el.classList.remove('p'); void nd.el.offsetWidth; nd.el.classList.add('p'); reads++; rps.push(performance.now()); document.getElementById('lhj').textContent = reads; document.getElementById('prs').textContent = (1.6 + R() * .8).toFixed(1) + 'x';
  boost[nd.t] = 1;
  const [a, c] = ACT[ev.kind]; const right = nd.x > el.clientWidth / 2; ftag(el, right ? nd.x + 18 : nd.x - 190, nd.y - 30, `${a} · ${esc(ev.ag.n.toUpperCase())} · ${TYPES[ev.note.t].l.toUpperCase()}`, `<div style="display:flex;justify-content:space-between;gap:10px"><span>${svg(TYPES[ev.note.t].i, TYPES[ev.note.t].c, 10)} ${esc(ev.note.n)}.md</span><b>${ev.score || '+1'}</b></div>`, TYPES[ev.note.t].c); });
