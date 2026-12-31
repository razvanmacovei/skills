/* Letters as real shapes: sharp at every size, and each one can move by itself */
import { THREE, srgb } from './engine.js';
import * as opentype from 'opentype.js';
import { SVGLoader } from 'three/addons/loaders/SVGLoader.js';

/* The headline font needs one static .ttf per weight. From a variable font:
   .venv/bin/pip install fonttools && .venv/bin/fonttools varLib.instancer Font.ttf wght=600 -o fonts/<name>/600.ttf */
const HEADLINE = { 500: '/fonts/manrope/m500.ttf', 600: '/fonts/manrope/m600.ttf', 700: '/fonts/manrope/m700.ttf' };
const SCREEN = [['UI', '/fonts/inter/inter.woff2', { weight: '100 900' }], ['UINum', '/fonts/inter/inter.woff2', { weight: '100 900', featureSettings: '"tnum"' }], ['Mono', '/fonts/jetbrains-mono/jetbrains-mono.woff2', { weight: '100 800' }]];
const FONTS = {};
export async function loadFonts() {
  for (const w in HEADLINE) FONTS[w] = opentype.parse(await (await fetch(HEADLINE[w])).arrayBuffer());
  for (const [family, url, d] of SCREEN) { const f = new FontFace(family, 'url(' + url + ')', d); await f.load(); document.fonts.add(f); }
  await document.fonts.ready;
}

/* which outline is a letter and which is a hole in it, for every kind of font */
function toShapes(paths) {
  const area = p => { let a = 0; for (let i = 0, j = p.length - 1; i < p.length; j = i++) a += p[j].x * p[i].y - p[i].x * p[j].y; return Math.abs(a); };
  const inside = (q, p) => { let c = false; for (let i = 0, j = p.length - 1; i < p.length; j = i++) if ((p[i].y > q.y) !== (p[j].y > q.y) && q.x < (p[j].x - p[i].x) * (q.y - p[i].y) / (p[j].y - p[i].y) + p[i].x) c = !c; return c; };
  const out = [];
  for (const { p, pts } of paths.filter(p => p.curves.length).map(p => ({ p, pts: p.getPoints(24) })).sort((a, b) => area(b.pts) - area(a.pts))) {
    const around = out.filter(o => inside(pts[0], o.pts)), into = around.length % 2 ? around.at(-1).s : null, s = into ? new THREE.Path() : new THREE.Shape();
    s.curves = p.curves; s.currentPoint = p.currentPoint; if (into) into.holes.push(s); else out.push({ s, pts });
  }
  return out.map(o => o.s);
}
const cache = new Map();
function glyph(weight, g) {
  const key = weight + ':' + g.index; if (cache.has(key)) return cache.get(key); const sp = new THREE.ShapePath();
  for (const c of g.getPath(0, 0, 1000).commands) { if (c.type === 'M') sp.moveTo(c.x, -c.y); else if (c.type === 'L') sp.lineTo(c.x, -c.y); else if (c.type === 'C') sp.bezierCurveTo(c.x1, -c.y1, c.x2, -c.y2, c.x, -c.y); else if (c.type === 'Q') sp.quadraticCurveTo(c.x1, -c.y1, c.x, -c.y); }
  const shapes = toShapes(sp.subPaths), geo = shapes.length ? new THREE.ShapeGeometry(shapes, 20) : new THREE.BufferGeometry(); cache.set(key, geo); return geo;
}

/* One line of type. Its origin is the middle of its capitals. userData.letters: [{ pivot, mesh, char, word, i }] */
export function type(text, { size = 200, weight = 600, tracking = -.04, color = '#f5f5f7', stop = null, align = 'center' } = {}) {
  const font = FONTS[weight], G = new THREE.Group(), em = size / font.unitsPerEm, cap = font.tables.os2.sCapHeight * em, chars = [...text], glyphs = chars.map(c => font.charToGlyph(c)), letters = []; let x = 0, word = 0;
  glyphs.forEach((g, i) => {
    if (i) x += font.getKerningValue(glyphs[i - 1], g) * em; const adv = g.advanceWidth * em;
    if (chars[i] === ' ') { word++; x += adv + tracking * size * .25; return; }
    const mesh = new THREE.Mesh(glyph(weight, g), new THREE.MeshBasicMaterial({ color: srgb(stop && /[.?!]/.test(chars[i]) ? stop : color), fog: false, transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide }));
    const pivot = new THREE.Group(); mesh.position.set(-adv / 2, -cap / 2, 0); mesh.scale.setScalar(size / 1000); mesh.renderOrder = 10; pivot.add(mesh);
    letters.push({ pivot, mesh, x: x + adv / 2, char: chars[i], word, i: letters.length }); G.add(pivot); x += adv + tracking * size;
  });
  const width = x - tracking * size, off = align === 'center' ? -width / 2 : align === 'right' ? -width : 0; letters.forEach(l => { l.pivot.position.x = l.x += off; });
  G.userData = { letters, width, cap, size, words: word + 1 };
  G.setOpacity = o => { letters.forEach(l => { l.mesh.material.opacity = o; }); G.visible = o > .001; return G; };
  G.setColor = c => { const k = c.isColor ? c : srgb(c); letters.forEach(l => l.mesh.material.color.copy(k)); return G; };
  G.clip = planes => { letters.forEach(l => { l.mesh.material.clippingPlanes = planes; }); return G; };
  return G;
}
/* The same, made smaller when it is too wide */
export const fit = (text, o = {}, max = 1570) => { const t = type(text, o); return t.userData.width > max ? type(text, { ...o, size: (o.size ?? 200) * max / t.userData.width }) : t; };

/* A logo from the d="..." of its svg paths. box: width of the viewBox. Its origin is its middle, H units tall.
   fill: one colour, or [top, bottom]. Uniforms in .mat: gain (brighter), sweep (-.3 to 1.3: a light that crosses it), shine (how strong that light is; .3 for a full, simple shape), alpha */
export function mark({ box, height = box, paths }, H = 300, fill = '#ffffff') {
  const [a, b] = Array.isArray(fill) ? fill : [fill, fill], G = new THREE.Group(), k = H / height;
  const mat = new THREE.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, side: THREE.DoubleSide, uniforms: { a: { value: srgb(a) }, b: { value: srgb(b) }, h: { value: height }, alpha: { value: 1 }, gain: { value: 1 }, sweep: { value: -1 }, shine: { value: .8 } },
    vertexShader: 'varying vec2 p; void main(){ p = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
    fragmentShader: 'varying vec2 p; uniform vec3 a, b; uniform float h, alpha, gain, sweep, shine; void main(){ vec3 c = mix(a, b, clamp(p.y / h, 0., 1.)) * gain; float s = (p.x * .55 + p.y * .35) / h - sweep; c += vec3(shine) * exp(-s * s * 120.); gl_FragColor = vec4(c, alpha); }' });
  for (const d of paths) for (const p of new SVGLoader().parse('<svg xmlns="http://www.w3.org/2000/svg"><path d="' + d + '"/></svg>').paths) for (const s of p.toShapes()) { const m = new THREE.Mesh(new THREE.ShapeGeometry(s, 40), mat); m.scale.set(k, -k, k); m.position.set(-box / 2 * k, height / 2 * k, 0); m.renderOrder = 6; G.add(m); }
  G.mat = Object.fromEntries(Object.entries(mat.uniforms)); G.width = box * k; return G;
}
