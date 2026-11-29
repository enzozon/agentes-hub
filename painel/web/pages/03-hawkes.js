// Ref: IMG_9981 "Hawkes desk" · IMG_0001 · vídeo 0:09–0:12 → anel de intensidade de leituras com olho da IA.
import { esc, page, W, sim, onTick, TYPES, ORD7, notes, R, G, rgba, svg, THREE, PB, LB, iconSprite, glowSprite, proj, ftag, nn } from '../kit.js';
const T = '#2dd4bf';
const B = page({
  vars: { '--acc': T, '--bg': '#060b0c', '--pn': '#091113', '--bd': '#14252a', '--bd2': '#1f3a40', '--up': '#3ee0a1' },
  logo: 'eye', logoColor: T, title: 'SCHMID <em>//</em> HAWKES DESK', sub: 'intensidade de leitura auto-excitante · kernel por tipo · alocação fracionária', tags: [['LIVE FEED', '#ff5d5d', 1], ['KERNEL ON', T], ['K=96', '#8b98a0']],
  kpis: [{ l: 'λ agora', v: () => (.4 + R() * .2).toFixed(3), c: T, w: 'leituras/s' }, { l: 'p_up', v: () => (55 + R() * 20).toFixed(1) + '%', c: '#3ee0a1', w: 'mais leitura' }, { l: 'notas', v: notes.length, w: 'na base' }],
  ticker: true, cols: 'repeat(6,1fr)', rows: '150px 330px 168px 150px 128px', areas: '"a a b b c c" "d d d e e e" "f f f g g g" "h h h i i i" "j j j k k k"',
  panels: {
    a: { no: '•', t: 'BASE', sb: '0x5c4…schmid', r: 'LIVE', c: T }, b: { no: '•', t: 'MICROLEITURA vs MÉDIA', sb: 'drift osc', r: '', c: '#ff5d5d' }, c: { no: '•', t: 'DEPTH HEAT', sb: 'tipo × minuto', r: '', c: T },
    d: { no: '•', t: 'HAWKES KERNEL RING', sb: 'K×96 · β=1.35 · 958 fios', r: '<span class="dot"></span> SINAL', c: T },
    e: { no: '•', t: 'HAWKES INTENSITY', sb: 'p_up vs p_down', r: 'AUTO-EXCITANTE', c: '#f5b84a' },
    f: { no: '•', t: 'KELLY ALLOCATOR', sb: 'notas ranqueadas', r: 'capital livre 1.2k', c: '#ff5d5d' }, g: { no: '•', t: 'LIVE READS', sb: 'leituras ao vivo', r: 'LER ⇄ CRIAR', c: '#3ee0a1' },
    h: { no: '•', t: 'FAQ-READS', sb: 'leituras 1m · faq', r: '+0.84%', c: '#f5b84a' }, i: { no: '•', t: 'VOLATILITY REGIME', sb: 'GARCH(1,1) · perguntas', r: 'σ² 0.83%', c: '#f5b84a' },
    j: { no: '•', t: 'EXECUTION TRACE', sb: 'claude', r: 'LIVE', c: T }, k: { no: '•', t: 'INVENTORY PHASE PORTRAIT', sb: 'notas abertas vs revisadas', r: '', c: '#3ee0a1' },
  },
});
W.big(B.a, { l: 'notas lidas hoje', c: '#3ee0a1', start: 8297, step: () => R() < .2 ? 1 : 0, sub: 'HOJE +128 · 61.2% de acerto · 4.9m tempo médio', row3: [['trades/h', '149'], ['acerto', '61.2%', '#3ee0a1'], ['ttl médio', '4.9m']] });
W.waves(B.b, { cols: ['#3ee0a1', '#ff5d5d'] }); W.matrix(B.c, { rows: 7, cols: 14, c: '#3ee0a1' });
// intensidade
B.e.classList.add('pad'); B.e.innerHTML = `<div style="border:1px solid var(--bd2);padding:6px 10px;font:600 15px 'Times New Roman',serif;color:#e8f6f4">λ(t) = μ + Σ<sub>tᵢ&lt;t</sub> α·e<sup>−β(t−tᵢ)</sup></div><div style="color:var(--mu);margin:3px 0">s(t) = tanh(κ·(λ↑ − λ↓) / (λ↑ + λ↓))</div>
<div style="display:grid;grid-template-columns:1fr 1fr;gap:0 16px"><div class="kv"><span>base μ</span><span>0.450/s</span></div><div class="kv"><span>excitação α</span><span>0.610</span></div><div class="kv"><span>decaimento β</span><span>1.35/s</span></div><div class="kv"><span>estado</span><span style="color:#3ee0a1">leitura 69%</span></div></div><div style="height:110px;position:relative;margin-top:4px" id="hk"></div>
<div style="display:grid;grid-template-columns:40px 1fr 40px;gap:6px;align-items:center;margin-top:4px"><span>p_up</span><div class="bar" style="height:7px"><i id="pu" style="width:60%;background:#3ee0a1"></i></div><span id="pv">60%</span><span>p_down</span><div class="bar" style="height:7px"><i id="pd" style="width:40%;background:#ff5d5d"></i></div><span id="pdv">40%</span></div>`;
W.hist(document.getElementById('hk'), { n: 46, color: (x, v) => x > .97 ? '#facc15' : v > .55 ? '#3ee0a1' : '#ff5d5d' });
onTick(() => { if (R() < .3) { const u = 40 + R() * 50; document.getElementById('pu').style.width = u + '%'; document.getElementById('pv').textContent = u.toFixed(0) + '%'; document.getElementById('pd').style.width = (100 - u) + '%'; document.getElementById('pdv').textContent = (100 - u).toFixed(0) + '%'; } });
// kelly
B.f.innerHTML = `<table class="t"><thead><tr><th>NOTA</th><th>AÇÃO</th><th>PESO</th><th>p</th><th>f*</th><th>SCORE</th><th>ALOC</th></tr></thead><tbody id="kb"></tbody></table>`;
const kb = document.getElementById('kb'); const kRow = () => { kb.innerHTML = notes.slice().sort(() => R() - .5).slice(0, 6).map(n => { const f = (.4 + R() * .5); return `<tr><td>${nn(n)}</td><td><span class="badge" style="color:${R() < .7 ? '#3ee0a1' : '#ff5d5d'}">${R() < .7 ? 'LER' : 'REVISAR'}</span></td><td>${Math.round(100 + R() * 150)}</td><td>${(.5 + R() * .3).toFixed(2)}</td><td>${f.toFixed(2)}</td><td>${(3 + R() * 2).toFixed(2)}</td><td style="width:90px"><div class="bar"><i style="width:${f * 100}%;background:#ff5d5d"></i></div></td></tr>`; }).join(''); }; kRow(); setInterval(kRow, 4000);
// leituras ao vivo
B.g.classList.add('pad'); const lf = document.createElement('div'); B.g.appendChild(lf);
sim.on(ev => { if (!ev.note) return; const d = document.createElement('div'); d.style.cssText = `display:grid;grid-template-columns:52px 1fr 60px 60px;gap:6px;align-items:center;padding:2px 4px;margin-bottom:3px;border:1px solid ${rgba(TYPES[ev.note.t].c, .35)};background:${rgba(TYPES[ev.note.t].c, .07)};animation:hl 1.5s`;
  d.innerHTML = `<span class="badge f" style="color:${ev.kind === 'create' ? '#3ee0a1' : '#5aa9ff'}"><span>${ev.kind === 'create' ? 'CRIOU' : 'LEU'}</span></span><span>${nn(ev.note)}</span><span style="color:var(--mu)">${esc(ev.ag.n)}</span><span style="text-align:right;color:#3ee0a1">${ev.score}</span>`; lf.prepend(d); while (lf.children.length > 5) lf.lastChild.remove(); });
