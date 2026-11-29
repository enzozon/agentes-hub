// Ref: vídeo 1:30 · 2:16 (capa "how to build a bot") → leque de projeção: quantas notas a base terá em 90 dias.
import { page, W, sim, R, G, rgba } from '../kit.js';
const B = page({
  header: false, vars: { '--bg': '#0b0b0f', '--pn': '#0b0b0f', '--bd': '#1b1b22' },
  cols: '1fr 260px', rows: '640px 120px', areas: '"m s" "k k"', panels: { m: { style: 'border:0;background:#0b0b0f' }, s: { style: 'border:0;background:#0b0b0f' }, k: { style: 'background:#101016' } },
});
B.m.insertAdjacentHTML('beforeend', `<div class="ov" style="left:24px;top:22px"><div style="font:900 30px Inter;letter-spacing:.5px">COMO CRESCE A BASE DA SCHMID:</div><div style="font:800 20px Inter;margin-top:10px;line-height:1.5">› Claude escreve<br>› Codex revisa</div></div>`);
let fanL = null, fanK = '', finals = [], prog = 0;
const build = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const g = c.getContext('2d'); finals = []; const x0 = w * .42, y0 = h * .62; g.globalCompositeOperation = 'lighter';
  for (let k = 0; k < 360; k++) { let y = y0; g.beginPath(); g.moveTo(x0, y); for (let x = x0; x < w * .97; x += 3) { y += G() * 3.2 - .55; g.lineTo(x, y); } finals.push(y); const f = (y0 - y) / (h * .5); g.strokeStyle = `hsla(${330 + f * 50},90%,${58 + f * 10}%,.11)`; g.lineWidth = 1.2; g.stroke(); } return c; };
W.anim(B.m, (g, w, h, t, dt) => { const k = `${w}x${h}`; if (k !== fanK) { fanK = k; fanL = build(w, h); } prog = Math.min(1.25, prog + dt / 6); if (prog >= 1.25) prog = 0; const x0 = w * .42, y0 = h * .62;
  g.save(); g.beginPath(); g.rect(0, 0, x0 + (w - x0) * Math.min(1, prog), h); g.clip(); g.drawImage(fanL, 0, 0, w, h); g.restore();
  g.strokeStyle = 'rgba(255,255,255,.18)'; g.lineWidth = 14; let y = y0; g.beginPath(); for (let x = x0, i = 0; x > w * .04; x -= 3, i++) { const yy = y0 + Math.sin(i * .9) * 6 + Math.sin(i * .13) * 10 + i * .15; i ? g.lineTo(x, yy) : g.moveTo(x, yy); } g.stroke();
  g.strokeStyle = '#ffffff'; g.lineWidth = 1.6; g.beginPath(); for (let x = x0, i = 0; x > w * .04; x -= 3, i++) { const yy = y0 + Math.sin(i * .9) * 6 + Math.sin(i * .13) * 10 + i * .15 + Math.sin(i * 2.7 + t * 6) * .8; i ? g.lineTo(x, yy) : g.moveTo(x, yy); } g.stroke();
  g.fillStyle = '#fff'; g.font = '700 11px JetBrains Mono'; g.fillText('HOJE · 412 notas', x0 - 60, y0 + 28); g.fillStyle = 'rgba(255,255,255,.5)'; g.fillRect(x0, 0, 1, h); }, { fast: true });
W.anim(B.s, (g, w, h) => { if (!finals.length) return; const n = 40, mn = Math.min(...finals), mx = Math.max(...finals), bins = new Array(n).fill(0); finals.forEach(f => bins[Math.min(n - 1, Math.floor((f - mn) / (mx - mn) * n))]++); const bm = Math.max(...bins), hb = (mx - mn) / n;
  bins.forEach((b, i) => { const y = mn + i * hb, l = b / bm * (w - 30) * Math.min(1, prog); g.fillStyle = `hsla(${380 - i / n * 70},85%,60%,.9)`; g.fillRect(4, y, l, hb - 1); });
  g.strokeStyle = '#fff'; g.lineWidth = 1.4; g.beginPath(); bins.forEach((b, i) => { const y = mn + (i + .5) * hb, l = b / bm * (w - 30) * Math.min(1, prog); i ? g.lineTo(4 + l, y) : g.moveTo(4 + l, y); }); g.stroke(); });
B.k.classList.add('pad'); B.k.style.display = 'grid'; B.k.style.gridTemplateColumns = 'repeat(4,1fr)'; B.k.innerHTML = [['P10 · 90 dias', '486 notas', '#ff5d8f'], ['P50 · 90 dias', '612 notas', '#fb923c'], ['P90 · 90 dias', '771 notas', '#facc15'], ['perguntas respondidas', '+3.4k', '#3ee0a1']].map(([a, b, c]) => `<div><div class="lb">${a}</div><div style="font:800 28px JetBrains Mono;color:${c}">${b}</div></div>`).join('');
