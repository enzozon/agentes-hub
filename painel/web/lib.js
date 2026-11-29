// Biblioteca compartilhada dos protótipos 3D (descartável).
import * as THREE from 'three';
export { THREE };

// ---------- dados fictícios (só nomes institucionais) ----------
export const TYPES = {
  seguradora: { c: '#f5b84a', l: 'Seguradoras', i: 'building' },
  produto:    { c: '#3ee0a1', l: 'Produtos',    i: 'box' },
  regra:      { c: '#ff6b6b', l: 'Regras',      i: 'scale' },
  processo:   { c: '#5aa9ff', l: 'Processos',   i: 'flow' },
  conceito:   { c: '#cfd6e2', l: 'Conceitos',   i: 'book' },
  corretora:  { c: '#f472b6', l: 'Corretoras',  i: 'users' },
  faq:        { c: '#facc15', l: 'FAQ',         i: 'help' },
  moc:        { c: '#ffffff', l: 'MOCs',        i: 'map' },
};
export const ORD = Object.keys(TYPES), ORD7 = ORD.filter(t => t !== 'moc');
const N = {
  seguradora: ['porto', 'allianz', 'tokio-marine', 'bradesco-seguros', 'sulamerica', 'hdi', 'mapfre', 'yelum', 'azul'],
  produto: ['auto-porto', 'auto-allianz', 'auto-tokio', 'auto-hdi', 'residencial-porto', 'residencial-allianz', 'residencial-tokio', 'vida-porto', 'vida-sulamerica', 'vida-tokio', 'rc-profissional-hdi', 'garantia-judicial-tokio', 'auto-mapfre', 'auto-yelum', 'auto-azul', 'residencial-mapfre'],
  regra: ['vistoria-previa-auto', 'franquia-reduzida', 'aceitacao-residencial', 'perfil-condutor', 'bonus-transferencia', 'documentos-sinistro', 'limite-is-vida', 'idade-veiculo', 'rastreador-obrigatorio', 'cep-restrito', 'carencia-vida', 'renovacao-automatica', 'blindado-aceitacao', 'uso-aplicativo', 'desconto-garagem'],
  processo: ['cotacao', 'emissao', 'endosso', 'sinistro-auto', 'renovacao', 'cancelamento', 'vistoria', 'segunda-via-boleto', 'troca-de-veiculo', 'inclusao-condutor'],
  conceito: ['franquia', 'premio', 'importancia-segurada', 'bonus', 'sinistralidade', 'apolice', 'carencia', 'indenizacao', 'corretagem', 'co-seguro', 'resseguro', 'perda-total', 'valor-fipe', 'agravamento'],
  corretora: ['parceira-norte', 'parceira-sul', 'parceira-centro', 'parceira-litoral', 'parceira-interior'],
  faq: ['como-pedir-vistoria', 'prazo-de-emissao', 'quem-aceita-uber', 'franquia-reduzida-vale', 'troca-de-veiculo-faq', 'bonus-de-outra-cia', 'blindado-quem-aceita', 'segunda-via-rapida'],
  moc: ['Home', 'MOC-auto', 'MOC-residencial', 'MOC-vida', 'MOC-seguradoras'],
};
export const NAMES = N;
export const notes = [];
ORD.forEach(t => N[t].forEach(n => notes.push({ id: notes.length, t, n })));
export const byName = n => notes.find(x => x.n === n);
export const AGENTS = [
  { n: 'claude', c: '#f5b84a', i: 'spark' },
  { n: 'codex', c: '#5aa9ff', i: 'terminal' },
  { n: 'agy', c: '#f472b6', i: 'rocket' },
];
export const QS = [
  { q: 'Cliente quer seguro auto e é motorista de aplicativo. Quem aceita?', h: ['quem-aceita-uber', 'uso-aplicativo', 'perfil-condutor', 'allianz', 'MOC-auto'], a: 'Duas seguradoras aceitam uso por aplicativo; declare no perfil do condutor. Lista completa na FAQ.' },
  { q: 'Qual a franquia reduzida da Porto no auto?', h: ['franquia-reduzida', 'porto', 'auto-porto', 'franquia', 'franquia-reduzida-vale'], a: 'Existe no auto; vale a pena para carro novo. Condições e exceções na regra de franquia reduzida.' },
  { q: 'Como peço vistoria prévia para um carro usado?', h: ['como-pedir-vistoria', 'vistoria', 'vistoria-previa-auto', 'cotacao', 'idade-veiculo'], a: 'Três passos: cotar, agendar no portal e enviar fotos. Carro com mais de 10 anos sempre exige vistoria.' },
  { q: 'Carro blindado: quem aceita e como fica a franquia?', h: ['blindado-quem-aceita', 'blindado-aceitacao', 'tokio-marine', 'franquia', 'agravamento'], a: 'Aceito por duas companhias, com franquia majorada e blindagem declarada na proposta.' },
];

