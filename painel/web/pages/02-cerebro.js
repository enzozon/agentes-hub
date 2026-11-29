// Ref: IMG_9995 "Open Source / Free Stack" · vídeo 1:20–1:24 → Segundo Cérebro (demo para vendedores), cérebro 3D.
import { esc, page, W, sim, onFrame, onTick, fitc, TYPES, ORD7, notes, R, G, rgba, svg, THREE, LB, PB, ts } from '../kit.js';
var cur = 'Home.md';
const B = page({
  vars: { '--acc': '#ffffff', '--bg': '#000', '--pn': '#050505', '--pn2': '#0b0b0b', '--bd': '#222', '--bd2': '#3a3a3a', '--mu': '#7a7a7a', '--up': '#ffffff' },
  logo: '<div style="font:800 13px JetBrains Mono;letter-spacing:2px;padding:0 4px">SCHMID / SEGUNDO CÉREBRO</div>', title: '', sub: '',
  kpis: [{ l: 'cérebro', v: () => `${1 + (sim.n % 6)}/6`, w: 'vaults+agentes' }, { l: 'notas', v: '412', w: 'Conhecimento' }, { l: 'agora', v: () => cur, w: 'arquivo aberto' }, { l: 'custo', v: '$0', w: 'local' }, { l: 'host', v: 'local', w: 'notebook' }],
  cols: 'repeat(4,1fr)', rows: '640px 150px 150px', areas: '"m m m m" "a b c d" "e f g h"',
  panels: {
    m: { style: 'border:0;background:#000' },
    a: { t: 'NOTAS / 7 TIPOS', r: '412', c: '#fff' }, b: { t: 'ANTES / DEPOIS', r: '→ vault', c: '#fff' }, c: { t: 'PERGUNTAS / API', r: 'POST /api/ask', c: '#fff' }, d: { t: 'RESUMO / ÁUDIO', r: 'privado', c: '#fff' },
    e: { t: 'VAULT / ÁRVORE', r: 'git', c: '#fff' }, f: { t: 'BUSCA / UMA PESQUISA', r: '', c: '#fff' }, g: { t: 'AGENTES / CLAUDE CODE', r: 'memória', c: '#fff' }, h: { t: 'A ESTEIRA / PIPELINE', r: '', c: '#fff' },
  },
  foot: '<span>nenhum dado de segurado · tudo local · dados fictícios</span><span>skills + memória de longo prazo</span>',
});
cur = 'Home.md';
document.querySelector('.hdr').style.background = '#000';
// ── painéis de baixo ──
B.a.classList.add('pad'); B.a.innerHTML = ORD7.map(t => { const n = notes.filter(x => x.t === t).length; return `<div style="display:grid;grid-template-columns:90px 1fr 26px;gap:6px;align-items:center;line-height:1.55"><span>${TYPES[t].l.toLowerCase()}</span><div class="bar"><i style="width:${n / 16 * 100}%;background:#fff"></i></div><span style="text-align:right">${n}</span></div>`; }).join('');
B.b.classList.add('pad'); B.b.innerHTML = [['planilha de regras', 'Regras/'], ['e-mail da seguradora', 'raw/'], ['PDF no WhatsApp', 'raw/'], ['caderno do vendedor', 'FAQ/'], ['"pergunta pro Enzo"', 'agente']].map(([a, b]) => `<div class="kv"><span style="text-decoration:line-through;color:#666">${a}</span><span>→ ${b}</span></div>`).join('');
W.trace(B.c, { max: 6 });
W.anim(B.d, (g, w, h, t) => { g.strokeStyle = '#fff'; g.lineWidth = 1.2; [.3, .6].forEach((y0, k) => { g.beginPath(); for (let x = 0; x < w; x += 2) { const y = h * y0 + Math.sin(x / 9 + t * 4 + k) * Math.sin(x / 47 + t) * h * .13; x ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke(); }); g.fillStyle = '#7a7a7a'; g.font = '9px JetBrains Mono'; g.fillText('resumo diário · 03:12 · gerado pela IA', 4, h - 6); });
B.e.classList.add('pad'); B.e.innerHTML = `<div style="line-height:1.55">${['▾ Schmid-Conhecimento/', '  ▸ Seguradoras/ (9)', '  ▾ Regras/ (15)', '    ◆ franquia-reduzida.md', '    ◆ vistoria-previa-auto.md', '  ▸ Processos/ (10)', '  ▸ FAQ/ (8)', '▸ raw/ (fora do git)'].map(x => `<div style="white-space:pre">${x}</div>`).join('')}</div>`;
B.f.classList.add('pad'); B.f.innerHTML = `<div style="border:1px solid #fff;padding:3px 6px" id="sq">› <span class="cur"></span></div><div id="sr" style="margin-top:4px"></div>`;
W.trace(B.g, { max: 6 });
B.h.classList.add('pad'); B.h.innerHTML = [['CAPTURA', 'raw/ pendentes', 3], ['INGEST', 'notas hoje', 18], ['PUBLICAÇÃO', 'comercial', 128]].map(([a, b, c], i) => `<div style="border:1px solid ${i === 1 ? '#fff' : '#333'};padding:3px 7px;margin-bottom:4px;display:flex;justify-content:space-between"><span><b style="font-size:8px;color:#888">${a}</b><br>${b}</span><b style="font-size:14px" class="pc">${c}</b></div>`).join('');
onTick(() => { if (R() < .05) { const e = B.h.querySelectorAll('.pc')[Math.floor(R() * 3)]; e.textContent = +e.textContent + 1; } });

// ── palco principal ──
const st = B.m; st.style.overflow = 'hidden';
const CARD = [['porto.md', '---\ntype: seguradora\naudience: comercial\n---\n## For future agent'], ['franquia-reduzida.md', 'type: regra\nramo: auto\n[[franquia]]\nrevisar-em: +90d'], ['events.jsonl', '{"ag":"claude",\n "act":"leu",\n "path":"Regras/…"}'], ['index.md', '## Seguradoras (9)\n## Regras (15)\n## Processos (10)'], ['raw/', '▾ raw/\n  ▸ 2026/\n  ◆ manual-auto.pdf'], ['cotacao.md', '1. dados no CRM\n2. cotar no portal\n3. [[emissao]]'], ['quem-aceita-uber.md', 'Q: quem aceita\n   aplicativo?\nR: [[allianz]]'], ['glossario.md', 'franquia · prêmio\nIS · bônus'], ['_CLAUDE.md', 'type · audience\nLGPD: sem CPF'], ['Novidades.md', '- 11-28 porto\n- 11-27 faq nova'], ['MOC-auto.md', '# Index\n[[seguradoras]]\n- [ ] revisar 4'], ['allianz.md', 'type: seguradora\n[[auto-allianz]]'], ['tokio-marine.md', 'ramos: auto, vida\n[[blindado]]'], ['vistoria.md', 'type: processo\n3 passos\n[[vistoria-previa]]']];
const ICN = ['⌘', '∞', '#', '{ }', '⌘', '#'], TAGS = ['sqlite', 'mcp', 'self-hosted', 'local', '#regra', 'yaml', 'canvas', '.base', 'embed', 'backlinks', 'ai-first', '#faq', 'index', 'raw/', 'git', 'sync'];
let items = [], W0 = 0, H0 = 0, rays = null, rayBy = [];
const hero = document.createElement('div'); hero.style.cssText = 'position:absolute;left:14px;bottom:14px;width:410px;background:#000;border:2px solid #fff;z-index:9;box-shadow:0 0 40px rgba(255,255,255,.18)';
hero.innerHTML = `<div style="display:flex;justify-content:space-between;padding:5px 9px;border-bottom:1px solid #fff;font-weight:800;letter-spacing:1px"><span id="hn">01 / PERGUNTA DO VENDEDOR</span><span id="hs">aguardando</span></div><div style="padding:8px 10px;font:700 15px/1.35 Inter" id="hq">—</div><div style="padding:0 10px 8px;font:600 12.5px/1.45 Inter;color:#bdbdbd;min-height:36px" id="ha"></div><div style="padding:0 10px 9px;display:flex;gap:4px;flex-wrap:wrap" id="hsrc"></div>`;
st.appendChild(hero);
function layout() {
  const w = st.clientWidth, h = st.clientHeight; if (w === W0 && h === H0) return; W0 = w; H0 = h; items.forEach(i => i.el.remove()); items = [];
  const cx = w / 2, cy = h / 2, rr = Math.min(w, h) * .2;
  CARD.forEach((c, i) => { const a = i / CARD.length * 6.283 + .2, x = cx + Math.cos(a) * w * (.33 + (i % 2) * .06), y = cy + Math.sin(a) * h * (.36 + (i % 3) * .025); const el = document.createElement('div');
    el.style.cssText = `position:absolute;left:${x}px;top:${y}px;transform:translate(-50%,-50%);border:1px solid #9a9a9a;background:#000;padding:4px 7px;font-size:9px;line-height:1.35;color:#bdbdbd;white-space:pre;z-index:3;transition:transform .35s,box-shadow .35s,border-color .35s,color .35s`;
    el.innerHTML = `<span style="position:absolute;top:-14px;left:-1px;border:1px solid #9a9a9a;border-bottom:0;background:#000;padding:0 5px;font-size:8.5px;color:#fff">${c[0]}</span>${c[1]}`; st.appendChild(el); items.push({ el, x, y, kind: 'card', name: c[0] }); });
  for (let i = 0; i < 9; i++) { const a = R() * 6.283, x = cx + Math.cos(a) * w * (.2 + R() * .12), y = cy + Math.sin(a) * h * (.28 + R() * .15); const el = document.createElement('div'); el.style.cssText = `position:absolute;left:${x}px;top:${y}px;transform:translate(-50%,-50%);width:34px;height:34px;border:1px solid #fff;background:#000;display:grid;place-items:center;font:800 15px JetBrains Mono;z-index:2`; el.textContent = ICN[i % ICN.length]; st.appendChild(el); items.push({ el, x, y, kind: 'icon' }); }
  TAGS.forEach(tg => { const a = R() * 6.283, x = cx + Math.cos(a) * w * (.15 + R() * .3), y = cy + Math.sin(a) * h * (.22 + R() * .24); const el = document.createElement('div'); el.style.cssText = `position:absolute;left:${x}px;top:${y}px;transform:translate(-50%,-50%);font-size:8.5px;color:#bbb;border:1px solid #555;background:#000;padding:0 4px;z-index:1`; el.textContent = tg; st.appendChild(el); });
  // raios pré-renderizados
  rays = document.createElement('canvas'); rays.width = w; rays.height = h; const q = rays.getContext('2d'); q.globalCompositeOperation = 'lighter'; rayBy = [];
  q.lineWidth = .5; q.strokeStyle = 'rgba(235,235,235,.05)'; q.beginPath(); for (let k = 0; k < 2200; k++) { const a = R() * 6.283, l = rr * (1.05 + Math.pow(R(), .6) * 2.8); q.moveTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr); q.lineTo(cx + Math.cos(a) * l, cy + Math.sin(a) * l * .92); } q.stroke();
  items.forEach((it, i) => { const L = []; const ba = Math.atan2(it.y - cy, it.x - cx); for (let k = 0; k < (it.kind === 'card' ? 70 : 30); k++) { const a = ba + G() * .3; L.push([cx + Math.cos(a) * rr, cy + Math.sin(a) * rr, it.x + G() * 14, it.y + G() * 10]); } rayBy[i] = L;
    q.strokeStyle = 'rgba(235,235,235,.085)'; q.beginPath(); L.forEach(([a, b, c, d]) => { q.moveTo(a, b); q.lineTo(c, d); }); q.stroke(); });
  brainS.el.style.cssText = `position:absolute;left:${cx - rr}px;top:${cy - rr}px;width:${rr * 2}px;height:${rr * 2}px;z-index:4;border-radius:50%`;
}
const rayC = W.anim(st, (g, w, h, t) => { layout(); if (!rays) return; g.globalAlpha = .85 + .15 * Math.sin(t * 1.3); g.drawImage(rays, 0, 0); g.globalAlpha = 1; const cx = w / 2, cy = h / 2, rr = Math.min(w, h) * .2;
  g.globalCompositeOperation = 'lighter'; items.forEach((it, i) => { if (!(it.on > .03)) return; it.on -= .006; g.strokeStyle = `rgba(255,255,255,${it.on * .55})`; g.lineWidth = .7; g.beginPath(); rayBy[i].forEach(([a, b, c, d]) => { g.moveTo(a, b); g.lineTo(c, d); }); g.stroke();
    for (let k = 0; k < 5; k++) { const f = ((t * .9) + k / 5) % 1, x = cx + (it.x - cx) * f, y = cy + (it.y - cy) * f; const gr = g.createRadialGradient(x, y, 0, x, y, 7); gr.addColorStop(0, '#fff'); gr.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = gr; g.fillRect(x - 7, y - 7, 14, 14); }
    if (it.on < .05) { it.el.style.borderColor = '#9a9a9a'; it.el.style.boxShadow = ''; it.el.style.transform = 'translate(-50%,-50%)'; it.el.style.color = '#bdbdbd'; } });
  g.globalCompositeOperation = 'source-over'; g.fillStyle = '#000'; g.beginPath(); g.arc(cx, cy, rr, 0, 6.283); g.fill(); g.strokeStyle = '#fff'; g.lineWidth = 2; g.stroke(); g.strokeStyle = 'rgba(255,255,255,.35)'; g.lineWidth = 1; g.beginPath(); g.arc(cx, cy, rr + 7, 0, 6.283); g.stroke();
  g.fillStyle = '#fff'; g.font = '800 12px JetBrains Mono'; g.textAlign = 'center'; g.fillText('S E G U N D O   C É R E B R O', cx, cy + rr * .72); g.fillStyle = '#888'; g.font = '9.5px JetBrains Mono'; g.fillText('schmid · $0 · local', cx, cy + rr * .72 + 14); g.textAlign = 'left'; });
