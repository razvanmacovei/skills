/* Screens of the product, drawn on a canvas in css pixels: sharp at every zoom, and every value can be animated */
import { THREE, clamp, lerp, E } from './engine.js';
import { drawIcon } from './icons.js';
import { product } from './product.js';
export const C = { card: '#0b0b0d', fill: 'rgba(255,255,255,.055)', press: 'rgba(255,255,255,.09)', line: 'rgba(255,255,255,.06)', t1: '#f5f5f7', t2: '#a1a1a6', t3: '#8e8e93', accent: product.colors.accent, onAccent: '#ffffff', ok: '#6fd087', warn: '#e6ac3d', bad: '#ff6b6b', ...product.colors.ui };
const veil = (hex, a) => { const n = parseInt(hex.slice(1), 16); return 'rgba(' + (n >> 16) + ',' + (n >> 8 & 255) + ',' + (n & 255) + ',' + a + ')'; };

export class Ink {
  constructor(x) { this.x = x; }
  rect(x, y, w, h, r, fill, stroke, lw = 1) { const c = this.x; c.beginPath(); c.roundRect(x, y, w, h, r); if (fill) { c.fillStyle = fill; c.fill(); } if (stroke) { c.strokeStyle = stroke; c.lineWidth = lw; c.stroke(); } return this; }
  font(s, size, weight, mono) { return weight + ' ' + size + 'px ' + (mono ? 'Mono' : /\d/.test(s) ? 'UINum' : 'UI'); }
  width(s, size, weight = 400, mono) { this.x.font = this.font(s, size, weight, mono); return this.x.measureText(s).width; }
  /* y is the middle of the line; returns the width */
  text(s, x, y, { size = 14, weight = 400, color = C.t1, align = 'left', mono = false } = {}) { const c = this.x; c.save(); c.font = this.font(s, size, weight, mono); c.fillStyle = color; c.textAlign = align; c.textBaseline = 'middle'; c.fillText(s, x, y + size * .04); const w = c.measureText(s).width; c.restore(); return w; }
  icon(name, x, y, size = 16, color = C.t2, width = 1.9, turn = 0) { drawIcon(this.x, name, x, y, size, color, width, turn); return this; }
  line(x, y, w, color = C.line) { this.x.fillStyle = color; this.x.fillRect(x, y, w, 1); return this; }
  bar(x, y, w, h, v, color = C.t1) { this.rect(x, y, w, h, h / 2, C.press); if (v > .002) this.rect(x, y, Math.max(h, w * clamp(v)), h, h / 2, color); return this; }
  /* black glass: no border, a soft reflection from the upper left and a breath of the accent at the bottom */
  glass(x, y, w, h, r = 14) { const c = this.x; c.save(); c.beginPath(); c.roundRect(x, y, w, h, r); c.clip(); c.fillStyle = C.card; c.fillRect(x, y, w, h);
    const a = c.createLinearGradient(x, y, x + w * .62, y + h * 1.05); a.addColorStop(0, 'rgba(255,255,255,.085)'); a.addColorStop(.28, 'rgba(255,255,255,.034)'); a.addColorStop(.6, 'rgba(255,255,255,.008)'); a.addColorStop(1, 'rgba(255,255,255,0)'); c.fillStyle = a; c.fillRect(x, y, w, h);
    const b = c.createRadialGradient(x + w * .8, y + h * 1.25, 0, x + w * .8, y + h * 1.25, Math.hypot(w, h) * .6); b.addColorStop(0, veil(C.accent, .08)); b.addColorStop(1, veil(C.accent, 0)); c.fillStyle = b; c.fillRect(x, y, w, h); c.restore(); return this; }
  /* a small pill; tone: ok, warn, bad or none. It ends at x when align is right. pop 0..1: it just arrived */
  chip(s, x, y, tone, { size = 12.5, align = 'left', icon, turn = 0, pop = 1 } = {}) { const color = C[tone] ?? C.t2, w = this.width(s, size, 500) + size * (icon ? 2.9 : 1.6), h = size * 1.9, c = this.x; c.save(); c.translate((align === 'right' ? x - w : x) + w / 2, y); const k = lerp(.7, 1, E.back(clamp(pop))); c.scale(k, k); c.translate(-w / 2, 0); this.rect(0, -h / 2, w, h, h / 2, C[tone] ? veil(color, .15) : C.press); if (icon) this.icon(icon, size * .7, -size * .55, size * 1.1, color, 2.4, turn); this.text(s, size * (icon ? 2.1 : .8), 0, { size, weight: 500, color }); c.restore(); return w; }
  /* press 0..1 while it is pushed, on 0..1: may it be pushed at all */
  button(s, x, y, { size = 14, main = true, press = 0, on = 1, align = 'left' } = {}) { const w = this.width(s, size, 500) + size * 2.6, h = size * 2.5, c = this.x; c.save(); c.translate((align === 'right' ? x - w : x) + w / 2, y); c.scale(1 - .05 * press, 1 - .05 * press); c.globalAlpha *= lerp(.38, 1, clamp(on)); this.rect(-w / 2, -h / 2, w, h, h * .24, main ? C.accent : C.press); if (press > .02) this.rect(-w / 2 - 5, -h / 2 - 5, w + 10, h + 10, h * .34, null, 'rgba(255,255,255,' + .5 * press + ')', 2); this.text(s, 0, 0, { size, weight: 500, align: 'center', color: main ? C.onAccent : C.t1 }); c.restore(); return w; }
  tick(x, y, v, size = 16) { const c = this.x; this.rect(x, y - size / 2, size, size, size * .28, 'rgba(255,255,255,.10)'); if (v > 0) { c.save(); c.globalAlpha *= clamp(v * 2); c.translate(x + size / 2, y); const k = .7 + .3 * E.back(clamp(v)); c.scale(k, k); this.rect(-size / 2, -size / 2, size, size, size * .28, C.accent); this.icon('check', -size * .4, -size * .4, size * .8, C.onAccent, 3.4); c.restore(); } return this; }
  pointer(x, y, press = 0, size = 1.1) { const c = this.x; c.save(); c.translate(x, y); c.scale(size - .1 * press, size - .1 * press); c.beginPath(); [[0, 0], [0, 17], [4, 13.4], [6.8, 19.6], [9.6, 18.4], [6.9, 12.4], [12, 12.2]].forEach(([a, b], i) => (i ? c.lineTo(a, b) : c.moveTo(a, b))); c.closePath(); c.fillStyle = '#000'; c.strokeStyle = '#fff'; c.lineWidth = 1.5; c.lineJoin = 'round'; c.stroke(); c.fill(); c.restore(); return this; }
}