// ---------- utilidades ----------
let seed = 7;
export const R = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
export const G = () => { let u = 0, v = 0; while (!u) u = R(); while (!v) v = R(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(6.2832 * v); };
export const pick = a => a[Math.floor(R() * a.length)];
export const col = h => new THREE.Color(h);
export const tc = t => TYPES[t].c;
export function fib(n, r = 1) { // pontos uniformes numa esfera
  const out = []; const ga = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < n; i++) { const y = 1 - (i / (n - 1)) * 2, rr = Math.sqrt(1 - y * y), a = ga * i; out.push(new THREE.Vector3(Math.cos(a) * rr * r, y * r, Math.sin(a) * rr * r)); }
  return out;
}

// ---------- ícones (viewBox 24, traço) ----------
export const ICONS = {
  building: 'M4 21V5l8-3 8 3v16M9 21v-4h6v4M8 8h2M14 8h2M8 12h2M14 12h2M2 21h20',
  box: 'M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10',
  scale: 'M12 3v18M7 21h10M4 7h16M7 7 4 14h6zM17 7l-3 7h6z',
  flow: 'M4 4h6v6H4zM14 14h6v6h-6zM7 10v4a3 3 0 0 0 3 3h4',
  book: 'M4 5a2 2 0 0 1 2-2h14v16H6a2 2 0 0 0-2 2zM4 19V5M8 7h8M8 11h6',
  users: 'M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM16 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2 20a6 6 0 0 1 12 0M10 20a6 6 0 0 1 12 0',
  help: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.7v1M12 18h.01',
  map: 'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15M15 6v15',
  spark: 'M12 2v20M2 12h20M5 5l14 14M19 5 5 19',
  terminal: 'M3 4h18v16H3zM7 9l3 3-3 3M13 15h4',
  rocket: 'M12 2c4 3 5 8 3 13H9C7 10 8 5 12 2zM9 15l-3 4M15 15l3 4M12 8h.01',
  search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3',
  file: 'M14 2H6v20h12V6zM14 2v4h4M9 13h6M9 17h6',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4',
  send: 'M22 2 11 13M22 2l-7 20-4-9-9-4z',
  inbox: 'M22 12h-6l-2 3h-4l-2-3H2M5 5h14l3 7v7H2v-7z',
  git: 'M6 3v12M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 9a9 9 0 0 1-9 9',
  brain: 'M9 3a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 3 3V3zM15 3a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-3 3V3z',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2',
  check: 'M20 6 9 17l-5-5',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  lock: 'M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4',
  chat: 'M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z',
  tag: 'M20 12l-8 8-9-9V3h8zM7 7h.01',
  chart: 'M3 3v18h18M7 15l4-4 3 3 5-6',
  globe: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM2 12h20M12 2a15 15 0 0 1 0 20M12 2a15 15 0 0 0 0 20',
};
export const svg = (name, color = 'currentColor', s = 14, w = 1.8) =>
  `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:-2px;flex:none"><path d="${ICONS[name]}"/></svg>`;