// cérebro 3D (linhas brancas) dentro do círculo
const bdiv = document.createElement('div'); st.appendChild(bdiv);
const brainS = W.three(bdiv, S => {
  S.cam.position.set(0, .15, 5.2); S.cam.lookAt(0, -.15, 0);
  const SURF = d => { const side = Math.sign(d.x) || 1, fold = 1 + .06 * Math.sin(d.y * 11 + d.z * 7) * Math.sin(d.z * 13 - d.x * 5); const p = new THREE.Vector3(d.x + side * .13, d.y * .9, d.z * 1.36).multiplyScalar(1.12 * fold); if (p.y < -.45) p.y = -.45 + (p.y + .45) * .45; return p; };
  const gy = new LB(); for (let i = 0; i < 1000; i++) { let d = new THREE.Vector3(G(), G(), G()).normalize(); const side = Math.sign(d.x); let tg = new THREE.Vector3(G(), G(), G()).cross(d).normalize(); const pts = [SURF(d)];
    for (let k = 0; k < 13; k++) { tg.applyAxisAngle(d, G() * .7); d = d.clone().addScaledVector(tg, .055).normalize(); tg = tg.sub(d.clone().multiplyScalar(tg.dot(d))).normalize(); if (Math.sign(d.x) !== side || Math.abs(d.x) < .04) break; pts.push(SURF(d)); } gy.poly(pts, '#ffffff', .26); }
  const brain = gy.build(.9); S.root.add(brain); const pb = new PB(); for (let i = 0; i < 2500; i++) { const p = SURF(new THREE.Vector3(G(), G(), G()).normalize()).multiplyScalar(.6 + R() * .4); pb.add(p.x, p.y, p.z, '#ffffff', .35 + R() * .3); } const pts = pb.build({ tw: .8, i: .5 }); S.root.add(pts);
  
  let hot = 0; S.hot = () => hot = 1;
  return (t, dt) => { S.root.rotation.y = t * .35; hot = Math.max(0, hot - dt * .7); brain.material.opacity = .6 + hot * .4 + .06 * Math.sin(t * 3); pts.material.uniforms.uI.value = .25 + hot * .6; };
});
// ── eventos ──
let slot = 0, qn = 0; const $ = id => document.getElementById(id);
sim.on(ev => {
  if (ev.kind === 'ask') { qn++; $('hn').textContent = String(qn).padStart(2, '0') + ' / PERGUNTA DO VENDEDOR'; $('hs').textContent = 'lendo a base…'; $('hq').textContent = ev.q.q; $('ha').textContent = ''; $('hsrc').innerHTML = ''; document.getElementById('sq').innerHTML = `› ${esc(ev.q.q.slice(0, 44))}… <span class="cur"></span>`; document.getElementById('sr').innerHTML = ''; return; }
  if (ev.kind === 'answer') { $('hs').textContent = `respondido · ${$('hsrc').children.length} fontes`; let k = 0; const txt = '→ ' + ev.q.a, iv = setInterval(() => { $('ha').textContent = txt.slice(0, ++k); if (k >= txt.length) clearInterval(iv); }, 14); return; }
  if (!ev.note) return; brainS.hot?.(); cur = ev.note.n + '.md';
  const cards = items.filter(i => i.kind === 'card'); let it = cards.find(c => c.name === cur); if (!it) { it = cards[slot++ % cards.length]; it.name = cur; it.el.firstChild.textContent = cur; it.el.childNodes[1].textContent = `type: ${ev.note.t}\naudience: ${['regra', 'faq', 'processo', 'seguradora'].includes(ev.note.t) ? 'comercial' : 'interno'}\nscore: ${ev.score}\n${ev.ag.n} leu`; }
  it.on = 1; it.el.style.borderColor = '#fff'; it.el.style.color = '#fff'; it.el.style.boxShadow = '0 0 26px rgba(255,255,255,.5),0 0 0 1px #fff'; it.el.style.transform = 'translate(-50%,-50%) scale(1.18)';
  if (ev.rank !== undefined) { $('hsrc').innerHTML += `<span style="border:1px solid #666;padding:0 6px;font-size:10px">${svg(TYPES[ev.note.t].i, '#fff', 10)} ${esc(ev.note.n)}</span>`; document.getElementById('sr').innerHTML += `<div class="kv"><span>${esc(ev.note.n)}</span><span>${ev.score}</span></div>`; }
});
