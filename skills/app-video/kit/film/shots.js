/* Shots on a grid of beats, and the few moves of type and screens that every film needs */
import { Engine, THREE, VW, VH, E, clamp, lerp, span, settle, srgb, V3 } from './engine.js';
import { loadFonts, fit } from './type.js';
import { product } from './product.js';
const q = new URLSearchParams(location.search), film = await (await fetch('/film.json')).json(), P = film.framesPerBeat, FPS = film.fps ?? 60;
/* --style cubes=glass,light=dim on the command line: how one scene is drawn in several ways to choose from */
export const style = Object.fromEntries((q.get('style') ?? '').split(',').filter(Boolean).map(s => s.split('=')));
export const BEAT = P / FPS; // seconds
await loadFonts();
const engine = new Engine(document.querySelector('canvas'), { scale: +(q.get('scale') ?? 1), samples: +(q.get('samples') ?? 16), fps: FPS });
export const renderer = engine.r;

/* shot(name, from, to, make): from and to are beats. make() builds the scene once and returns at(now), or { paint(now), at(now) }
   where paint runs once per frame, for panels. now = { t: seconds in this shot, b: beats in this shot, k: 0..1 }.
   at() is asked for moments between the frames: everything has to follow from now alone, chance comes from hash(n).
   fast: [[from, to]] in beats of the shot, where something crosses the picture quickly and needs more samples */
const shots = [];
export const shot = (name, from, to, make, { fast = [] } = {}) => { if (shots.some(s => s.name === name)) throw new Error('two shots are called ' + name); shots.push({ name, from, to, make, fast }); };

/* ---------- the flat layer: 1920 x 1080, the origin is the middle, y goes up ---------- */
export const overlay = (...things) => { const s = new THREE.Scene(); things.forEach(x => s.add(x.mesh ?? x)); return s; };
const dark = (frag, order) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({ transparent: true, depthTest: false, depthWrite: false, uniforms: { a: { value: .9 } }, vertexShader: 'varying vec2 v; void main(){ v = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }', fragmentShader: 'varying vec2 v; uniform float a; void main(){ ' + frag + ' }' })); m.renderOrder = order; m.set = k => { m.material.uniforms.a.value = k; m.visible = k > .001; return m; }; return m; };
/* darkness behind a headline at the top, so that nothing can be read through it */
export const shade = () => { const m = dark('gl_FragColor = vec4(0., 0., 0., a * smoothstep(.62, .92, v.y));', -1); m.scale.set(VW, VH, 1); return m; };
/* the same behind a line in the middle */
export const halo = (w, h = 420) => { const m = dark('vec2 q = abs(v * 2. - 1.); gl_FragColor = vec4(0., 0., 0., a * smoothstep(1., .45, q.x) * smoothstep(1., .25, q.y));', -1); m.scale.set(w, h, 1); return m; };
/* A headline. place: 'top' (all of them stand on one line, whatever their size), 'middle', or a y.
   line.play(now, from, to): the letters rise from behind an edge at from and fade before to, both in beats */
export function headline(text, { size = 190, place = 'top', color = product.colors.ink, stop = product.colors.stop, max } = {}) {
  const T = fit(text, { size, color, stop }, max), { letters, size: s } = T.userData, y = place === 'top' ? 340 + .358 * s : place === 'middle' ? 0 : place; T.position.y = y;
  T.play = (now, from = 0, to = Infinity) => { const t = (now.b - from) * BEAT; T.visible = t >= 0 && now.b < to; if (!T.visible) return T; let rest = true;
    letters.forEach(l => { const e = E.expo(clamp((t - l.word * .028 - l.i * .0035) / .32)); if (e < .999) rest = false; l.pivot.position.y = -(1 - e) * s * 1.25; });
    T.clip(rest ? [] : [new THREE.Plane(V3(0, 1, 0), -(y - s * .6))]); return T.setOpacity(to === Infinity ? 1 : 1 - span(now.b, to - .3, to)); };
  return T;
}
/* A shot of the product alone: a headline over a window that comes up and then moves slowly closer. state(now) goes to panel.paint */
export function screenShot(name, from, to, { panel, text, size = 180, state = () => ({}), scale = 2, push = .06, top = 266 }, more) {
  shot(name, from, to, () => { const P1 = panel(), line = headline(text, { size }), o = overlay(P1, line);
    return { paint: now => P1.paint(state(now)), at: now => { const e = settle((now.t + .03) / .42), s = scale + push * now.k; P1.mesh.scale.setScalar(s); P1.mesh.position.y = top - P1.h * s / 2 - (1 - e) * 260; P1.mat.opacity = clamp(.4 + now.t / .15); /* not from zero: the frame after the cut would be black */ line.play(now); return { overlay: o, bloom: 0 }; } }; }, more);
}

/* ---------- what the command line asks for ---------- */
/* watch(x): the check asks x.clash() at every frame of the shot in which x was made; it returns pairs [i, j] that are in one place. blocks() does this itself */
const crowds = new Set(); export const watch = b => { crowds.add(b); return b; };
export async function start() {
  shots.sort((a, b) => a.from - b.from); if (!shots.length) throw new Error('no shots in film/scenes.js');
  shots.forEach((s, i) => { const next = shots[i + 1]?.from ?? film.beats; if (s.to !== next) throw new Error('shot ' + s.name + ' ends at beat ' + s.to + ', but what follows starts at ' + next); });
  if (shots[0].from !== 0) throw new Error('the film has to start at beat 0');
  for (const s of shots) { const before = crowds.size, r = await s.make(); s.at = r.at ?? r; s.paint = r.paint; s.crowds = [...crowds].slice(before); s.first = Math.round(s.from * P); s.end = Math.round(s.to * P); }
  const find = f => shots.findLast(s => f >= s.first) ?? shots[0], now = (s, f) => { const t = Math.min(f, s.end) - s.first; return { t: t / FPS, b: t / P, k: t / (s.end - s.first) }; }; let cur;
  const reel = { before(f) { cur = find(f); cur.paint?.(now(cur, f)); }, at: f => cur.at(now(cur, f)) }; // one frame never mixes two shots
  const samples = (f, n) => { const s = find(f), b = (f - s.first) / P; return s.fast.some(([a, z]) => b >= a && b < z) ? n * 2 : n; };
  window.FILM = { total: film.beats * P, fps: FPS, framesPerBeat: P, title: film.title, shots: shots.map(({ name, from, to, first, end }) => ({ name, from, to, first, end })) };
  window.shoot = (f, n = engine.samples) => { engine.frame(reel, f, samples(f, n)); return engine.pixels(); };
  /* cubes that run into each other at the frame f */
  window.clashes = f => { reel.before(f); reel.at(f); return cur.crowds.flatMap(c => c.clash()); }; window.CROWDS = Object.fromEntries(shots.map(s => [s.name, s.crowds.length]));
  window.ready = true;
}
export { product };
