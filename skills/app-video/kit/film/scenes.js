/* The film itself. This one is the demo: thirteen seconds for an app that does not exist. Replace it with yours */
import { THREE, E, clamp, lerp, span, soft, settle, spring, hash, srgb, V3 } from './engine.js';
import { type, fit, mark } from './type.js';
import { stage, camera, flight, blocks, tray, trail, hop } from './stage.js';
import { Panel, C } from './ui.js';
import { shot, screenShot, headline, overlay, shade, renderer, product, style, BEAT } from './shots.js';
const { colors, kinds } = product;

/* ---------- 0..4 the name ---------- */
shot('hello', 0, 4, () => {
  const intro = type('Introducing', { size: 270 }), name = type(product.name, { size: 250 }), logo = mark(product.logo, 230, colors.logo), G = new THREE.Group(); G.add(intro, name, logo); const o = overlay(G);
  const gap = 58, w = logo.width + gap + name.userData.width, LX = -w / 2 + logo.width / 2, NX = w / 2 - name.userData.width / 2, white = srgb(colors.ink), grey = srgb(colors.soft), c = new THREE.Color();
  return ({ t, b }) => {
    const f = t - 1.5 * BEAT, up = settle(f / .42); // the word makes room, the logo lands, the name comes out from behind it
    intro.userData.letters.forEach((l, i) => { const e = E.out4(clamp((t - i * .018) / .42)); l.pivot.position.y = -(1 - e) * 70; l.mesh.material.opacity = E.out2(clamp((t - i * .018) / .2)); });
    intro.position.y = lerp(0, 205, up); intro.scale.setScalar(lerp(1 + .02 * t, .28, up)); intro.setColor(c.copy(white).lerp(grey, up));
    logo.visible = name.visible = f > 0; logo.position.set(LX, -30, 0); logo.scale.setScalar(lerp(.4, 1, spring(f, 22, .62))); logo.mat.gain.value = 1 + Math.exp(-f * 7); logo.mat.sweep.value = lerp(-.3, 1.3, span(f, .4, 1.1));
    const e = settle((f - .04) / .5); name.position.set(NX - (1 - e) * name.userData.width * .75, -30, 0); name.clip(e < .9995 ? [new THREE.Plane(V3(1, 0, 0), -(LX + logo.width / 2 + 14))] : []);
    G.scale.setScalar(1 + .012 * b); return { overlay: o, bloom: .06 + (f > 0 ? .3 * Math.exp(-f * 6) : 0) }; };
}, { fast: [[1.5, 2.2]] });

/* ---------- 4..14 the same eighteen orders: a heap, then three trays ---------- */
const K = Object.keys(kinds), ORDERS = Array.from({ length: 18 }, (_, i) => ({ kind: K[(i * 7 + (i > 8 ? 1 : 0)) % 3], h: .92 })), X0 = [1.4, 5.6, 9.8];
const heap = ORDERS.map((_, i) => ({ p: V3(-12.2 + (i % 5) * 1.72 + (hash(i) - .5) * .42, 0, -2.6 + Math.floor(i / 5) * 1.72 + (hash(i + 40) - .5) * .42), turn: (hash(i + 80) - .5) * .9 }));
const seen = {}; const home = ORDERS.map(q => { const n = seen[q.kind] = (seen[q.kind] ?? -1) + 1; return V3(X0[K.indexOf(q.kind)] + (n % 2 ? .68 : -.68), .5, -1.4 + Math.floor(n / 2) * 1.36); });
const floor = () => { const st = stage(renderer, { range: 16, key: 1.1, sky: .7, mirror: style.floor === 'matte' ? 0 : .5 }) /* --style floor=matte: two floors to choose from */, cubes = blocks(ORDERS, kinds), trays = K.map((k, i) => { const T = tray(3.2, 4.6, { label: k[0].toUpperCase() + k.slice(1), color: kinds[k].color }); T.position.set(X0[i], .5, 0); st.scene.add(T); return T; }); st.scene.add(cubes); const c = camera(); st.scene.add(c); return { st, cubes, trays, c }; };

shot('orders', 4, 8, () => {
  const { st, cubes, trays, c } = floor(), line = headline('Your orders.', { size: 210 }), o = overlay(shade(), line), go = flight([[-.3, -13, 6.4, 13, -9, 1.2, 0, 30], [0, -12.6, 6.6, 13, -8.9, 1.2, 0, 30], [2.1, -8.6, 7.4, 13.6, -8.4, 1.3, 0, 30]]); st.center.set(-8, 0, 0);
  trays.forEach(T => { T.visible = false; }); // they come into the picture in the next shot
  return now => { go(c, now.t); heap.forEach(({ p, turn }, i) => { const f = now.t - .02 - hash(i + 7) * .4, e = settle(f / .5); cubes.place(i, p.x, (1 - e) * 1.6, p.z, f > 0 ? 1 : 0, turn); cubes.tint(i, .75, 0); }); cubes.done(); line.play(now, .2); return { world: st.world(c, { dof: .05, focus: V3(-8.5, .5, .5) }), overlay: o, bloom: .1 }; };
});