/* A canvas as a thing in the picture. draw(ink, state) is called by paint(state), once per frame. sharp: pixels of the canvas per unit.
   Put panel.mesh into an overlay and scale it; for a zoom of 3 use sharp 4 */
export class Panel {
  constructor(w, h, draw, { sharp = 3, radius = 16, layer = 5 } = {}) {
    const c = document.createElement('canvas'); c.style.cssText = 'position:absolute;left:-9999px;top:0;-webkit-font-smoothing:antialiased'; document.body.append(c); // only a canvas that is in the page gets thin letters
    c.width = Math.round(w * sharp); c.height = Math.round(h * sharp); Object.assign(this, { w, h, draw, sharp, radius, x: c.getContext('2d') }); this.ink = new Ink(this.x);
    const t = this.texture = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 16; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter;
    this.mat = new THREE.MeshBasicMaterial({ map: t, transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide, fog: false }); this.mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), this.mat); this.mesh.renderOrder = layer;
  }
  paint(state) { const x = this.x; x.setTransform(this.sharp, 0, 0, this.sharp, 0, 0); x.clearRect(0, 0, this.w, this.h); x.save(); x.beginPath(); x.roundRect(.5, .5, this.w - 1, this.h - 1, this.radius); x.clip(); this.draw(this.ink, state ?? {}); x.restore(); this.texture.needsUpdate = true; return this; }
}
/* A label for the picture: a pill with a dot, or with an icon on a disc */
export function tag(s, { size = 36, dot, icon, disc = C.accent } = {}) {
  const probe = new Ink(document.createElement('canvas').getContext('2d')), lead = icon ? size * 1.42 : dot ? size * .95 : 0, w = probe.width(s, size, 500) + size * 1.9 + lead, h = size * 2;
  const p = new Panel(w, h, k => { k.rect(0, 0, w, h, h / 2, '#151517'); if (icon) { const r = size * .56, cx = size * .68 + r; k.x.fillStyle = disc; k.x.beginPath(); k.x.arc(cx, h / 2, r, 0, 7); k.x.fill(); k.icon(icon, cx - size * .36, h / 2 - size * .36, size * .72, '#fff', 3.4); } else if (dot) { k.x.fillStyle = dot; k.x.beginPath(); k.x.arc(size * 1.15, h / 2, size * .2, 0, 7); k.x.fill(); } k.text(s, size * .95 + lead, h / 2, { size, weight: 500, color: '#e4e4e8' }); }, { sharp: 2.4, radius: h / 2, layer: 9 });
  p.paint(); return p;
}
