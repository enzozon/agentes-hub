// Fumaça das 10 páginas do painel: Chrome headless novo por página (reusar aba degrada fps).
// node painel/tests/smoke.mjs [--live] [--base http://127.0.0.1:8788] [--secs 5] [--only id,id] [--out <dir>]
// Requer Node >= 22, Chrome no Windows, painel no ar e notebook na tomada (bateria limita a 30 fps).
import { spawn } from 'node:child_process';
import { writeFileSync, mkdirSync, rmSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const IDS = ['01-maelstrom', '02-cerebro', '03-hawkes', '14-orquestrador', '19-mostrador', '20-auditoria', '21-contrato', '22-corrente', '23-poderes', '25-leque'];
const argv = process.argv.slice(2), opt = (k, d) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : d; };
const only = opt('--only', ''), live = argv.includes('--live'), base = opt('--base', 'http://127.0.0.1:8788'), secs = +opt('--secs', 5);
const out = opt('--out', mkdtempSync(join(tmpdir(), 'painel-smoke-'))); mkdirSync(out, { recursive: true });
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function one(pid, port) {
  const prof = join(out, `prof-${port}`);
  const proc = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${prof}`, '--ignore-gpu-blocklist', '--disable-features=BatterySaverModeAvailable,HighEfficiencyModeAvailable', '--disable-renderer-backgrounding', '--disable-background-timer-throttling', 'about:blank'], { stdio: 'ignore' });
  let ws, id = 0; const pend = new Map(), logs = [];
  const send = (m, p = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p })); });
  const ev = async e => (await send('Runtime.evaluate', { expression: e, returnByValue: true })).result?.value;
  try {
    let u; for (let i = 0; i < 60 && !u; i++) { try { u = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === 'page')?.webSocketDebuggerUrl; } catch { } await sleep(250); }
    ws = new WebSocket(u); await new Promise(r => ws.onopen = r);
    ws.onmessage = m => {
      const d = JSON.parse(m.data); if (d.id && pend.has(d.id)) { pend.get(d.id)(d.result || d); pend.delete(d.id); }
      if (d.method === 'Runtime.exceptionThrown') logs.push('EXC ' + (d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text).slice(0, 300));
      if (d.method === 'Runtime.consoleAPICalled' && d.params.type === 'error') logs.push('ERR ' + d.params.args.map(a => a.value ?? a.description).join(' ').slice(0, 300));
      if (d.method === 'Log.entryAdded' && d.params.entry.level === 'error') logs.push('LOG ' + d.params.entry.text.slice(0, 300) + ' ' + (d.params.entry.url || ''));
    };
    await send('Runtime.enable'); await send('Log.enable'); await send('Page.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: 1600, height: 1000, deviceScaleFactor: 1, mobile: false });
    await send('Page.navigate', { url: `${base}/page.html?id=${pid}${live ? '&src=live' : ''}` });
    await sleep(2500); await ev('window.__fpsHist=[]'); await sleep(secs * 1000);
    const a = JSON.parse(await ev('JSON.stringify(window.__fpsHist||[])') || '[]');
    const fps = a.length ? a.reduce((s, x) => s + x.fps, 0) / a.length : 0, p95 = a.length ? Math.max(...a.map(x => x.p95)) : 0;
    const h = await ev('document.body.scrollHeight') || 1000;
    const p = await send('Page.captureScreenshot', { format: 'jpeg', quality: 72, captureBeyondViewport: true, clip: { x: 0, y: 0, width: 1600, height: h, scale: 1 } });
    writeFileSync(join(out, `${pid}${live ? '-live' : ''}.jpg`), Buffer.from(p.data, 'base64'));
    const errs = [...new Set(logs)];
    console.log(`${pid} fps=${fps.toFixed(1)} p95=${p95.toFixed(1)} erros=${errs.length}`);
    errs.slice(0, 3).forEach(e => console.log('  ' + e));
    return fps >= 50 && !errs.length && a.length > 0;
  } catch (e) { console.log(`${pid} fps=0 p95=0 erros=1\n  ${e.message}`); return false; }
  finally { try { ws?.close(); } catch { } proc.kill(); await sleep(800); try { rmSync(prof, { recursive: true, force: true }); } catch { } }
}
let port = 9400, ok = true; for (const pid of IDS.filter(i => !only || only.split(',').includes(i))) ok = (await one(pid, port++)) && ok;
console.log(`screenshots: ${out}`); process.exit(ok ? 0 : 1);