const texCache = {};
export function glowTex(color = '#ffffff') {
  const k = 'g' + color; if (texCache[k]) return texCache[k];
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  gr.addColorStop(0, color); gr.addColorStop(.15, color + 'dd'); gr.addColorStop(.4, color + '44'); gr.addColorStop(1, color + '00');
  g.fillStyle = gr; g.fillRect(0, 0, 128, 128);
  return texCache[k] = new THREE.CanvasTexture(c);
}
export function iconTex(name, color, { bg = '#0b0d11', ring = true, glow = true } = {}) {
  const k = 'i' + name + color + bg + ring + glow; if (texCache[k]) return texCache[k];
  const c = document.createElement('canvas'); c.width = c.height = 128; const g = c.getContext('2d');
  if (glow) { const gr = g.createRadialGradient(64, 64, 20, 64, 64, 64); gr.addColorStop(0, color + '66'); gr.addColorStop(1, color + '00'); g.fillStyle = gr; g.fillRect(0, 0, 128, 128); }
  if (bg) { g.fillStyle = bg; g.beginPath(); g.arc(64, 64, 34, 0, 6.283); g.fill(); }
  if (ring) { g.strokeStyle = color; g.lineWidth = 3; g.beginPath(); g.arc(64, 64, 34, 0, 6.283); g.stroke(); }
  g.save(); g.translate(64 - 24, 64 - 24); g.scale(2, 2); g.strokeStyle = color; g.lineWidth = 1.8; g.lineCap = 'round'; g.lineJoin = 'round';
  g.stroke(new Path2D(ICONS[name])); g.restore();
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return texCache[k] = t;
}
export function iconSprite(name, color, size = .5, opts) {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: iconTex(name, color, opts), transparent: true, depthWrite: false }));
  s.scale.setScalar(size); return s;
}
export function glowSprite(color, size = 1, op = 1) {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex(color), blending: THREE.AdditiveBlending, transparent: true, depthWrite: false, opacity: op }));
  s.scale.setScalar(size); return s;
}
// cartão de texto (canvas → sprite), redesenhável
export function card({ w = 256, h = 140, title = '', lines = [], color = '#9aa0a8', bg = 'rgba(6,7,9,.92)', font = 13, light = false } = {}) {
  const c = document.createElement('canvas'); c.width = w * 2; c.height = h * 2; const g = c.getContext('2d'); g.scale(2, 2);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
  const draw = (o = {}) => {
    const T = o.title ?? title, L = o.lines ?? lines, C = o.color ?? color, on = o.on || 0;
    g.clearRect(0, 0, w, h); g.fillStyle = o.bg ?? bg; g.fillRect(1, 1, w - 2, h - 2);
    g.strokeStyle = C; g.lineWidth = on ? 3 : 1.2; g.strokeRect(1.5, 1.5, w - 3, h - 3);
    if (T) { g.fillStyle = C; g.fillRect(1, 1, w - 2, font + 10); g.fillStyle = light ? '#fff' : '#05060a'; g.font = `800 ${font}px "JetBrains Mono",monospace`; g.fillText(T, 8, font + 3); }
    g.fillStyle = light ? '#333' : (on ? '#ffffff' : '#c9ccd2'); g.font = `${font - 1}px "JetBrains Mono",monospace`;
    L.forEach((ln, i) => g.fillText(ln, 8, (T ? font + 12 : 6) + (i + 1) * (font + 4)));
    tex.needsUpdate = true;
  };
  draw(); sp.userData.draw = draw; sp.scale.set(w / 240, h / 240, 1); return sp;
}

