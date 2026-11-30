// Ref: IMG_0008 "quota audit (neon)" → auditoria de validade: milhares de fios passam pela checagem central.
import { page, W, sim, onTick, onSlow, TYPES, ORD7, notes, R, G, rgba, svg, THREE, PB, LB, Flow, proj, nn, ts } from '../kit.js';
const T = '#2dd4bf';
const venc = n => n.id % 9 === 0 ? 2 : n.id % 5 === 0 ? 1 : 0, V = [['OK', '#3ee0a1', 'check'], ['REVISAR', '#f5b84a', 'eye'], ['VENCIDA', '#ff5d5d', 'clock']];
const L = notes.filter(n => n.t !== 'moc').slice(0, 24);
const B = page({
  vars: { '--acc': T, '--bg': '#04090a', '--pn': '#071012', '--bd': '#12282b', '--bd2': '#1c3d41', '--mu': '#6b8d90' },
  logo: 'shield', logoColor: T, title: 'SCHMID <em>//</em> AUDITORIA DE VALIDADE', sub: 'cada nota passa pela checagem central: revisar-em · fonte · audience · LGPD', tags: [['NEON AUDIT', T], ['82 NOTAS', '#fff'], ['3 VENCIDAS', '#ff5d5d']],
  kpis: V.map(([a, c], i) => ({ l: a, v: `<span style="color:${c}">${L.filter(n => venc(n) === i).length}</span>` })).concat([{ l: 'fios', v: () => (1248 + sim.n * 26).toLocaleString('pt-BR'), c: T }]),
  cols: '1fr 260px', rows: '520px 170px', areas: '"m r" "l q"',
  panels: { m: { t: 'FLUXO DE AUDITORIA', sb: 'notas → checagem → veredito', r: '<span class="dot"></span> AUDITANDO', c: T }, r: { t: 'REGRAS', sb: 'revisar-em', r: '', c: '#f5b84a' }, l: { t: 'LOG DE EXECUÇÃO', sb: '', r: '', c: T }, q: { t: 'COTA', sb: 'tokens / checagem', r: '', c: '#a78bfa' } },
});
B.r.classList.add('pad'); B.r.innerHTML = [['regras / comissões', '+90 dias'], ['seguradoras / contatos', '+180 dias'], ['conceitos', 'sem prazo'], ['audience ausente', 'NÃO publica'], ['CPF / apólice', 'BLOQUEIA'], ['fonte ausente', 'REVISAR']].map(([a, b], i) => `<div style="border:1px solid var(--bd2);padding:4px 6px;margin-bottom:4px"><div style="color:var(--mu)">${a}</div><b style="color:${i > 2 ? '#ff5d5d' : T}">${b}</b></div>`).join('');
W.tape(B.l, { max: 6 }); W.gauge(B.q, { c: '#a78bfa', text: v => Math.round(v * 2000) + ' tok' });
const st = B.m; st.style.background = 'radial-gradient(ellipse at 50% 50%,#0b2124,#04090a 72%)'; const labs = [];
const S3 = W.three(st, S => { S.cam.position.set(0, 0, 8.6);
  const lb = new LB(), curves = [], pb = new PB(), W0 = 5.2;
  L.forEach((n, i) => { const p = new THREE.Vector3(-W0, 2.9 - i * .25, 0), vv = V[venc(n)]; pb.add(p.x, p.y, p.z, TYPES[n.t].c, 3); if (i % 2 === 0) { const d = document.createElement('div'); d.className = 'ov'; d.style.cssText = `left:0;top:0;color:${TYPES[n.t].c};font-size:9px`; d.innerHTML = nn(n); st.appendChild(d); labs.push([p, d, -1]); }
    for (let k = 0; k < 15; k++) { const m = new THREE.Vector3(0, G() * 1.1, G() * .4), e = new THREE.Vector3(W0 - .3, 1.6 - venc(n) * 1.6 + G() * .1, 0); const c1 = new THREE.CubicBezierCurve3(p, new THREE.Vector3(-3, p.y, G() * .6), new THREE.Vector3(-1.2, m.y, m.z), m), c2 = new THREE.CubicBezierCurve3(m, new THREE.Vector3(1.4, m.y, m.z), new THREE.Vector3(3, e.y, 0), e); curves.push(c1, c2); lb.poly(c1.getPoints(12), T, .085); lb.poly(c2.getPoints(12), vv[1], .085); } });
  S.root.add(lb.build(), pb.build({ tw: .3 })); const fl = new Flow(S.root, curves, 900, '#d9fffb', .9, .5);
  const ax = new LB(); ax.add(new THREE.Vector3(0, -3, 0), new THREE.Vector3(0, 3, 0), '#ffffff', .9); S.root.add(ax.build());
  V.forEach(([a, c, ic], i) => { const p = new THREE.Vector3(W0 - .1, 1.6 - i * 1.6, 0); const d = document.createElement('div'); d.className = 'ov'; d.style.cssText = `left:0;top:0;border:1px solid ${c};color:${c};background:rgba(4,9,10,.9);padding:2px 8px;font-weight:800`; d.innerHTML = `${svg(ic, c, 12)} ${a}`; st.appendChild(d); labs.push([p, d, 1]); });
  const d0 = document.createElement('div'); d0.className = 'ov'; d0.style.cssText = 'left:0;top:0;border:1px solid #fff;background:rgba(4,9,10,.9);padding:1px 8px;font-weight:800'; d0.textContent = 'AUDITORIA · revisar-em'; st.appendChild(d0); labs.push([new THREE.Vector3(0, 3.1, 0), d0, 0]);
  return (t, dt) => { fl.update(dt); };
});
onSlow(() => { if (!S3.root) return; labs.forEach(([p, d, s]) => { const [x, y] = proj(S3, p); d.style.transform = `translate(${s < 0 ? x - 115 : s > 0 ? x - 70 : x - 70}px,${y - 8}px)`; }); });