shot('sorted', 8, 14, () => {
  const { st, cubes, trays, c } = floor(), a = headline('One by one.', { size: 210 }), z = headline('Sorted.', { size: 230 }), o = overlay(shade(), a, z); st.center.set(-1, 0, 0);
  /* the one nearest to the trays goes first; every next one flies a little higher, so that they never meet */
  const order = [...ORDERS.keys()].sort((i, j) => heap[j].p.x - heap[i].p.x || i - j), start = i => .15 + order.indexOf(i) * 0.155, LONG = 1.35, ways = ORDERS.map((_, i) => hop(heap[i].p, home[i], 1.5 + (order.indexOf(i) % 3) * 0.75)), tails = ways.map((w, i) => { const m = trail(w.getSpacedPoints(80).map(p => p.add(V3(0, .5, 0))), { color: kinds[ORDERS[i].kind].color }); st.scene.add(m); return m; });
  const go = flight([[-.3, -8.8, 7.2, 13.8, -8.2, 1.4, 0, 30], [0, -8.4, 7.4, 14, -8, 1.4, 0, 30], [1.4, -2.4, 9.2, 17.4, -1.6, 1.6, 0, 32], [2.5, 3.6, 8.2, 15.4, 4.4, 1.3, 0, 30], [3.3, 6.2, 7.6, 14.2, 5.4, 1.2, 0, 30]]);
  return now => { go(c, now.t); let landed = [0, 0, 0];
    ORDERS.forEach((q, i) => { const k = soft((now.b - start(i)) / LONG), p = ways[i].getPointAt(k), own = soft((k - .8) / .16), f = (now.b - start(i) - LONG * .92) * BEAT; cubes.place(i, p.x, p.y, p.z, 1, heap[i].turn * (1 - soft(k * 1.4))); cubes.tint(i, lerp(.75, 1, own) + (f > 0 ? 1.1 * Math.exp(-f * 7) : 0), own); tails[i].set(k, clamp(k * 8) * (1 - soft((k - .72) / .28)), 0); if (k > .97) landed[K.indexOf(q.kind)]++; });
    trays.forEach((T, i) => T.light(lerp(.08, 1, landed[i] / 6))); cubes.done(); a.play(now, 0, 3.9); z.play(now, 4); const p = lerp(-7, 5.4, soft(now.t / 2.6)); return { world: st.world(c, { dof: .05, focus: V3(p, .6, .6) }), overlay: o, bloom: .14 }; };
}, { fast: [[.6, 4.6]] });

/* ---------- 14..18 only the product ---------- */
const ROWS = [['1042', 'Books', 'Lisbon'], ['1043', 'Mugs', 'Oslo'], ['1044', 'Plants', 'Ghent']];
screenShot('screen', 14, 18, { text: 'One screen.', scale: 2.6, panel: () => new Panel(600, 272, (k, { press = 0, done = 0, on = 1, cur }) => {
  k.glass(0, 0, 600, 272, 16); k.text('Orders today', 26, 30, { size: 17, weight: 600 }); k.text('18', 574, 30, { size: 17, weight: 600, align: 'right' }); k.line(0, 56, 600);
  ROWS.forEach(([n, what, to], i) => { const y = 81 + i * 48; if (i) k.line(26, y - 24, 548); k.text(n, 26, y, { size: 14.5, mono: true, color: C.t2 }); k.text(what, 104, y, { size: 15.5, weight: 500 }); k.text(to, 226, y, { size: 15, color: C.t2 }); const e = (done - i * .09) / .16; e > 0 ? k.chip('Label printed', 574, y, 'ok', { align: 'right', icon: 'check', pop: e, size: 13 }) : k.chip('Sorted', 574, y, null, { align: 'right', size: 13 }); });
  k.line(0, 207, 600); k.button('Print labels', 574, 240, { align: 'right', press, on, size: 14.5 }); if (cur) k.pointer(...cur, press); }, { sharp: 5 }),
  state: ({ b }) => { const m = soft((b - .5) / 1.0); return { cur: [lerp(300, 520, m), lerp(190, 244, m)], press: Math.sin(Math.PI * clamp((b - 1.6) / .35)), done: (b - 1.9) * BEAT }; } });

/* ---------- 18..21 one word on every beat ---------- */
shot('words', 18, 21, () => { const W = ['Pick.', 'Pack.', 'Ship.'].map(w => headline(w, { size: 340, place: 'middle' })), o = overlay(...W); return now => { W.forEach((w, i) => w.play(now, i, i === 2 ? Infinity : i + 1)); return { overlay: o, bloom: .05 }; }; });

/* ---------- 21..26 the end card ---------- */
shot('end', 21, 26, () => {
  const logo = mark(product.logo, 300, colors.logo), name = headline(product.name, { size: 190, place: -60, stop: null }), claim = fit(product.claim, { size: 62, tracking: -.02, stop: colors.stop }), small = product.small.map(s => type(s, { size: 44, weight: 500, tracking: -.01, color: colors.soft })), G = new THREE.Group(); G.add(logo, name, claim, ...small); const o = overlay(G);
  const gap = 80, all = small.reduce((w, s) => w + s.userData.width, gap * (small.length - 1)); let x = -all / 2; small.forEach(s => { s.position.set(x + s.userData.width / 2, -372, 0); x += s.userData.width + gap; });
  return now => { const t = now.t, up = E.io5(clamp((t - .2) / .5)); logo.position.y = lerp(0, 205, up); logo.scale.setScalar((1 + .12 * Math.exp(-t * 12) * Math.cos(t * 20)) * lerp(1, .9, up)); logo.mat.gain.value = 1 + 1.1 * Math.exp(-t * 9); logo.mat.sweep.value = lerp(-.3, 1.3, span(t, 1.2, 2.1));
    name.play(now, .8); const e = E.out3(span(t, .75, 1.1)); claim.position.y = -205 - (1 - e) * 14; claim.setOpacity(e); small.forEach(s => s.setOpacity(E.out3(span(t, 1, 1.35)))); G.scale.setScalar(1 + .015 * clamp((t - .7) / 2)); return { overlay: o, bloom: .3 * Math.exp(-t * 5) }; };
});