// ---------- partículas e linhas ----------
const PVS = `
attribute vec3 aColor; attribute float aSize; attribute float aPhase; attribute vec4 aM;
uniform float uTime, uPix, uTw, uMode, uSpeed, uHotR; uniform vec3 uHot;
varying vec3 vC; varying float vA;
void main(){
  vec3 p = position;
  if(uMode==1.){ float k=fract(aM.y-uTime*aM.z*uSpeed); float a=aM.x+(1.-k)*2.6+aM.w; float r=.12+3.2*k; p=vec3(cos(a)*r,position.y*(.3+k),sin(a)*r); }
  else if(uMode==2.){ float u=aM.x+uTime*aM.z*uSpeed; float v=aM.y+uTime*aM.z*uSpeed*1.7; float Rr=aM.w, rr=position.x; p=vec3((Rr+rr*cos(v))*cos(u), rr*sin(v)*position.z, (Rr+rr*cos(v))*sin(u)); }
  else if(uMode==3.){ float a=aM.x+uTime*aM.z*uSpeed; p=vec3(cos(a)*aM.y, aM.w, sin(a)*aM.y); }
  else if(uMode==4.){ p = position + vec3(0., sin(uTime*aM.z+aM.x)*aM.w, 0.); }
  vec4 mv=modelViewMatrix*vec4(p,1.);
  float tw=1.+uTw*sin(uTime*2.3+aPhase*6.2832);
  float hot = uHotR>0. ? smoothstep(uHotR,0.,distance(p,uHot)) : 0.;
  vC=aColor*(1.+hot*2.); vA=tw*(1.+hot);
  gl_PointSize=aSize*uPix*tw*(1.+hot*1.3)*(120./-mv.z);
  gl_Position=projectionMatrix*mv;
}`;
const PFS = `uniform float uI; varying vec3 vC; varying float vA;
void main(){ vec2 q=gl_PointCoord-.5; float d=length(q); if(d>.5) discard; float a=pow(1.-d*2.,1.7); float core=smoothstep(.16,0.,d);
 gl_FragColor=vec4(vC+core*.35, a*uI*min(vA,1.6)); }`;
