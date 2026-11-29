// Ref: IMG_9998 "Prompting 101" · vídeo 1:34–1:40 → como uma boa resposta é montada (treinamento, tema claro).
import { page, W, sim, onTick, onSlow, TYPES, notes, R, G, rgba, svg, nn, ts } from '../kit.js';
const GN = '#0f766e', RD = '#dc2626';
const PARTS = ['tarefa', 'tom', 'contexto', 'regras', 'exemplos', 'histórico', 'pedido', 'pensar', 'formato', 'conferir'];
let pk = 0, ver = 1;
const B = page({
  theme: 'light', vars: { '--acc': GN, '--bg': '#e9e7df', '--pn': '#f4f2eb', '--bd': '#c9c5b7', '--bd2': '#8f8a7c', '--tx': '#1b1d1c', '--mu': '#6d6a60' },
  logo: `<b style="font:800 18px JetBrains Mono">RESPOSTA 101</b>`, title: '', sub: 'como a IA monta uma resposta boa para o vendedor · 10 partes · uma por vez',
  kpis: [{ l: 'partes', v: () => `${String(pk).padStart(2, '0')}/10` }, { l: 'linhas', v: () => pk * 4 }, { l: 'versão', v: () => `<span style="color:${GN}">v${ver}</span>` }, { l: 'tentativas', v: '0', w: 'refazer' }],
  cols: 'repeat(4,1fr)', rows: '26px 420px 28px 150px 140px', areas: '"q q q q" "m m m m" "t t t t" "a b c d" "e f g h"',
  panels: { q: { style: 'background:transparent;border:0' }, m: { style: 'background:#f1efe8' }, t: { style: 'background:#1b1d1c;border-color:#1b1d1c' },
    a: { no: '01', t: 'RESPOSTA.TXT', sb: '', r: '', c: '#1b1d1c' }, b: { no: '02', t: 'PARTES × RELÓGIO', sb: '', r: 'ordem', c: '#1b1d1c' }, c: { no: '03', t: 'LOG DE RESPOSTAS', sb: '', r: 'v1 → v4', c: RD }, d: { no: '04', t: 'FORMA', sb: '', r: '', c: '#1b1d1c' },
    e: { no: '05', t: 'TRANSCRIÇÃO', sb: '283 seg', r: '', c: '#1b1d1c' }, f: { no: '06', t: 'VARREDURA DE PALAVRAS', sb: '', r: '', c: '#1b1d1c' }, g: { no: '07', t: 'A ONDA', sb: '', r: '', c: RD }, h: { no: '08', t: 'FIXO · DINÂMICO', sb: '', r: '', c: '#1b1d1c' } },
});
B.c.parentElement.style.borderColor = RD;
const tabs = () => B.q.innerHTML = `<div style="display:flex;gap:4px">${PARTS.map((p, i) => `<span style="border:1px solid var(--bd2);padding:2px 7px;font-size:9px;background:${i < pk ? '#1b1d1c' : 'transparent'};color:${i < pk ? '#fff' : 'var(--tx)'}">${i + 1} ${p}</span>`).join('')}</div>`;
const term = () => B.t.innerHTML = `<div style="color:#e9e7df;padding:6px 10px;display:flex;justify-content:space-between"><span><b style="color:#5eead4">~/schmid</b> › resposta add ${String(pk).padStart(2, '0')} ${PARTS[Math.max(0, pk - 1)]} --fixo "Você é o atendente da Schmid, ajudando o vendedor."</span><span style="background:${GN};padding:0 6px">PARTE ${pk} · ESCREVENDO</span></div>`;
// mostrador
const st = B.m;
let ringL = null, ringK = '';
const drawRing = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); const cx = w * .82, cy = h * .55, R0 = h * 1.05;
  g.strokeStyle = '#2b2d2c'; g.lineWidth = 1; g.globalAlpha = .55; for (let i = 0; i < 300; i++) { const a = Math.PI * .55 + i / 300 * Math.PI * .9, L = 8 + (i % 10 === 0 ? 30 : Math.abs(Math.sin(i * 12.9)) * 22); g.beginPath(); g.moveTo(cx + Math.cos(a) * R0, cy + Math.sin(a) * R0); g.lineTo(cx + Math.cos(a) * (R0 + L), cy + Math.sin(a) * (R0 + L)); g.stroke(); }
  g.globalAlpha = .25; for (let i = 0; i < 90; i++) { const a = Math.PI * .6 + (i * 37 % 90) / 90 * Math.PI * .8, b = a + .3 + (i * 13 % 7) * .08; g.beginPath(); g.moveTo(cx + Math.cos(a) * R0, cy + Math.sin(a) * R0); g.lineTo(cx + Math.cos(b) * R0 * .7, cy + Math.sin(b) * R0 * .7); g.stroke(); } g.globalAlpha = 1;
  g.lineWidth = 1.4; [R0, R0 * .93].forEach(r => { g.beginPath(); g.arc(cx, cy, r, Math.PI * .55, Math.PI * 1.45); g.stroke(); }); g.fillStyle = GN; g.fillRect(cx - R0 - 8, cy - 26, 16, 52);
  for (let i = 0; i < pk; i++) { const a = Math.PI * .8 + i * .045 * Math.PI, x = cx + Math.cos(a) * R0 * .93, y = cy + Math.sin(a) * R0 * .93; g.fillStyle = '#1b1d1c'; g.beginPath(); g.arc(x, y, 5, 0, 6.283); g.fill(); const lx = x - 130 - (i % 2) * 34, ly = y - 4; g.fillStyle = '#fff'; g.fillRect(lx, ly - 10, 96, 30); g.strokeStyle = '#1b1d1c'; g.strokeRect(lx, ly - 10, 96, 30); g.fillStyle = '#1b1d1c'; g.font = '800 9px JetBrains Mono'; g.fillText(`P${String(i + 1).padStart(2, '0')}`, lx + 5, ly + 1); g.font = '9px JetBrains Mono'; g.fillText(PARTS[i], lx + 5, ly + 13); g.beginPath(); g.moveTo(lx + 96, ly + 5); g.lineTo(x, y); g.stroke(); }
  g.fillStyle = '#1b1d1c'; g.font = '700 9px JetBrains Mono'; g.fillText('ORDEM × RELÓGIO', 14, h - 120); for (let i = 0; i < 10; i++) { g.fillStyle = i < pk ? GN : '#c9c5b7'; g.fillRect(14 + i * 14, h - 110 + (i * 7 % 30), 8, 4); }
  g.fillStyle = '#1b1d1c'; g.fillText('LEITURA DO ANEL', w - 200, h - 70); g.font = '9px JetBrains Mono'; ['peças por resposta: 10', `prompt fixo: ${pk * 4} linhas`, 'cache: ok', 'tempo: 1.2 s'].forEach((s, i) => g.fillText(s, w - 200, h - 56 + i * 12)); return c; };