W.candles(B.h, { p: 80, ladder: true }); W.line(B.i, { c: '#facc15', vol: 2.5, drift: 0, label: v => (v / 120).toFixed(3) });
W.trace(B.j); W.fan(B.k, { a: '#3ee0a1', b: T, n: 30 });
// ── anel 3D ──
const st = B.d; st.style.background = 'radial-gradient(ellipse at 45% 50%,#0c1d20,#050909 70%)';
let ring, S3, hot = 0, sig = null, sigEnd = new THREE.Vector3();
S3 = W.three(st, S => {
  S.cam.position.set(0, 0, 9); const g = new THREE.Group(); g.rotation.x = -1.12; g.position.x = -1.1; S.root.add(g);
  const pb = new PB(); for (let i = 0; i < 15000; i++) { const c = R() < .06 ? '#f5b84a' : (R() < .5 ? '#2dd4bf' : '#c9fbf3'); pb.add(.62 + G() * .16, 0, 1, c, .35 + R() * .55, [R() * 6.283, R() * 6.283, .018 + R() * .025, 2.6]); }
  ring = pb.build({ mode: 2, tw: .4, i: .55 }); g.add(ring);
  const lb = new LB(); for (let s = 0; s < 70; s++) { const v0 = R() * 6.283, pts = []; for (let k = 0; k <= 80; k++) { const u = k / 80 * 6.283, v = v0 + u * 2, rr = .6 + .1 * Math.sin(u * 5 + s); pts.push(new THREE.Vector3((2.6 + rr * Math.cos(v)) * Math.cos(u), rr * Math.sin(v), (2.6 + rr * Math.cos(v)) * Math.sin(u))); } lb.poly(pts, '#2dd4bf', .12); } const strands = lb.build(.8); g.add(strands);
  const eye = iconSprite('eye', '#5eead4', 1.1); eye.position.copy(g.position); S.root.add(eye); const gl = glowSprite('#2dd4bf', 3.2, .7); gl.position.copy(g.position); S.root.add(gl);
  const sg = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]); sig = new THREE.Line(sg, new THREE.LineBasicMaterial({ color: '#ff9a3d', transparent: true, blending: THREE.AdditiveBlending })); S.root.add(sig);
  S.g = g;
  return (t, dt) => { g.rotation.z = t * .04; strands.rotation.y = t * .03; hot = Math.max(0, hot - dt * .6); ring.material.uniforms.uHotR.value = hot * 1.2; sig.material.opacity = Math.min(1, .3 + hot); eye.scale.setScalar(1.1 + Math.sin(t * 2) * .05); };
});
st.insertAdjacentHTML('beforeend', `<div class="ov" style="left:8px;bottom:8px;border:1px solid #f5b84a;background:rgba(5,9,9,.9);padding:5px 8px;color:#f5b84a"><b id="sgn">SINAL #48211 · — · —</b><div style="color:var(--mu)">kernels votando 81/96 · hold 1.3s</div></div>
<div class="ov" style="left:calc(45% - 70px);top:56%;color:#c9fbf3;font-size:10px">logit <b style="color:#ff5d5d" id="lg">0.48</b> · p<sub>u</sub> <b id="pu2">0.42</b></div>
<div class="ov" style="right:10px;top:8px;color:var(--mu);text-align:right;line-height:1.6">SPIN 192.3° · ASIX LOCK<br><b style="color:#3ee0a1" id="sgk">— ON SIGNAL</b></div>`);
let sn = 48211;
sim.on(ev => { if (!ev.note || !S3.g) return; hot = 1; const u = notes.indexOf(ev.note) / notes.length * 6.283, loc = new THREE.Vector3(Math.cos(u) * 2.6, 0, Math.sin(u) * 2.6); ring.material.uniforms.uHot.value.copy(loc);
  const w = S3.g.localToWorld(loc.clone()); const out = w.clone().sub(S3.g.position).multiplyScalar(1.7).add(S3.g.position); sig.geometry.setFromPoints([S3.g.position.clone(), out]);
  document.getElementById('sgn').textContent = `SINAL #${++sn} · ${ev.note.n} · ${ev.kind === 'create' ? 'CRIAR' : 'LER'} ${ev.note.t.toUpperCase()}`; document.getElementById('lg').textContent = (R() * .6).toFixed(3); document.getElementById('pu2').textContent = ev.score || '—'; document.getElementById('sgk').textContent = `${ev.note.t.toUpperCase()} ON SIGNAL`;
  const [x, y] = proj(S3, out); ftag(st, Math.min(x, st.clientWidth - 190), y - 14, `${esc(ev.ag.n.toUpperCase())} · ${ev.note.t.toUpperCase()}`, `<span>${svg(TYPES[ev.note.t].i, TYPES[ev.note.t].c, 10)} ${esc(ev.note.n)}.md</span> <b>${ev.score || ''}</b>`, '#ff9a3d'); });