export const UNI = { uTime: { value: 0 }, uPix: { value: 1 } }; // compartilhados
export class PB { // points builder
  constructor() { this.p = []; this.c = []; this.s = []; this.ph = []; this.m = []; }
  add(x, y, z, color, size = 1, m = [0, 0, 0, 0]) { const c = color.isColor ? color : col(color); this.p.push(x, y, z); this.c.push(c.r, c.g, c.b); this.s.push(size); this.ph.push(R()); this.m.push(...m); return this.p.length / 3 - 1; }
  build({ mode = 0, tw = .25, i = 1, speed = 1, blend = 'add' } = {}) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.p, 3));
    g.setAttribute('aColor', new THREE.Float32BufferAttribute(this.c, 3));
    g.setAttribute('aSize', new THREE.Float32BufferAttribute(this.s, 1));
    g.setAttribute('aPhase', new THREE.Float32BufferAttribute(this.ph, 1));
    g.setAttribute('aM', new THREE.Float32BufferAttribute(this.m, 4));
    const mat = new THREE.ShaderMaterial({
      vertexShader: PVS, fragmentShader: PFS, transparent: true, depthWrite: false,
      blending: blend === 'add' ? THREE.AdditiveBlending : THREE.NormalBlending,
      uniforms: { uTime: UNI.uTime, uPix: UNI.uPix, uTw: { value: tw }, uMode: { value: mode }, uSpeed: { value: speed }, uI: { value: i }, uHot: { value: new THREE.Vector3() }, uHotR: { value: 0 } },
    });
    const pts = new THREE.Points(g, mat); pts.frustumCulled = false; return pts;
  }
}
export class LB { // line segments builder
  constructor() { this.p = []; this.c = []; }
  add(a, b, color, alpha = 1) { const c = color.isColor ? color : col(color); this.p.push(a.x, a.y, a.z, b.x, b.y, b.z); this.c.push(c.r * alpha, c.g * alpha, c.b * alpha, c.r * alpha, c.g * alpha, c.b * alpha); }
  poly(pts, color, alpha = 1) { for (let i = 0; i < pts.length - 1; i++) this.add(pts[i], pts[i + 1], color, alpha); }
  build(op = 1, blend = 'add') {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.p, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(this.c, 3));
    const l = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: op, depthWrite: false, blending: blend === 'add' ? THREE.AdditiveBlending : THREE.NormalBlending }));
    l.frustumCulled = false; return l;
  }
}
// partículas correndo sobre curvas (CPU, barato até ~5k)
export class Flow {
  constructor(parent, curves, n, color, size = 1.2, speed = .35) {
    this.curves = curves.map(c => c.getPoints(40)); this.n = n; this.speed = speed;
    this.st = Array.from({ length: n }, () => ({ c: Math.floor(R() * curves.length), t: R(), v: .6 + R() * .8 }));
    const pb = new PB(); for (let i = 0; i < n; i++) pb.add(0, 0, 0, color, size);
    this.obj = pb.build({ tw: .1 }); parent.add(this.obj); this.pos = this.obj.geometry.attributes.position; this.only = null;
  }
  update(dt) {
    const a = this.pos.array;
    this.st.forEach((s, i) => {
      s.t += dt * this.speed * s.v;
      if (s.t > 1 || this.curves[s.c] === undefined) { s.t %= 1; s.c = this.only?.length ? pick(this.only) : Math.floor(R() * this.curves.length); }
      const P = this.curves[s.c], f = Math.max(0, Math.min(1, s.t || 0)) * (P.length - 1), k = Math.floor(f), r = f - k, p0 = P[k], p1 = P[Math.min(k + 1, P.length - 1)]; if (!p0) { s.t = 0; return; }
      a[i * 3] = p0.x + (p1.x - p0.x) * r; a[i * 3 + 1] = p0.y + (p1.y - p0.y) * r; a[i * 3 + 2] = p0.z + (p1.z - p0.z) * r;
    });
    this.pos.needsUpdate = true;
  }
}
export const bez = (a, b, lift = .4, side = 0) => {
  const m = a.clone().add(b).multiplyScalar(.5); const d = b.clone().sub(a).length();
  m.y += d * lift; if (side) m.add(new THREE.Vector3(-(b.z - a.z), 0, b.x - a.x).normalize().multiplyScalar(d * side));
  return new THREE.QuadraticBezierCurve3(a.clone(), m, b.clone());
};
// feixes efêmeros (agente → nota)
export class Beams {
  constructor(parent) { this.parent = parent; this.list = []; }
  fire(a, b, color, { lift = .35, side = .15, dur = 1.5 } = {}) {
    const cv = bez(a, b, lift, side), pts = cv.getPoints(48);
    const g = new THREE.BufferGeometry().setFromPoints(pts); g.setDrawRange(0, 0);
    const line = new THREE.Line(g, new THREE.LineBasicMaterial({ color, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 1 }));
    const pb = new PB(); for (let i = 0; i < 6; i++) pb.add(0, 0, 0, color, 2.2 - i * .25); const head = pb.build({ tw: 0 });
    this.parent.add(line, head); this.list.push({ line, head, pts, t: 0, dur });
  }
  update(dt) {
    for (let i = this.list.length - 1; i >= 0; i--) {
      const b = this.list[i]; b.t += dt / b.dur; const k = Math.min(1, b.t * 1.6);
      b.line.geometry.setDrawRange(0, Math.floor(k * 49)); b.line.material.opacity = Math.max(0, 1 - Math.max(0, b.t - .6) * 2.5);
      const a = b.head.geometry.attributes.position.array;
      for (let j = 0; j < 6; j++) { const q = Math.max(0, Math.min(1, ((b.t * 2.2 + j * .05) % 1))) * k, f = q * 48, p = b.pts[Math.floor(f)]; a[j * 3] = p.x; a[j * 3 + 1] = p.y; a[j * 3 + 2] = p.z; }
      b.head.geometry.attributes.position.needsUpdate = true; b.head.material.uniforms.uI.value = b.line.material.opacity;
      if (b.t > 1) { this.parent.remove(b.line, b.head); b.line.geometry.dispose(); b.head.geometry.dispose(); this.list.splice(i, 1); }
    }
  }
}
export class Pulses {
  constructor(parent) { this.parent = parent; this.list = []; }
  fire(p, color, size = .6) { const s = glowSprite(color, size); s.position.copy(p); this.parent.add(s); this.list.push({ s, t: 0, size }); }
  update(dt) { for (let i = this.list.length - 1; i >= 0; i--) { const q = this.list[i]; q.t += dt; q.s.scale.setScalar(q.size * (1 + q.t * 3)); q.s.material.opacity = Math.max(0, 1 - q.t); if (q.t > 1) { this.parent.remove(q.s); q.s.material.dispose(); this.list.splice(i, 1); } } }
}