W.anim(st, (g, w, h, t) => { const k = `${w}x${h}x${pk}`; if (k !== ringK) { ringK = k; ringL = drawRing(w, h); } g.drawImage(ringL, 0, 0, w, h); const cx = w * .82, cy = h * .55, R0 = h * 1.05;
  const ca = Math.PI * .8 + Math.max(0, pk - 1) * .045 * Math.PI, px = cx + Math.cos(ca) * R0 * .93, py = cy + Math.sin(ca) * R0 * .93; g.fillStyle = '#1b1d1c'; g.beginPath(); g.arc(px, py, 9 + Math.sin(t * 4) * 1.5, 0, 6.283); g.fill();
  g.fillStyle = '#1b1d1c'; g.fillRect(px + 30, py - 26, 150, 22); g.fillStyle = '#fff'; g.font = '700 10px JetBrains Mono'; g.fillText(`resposta.txt · ${String(pk).padStart(2, '0')}/10 linhas`, px + 36, py - 11); }, { fast: true });
// rodapé
const lines = () => B.a.innerHTML = `<div class="pad" style="padding:6px 8px;line-height:1.5">${PARTS.slice(0, pk).map((p, i) => `<div><span style="color:var(--mu)">${String(i + 1).padStart(2, '0')}</span> ${p}: ${['Você é o atendente da Schmid', 'claro e curto', 'cliente: auto, uso por app', 'só nota audience: comercial', '2 casos parecidos', 'pergunta anterior', 'quem aceita?', 'compare franquias', 'lista + fontes', 'sem CPF, sem apólice'][i]}</div>`).join('')}</div>`;
W.hist(B.b, { n: 24, color: (x) => x * 10 < pk ? GN : '#c9c5b7' });
const log = () => B.c.innerHTML = `<div class="pad" style="padding:6px 8px;line-height:1.6">${[1, 2, 3, 4].slice(0, ver).map(v => `<div style="border:1px solid ${v === ver ? GN : RD};padding:2px 6px;margin-bottom:3px;display:flex;justify-content:space-between"><span>v${v} · ${['"é só ver no portal"', '"duas aceitam"', '"duas aceitam; declare uso"', '"duas aceitam; declare uso; ver FAQ"'][v - 1]}</span><b style="color:${v === ver ? GN : RD}">${v === ver ? '✓' : '✗'}</b></div>`).join('')}</div>`;
B.d.classList.add('pad'); B.d.innerHTML = `<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px">${['resposta', 'fontes', 'aviso'].map(x => `<div style="border:1px solid var(--bd2);height:60px;display:grid;place-items:center">${x}</div>`).join('')}</div>`;
W.hist(B.e, { n: 50, color: () => '#1b1d1c' }); B.f.classList.add('pad'); B.f.innerHTML = [['cliente', 80], ['aplicativo', 62], ['seguradora', 55], ['franquia', 41], ['vistoria', 30], ['condutor', 22]].map(([a, b]) => `<div style="display:grid;grid-template-columns:80px 1fr;gap:6px;align-items:center;line-height:1.55"><span>${a}</span><div style="height:6px;background:#1b1d1c;width:${b}%"></div></div>`).join('');
W.hist(B.g, { n: 30, color: (x, v) => v > .6 ? RD : '#e8a9a9' }); W.kv(B.h, [['fixo', '7 partes'], ['dinâmico', '3 partes'], ['cache', 'sim'], ['custo', '$0.004']]);
const step = () => { pk = pk % 10 + 1; if (pk === 1) ver = ver % 4 + 1; tabs(); term(); lines(); log(); }; step(); setInterval(step, 1600);
