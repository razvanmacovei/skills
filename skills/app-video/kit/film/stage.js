/* A dark studio: soft light, a floor that reflects, cameras, and things to put on it */
import { THREE, srgb, clamp, lerp, V3 } from './engine.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { drawIcon } from './icons.js';
import { watch } from './shots.js';

export function canvasTexture(w, h, draw) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 16; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter; return t;
}
/* what shines in the edges of glossy things: a room with softboxes, baked once */
let room;
function studio(renderer) {
  if (room) return room; const s = new THREE.Scene(); s.background = new THREE.Color(0x020203);
  for (const [x, y, z, w, h, k] of [[0, 9, 0, 10, 5, 5.5], [-10, 4, 4, 2.2, 9, 7], [10, 3, -5, 1.6, 9, 5], [0, 3, -11, 14, 1.1, 5], [4, 2, 11, 9, 2, .8]]) { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(k, k, k), side: THREE.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m); }
  return room = new THREE.PMREMGenerator(renderer).fromScene(s, .025, .1, 60).texture;
}

/* key, sky: strength of the lamp and of the light from everywhere. from: where the lamp stands. range: half the width the shadows cover.
   fog: [starts, ends]. pool: radius of the floor. mirror: how much it reflects, rough: how blurred. st.center: where the light is needed */
export function stage(renderer, { ground = '#000000', key = 1.6, sky = .9, from = [-5, 9, 4], softness = .2, env = .45, range = 14, fog = [22, 60], pool = 30, mirror = .5, rough = .008, shadow = 2048 } = {}) {
  const scene = new THREE.Scene(); scene.background = srgb(ground); scene.environment = studio(renderer); scene.environmentIntensity = env; scene.fog = new THREE.Fog(srgb(ground), ...fog);
  const lamp = () => { const l = new THREE.DirectionalLight(0xffffff, 1); l.castShadow = true; l.shadow.mapSize.set(shadow, shadow); const c = l.shadow.camera; c.left = c.bottom = -range; c.right = c.top = range; c.near = .1; c.far = 80; l.shadow.bias = -.0004; l.shadow.normalBias = .02; l.shadow.radius = 1.5; scene.add(l, l.target); return l; };
  const K = lamp(), D = lamp(), rim = new THREE.DirectionalLight(0xffffff, .5); rim.position.set(9, 5, -9); scene.add(rim);
  const dir = V3(...from).normalize(), a = V3(0, 1, 0).cross(dir).normalize(), b = dir.clone().cross(a);
  const st = { scene, key, sky, center: V3(0, 0, 0), hidden: [] /* not in the mirror */,
    light(u, v, w, x) { // called for every sample with another direction: that is what makes the shadows soft
      const q = Math.sqrt(v) * softness, d = dir.clone().addScaledVector(a, Math.cos(u * 6.2832) * q).addScaledVector(b, Math.sin(u * 6.2832) * q); K.target.position.copy(st.center); K.position.copy(st.center).addScaledVector(d, 40); K.intensity = st.key;
      const y = .12 + .88 * w, r = Math.sqrt(1 - y * y), p = x * 6.2832; D.target.position.copy(st.center); D.position.copy(st.center).add(V3(Math.cos(p) * r, y, Math.sin(p) * r).multiplyScalar(40)); D.intensity = st.sky; },
    world: (camera, more = {}) => ({ scene, camera, stage: st, ...more }) };
  if (mirror) { // the scene drawn once more from below; every sample tilts the mirror a little, so it blurs with distance
    const rt = new THREE.WebGLRenderTarget(Math.round(renderer.domElement.width / 2), Math.round(renderer.domElement.height / 2), { type: THREE.HalfFloatType }), eye = new THREE.PerspectiveCamera(), M = new THREE.Matrix4();
    const m = new THREE.Mesh(new THREE.PlaneGeometry(pool * 2, pool * 2), new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { t: { value: rt.texture }, m: { value: M }, k: { value: mirror }, r: { value: pool }, g: { value: srgb(ground) } },
      vertexShader: 'uniform mat4 m; varying vec4 p; varying vec3 w; void main(){ vec4 q = modelMatrix * vec4(position, 1.); w = q.xyz; p = m * q; gl_Position = projectionMatrix * viewMatrix * q; }',
      fragmentShader: 'uniform sampler2D t; uniform float k, r; uniform vec3 g; varying vec4 p; varying vec3 w; void main(){ vec3 c = max(texture2DProj(t, p).rgb - g, 0.); vec3 v = normalize(cameraPosition - w); float f = .22 + .78 * pow(1. - clamp(v.y, 0., 1.), 3.); gl_FragColor = vec4(c * f * k * (1. - smoothstep(r * .45, r, length(w.xz))), 1.); }' }));
    m.rotation.x = -Math.PI / 2; m.position.y = .002; m.renderOrder = -4; scene.add(m); st.floor = m;
    st.mirror = (r, camera, j) => { const n = V3(j[0] * rough * 2, 1, j[1] * rough * 2).normalize(), at = camera.position.clone().add(V3(0, 0, -1).applyQuaternion(camera.quaternion));
      eye.position.copy(camera.position).reflect(n); eye.up.set(0, 1, 0).applyQuaternion(camera.quaternion).reflect(n); eye.lookAt(at.reflect(n)); eye.projectionMatrix.copy(camera.projectionMatrix); eye.projectionMatrixInverse.copy(camera.projectionMatrixInverse); eye.updateMatrixWorld();
      M.set(.5, 0, 0, .5, 0, .5, 0, .5, 0, 0, .5, .5, 0, 0, 0, 1).multiply(eye.projectionMatrix).multiply(eye.matrixWorldInverse);
      const hide = [m, ...st.hidden], was = hide.map(o => o.visible), clip = r.clippingPlanes; hide.forEach(o => { o.visible = false; }); r.clippingPlanes = [new THREE.Plane(V3(0, 1, 0), .001)];
      r.setRenderTarget(rt); r.setClearColor(srgb(ground), 1); r.clear(); r.render(scene, eye); r.clippingPlanes = clip; hide.forEach((o, i) => { o.visible = was[i]; }); };
  }
  return st;
}

/* ---------- cameras ---------- */
export const camera = (fov = 28) => new THREE.PerspectiveCamera(fov, 16 / 9, .1, 300);
/* One path through keys [t, eye x, y, z, target x, y, z, fov]: it never stops between them */
export function flight(K) {
  const n = 7, slope = K.map((k, i) => { const a = K[Math.max(0, i - 1)], b = K[Math.min(K.length - 1, i + 1)]; return Array.from({ length: n }, (_, j) => (i && i < K.length - 1 ? (b[j + 1] - a[j + 1]) / (b[0] - a[0]) : 0)); });
  return (c, t) => { let i = 0; while (i < K.length - 2 && t > K[i + 1][0]) i++; const a = K[i], b = K[i + 1], h = b[0] - a[0], s = clamp((t - a[0]) / h), s2 = s * s, s3 = s2 * s;
    const v = Array.from({ length: n }, (_, j) => (2 * s3 - 3 * s2 + 1) * a[j + 1] + (s3 - 2 * s2 + s) * h * slope[i][j] + (3 * s2 - 2 * s3) * b[j + 1] + (s3 - s2) * h * slope[i + 1][j]);
    c.position.set(v[0], v[1], v[2]); c.up.set(0, 1, 0); c.lookAt(v[3], v[4], v[5]); c.fov = v[6]; c.updateProjectionMatrix(); c.updateMatrixWorld(); return c; };
}
/* Where a point of the scene is on the screen, in overlay units: for labels that follow a thing */
export const onScreen = (v, c) => { c.clearViewOffset(); c.updateMatrixWorld(); const p = v.clone().project(c); return [p.x * 960, p.y * 540]; };

/* ---------- things ---------- */
/* Many cubes at once. list: [{ kind, h }], kinds: { name: { color, icon | text } }, size 1.
   place(i, x, y, z, k): y is under the cube, k its size. tint(i, bright, colour): colour 0 = grey, 1 = its own. Then done() */
export function blocks(list, kinds, { radius = .06, w = 1.12 } = {}) {
  const G = new THREE.Group(), M = new THREE.Matrix4(), Q = new THREE.Quaternion(), P = V3(), Z = V3(), C = new THREE.Color(), UP = V3(0, 1, 0), at = [], all = [], box = [];
  const geo = new RoundedBoxGeometry(w, 1, w, 5, radius); { const p = geo.attributes.position, uv = geo.attributes.uv, side = p.count / 6, col = new Float32Array(p.count * 3);
    for (let i = 0; i < p.count; i++) { const f = Math.floor(i / side); if (f !== 2 && f !== 4) uv.setXY(i, .03, .03); /* the picture is on the top and on the front */ const v = f === 2 ? 1 : lerp(.3, .82, clamp(p.getY(i) + .5)); col.set([v, v, v], i * 3); } geo.setAttribute('color', new THREE.BufferAttribute(col, 3)); }
  for (const kind in kinds) { const own = list.map((q, i) => (q.kind === kind ? i : -1)).filter(i => i >= 0); if (!own.length) continue; const { color, icon, text } = kinds[kind];
    const map = canvasTexture(512, 512, (x, s) => { x.fillStyle = color; x.fillRect(0, 0, s, s); if (icon) drawIcon(x, icon, s * .27, s * .27, s * .46, '#ffffff', 2); else if (text) { x.fillStyle = '#fff'; x.font = '600 ' + s * .3 + 'px UI'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(text, s / 2, s * .53); } });
    /* half of the colour comes from the light, half from the cube: a cube that only reflects turns pale on top */
    const m = new THREE.MeshPhysicalMaterial({ map, vertexColors: true, color: new THREE.Color(.3, .3, .3), roughness: .45, metalness: 0, specularIntensity: .2, envMapIntensity: .4, emissive: 0xffffff, emissiveIntensity: 2 });
    m.onBeforeCompile = s => { s.fragmentShader = s.fragmentShader.replace('#include <color_fragment>', '{ float own = clamp(vColor.g / max(vColor.r, 1e-5), 0., 1.); diffuseColor.rgb = mix(vec3(dot(diffuseColor.rgb, vec3(.34, .46, .2))) * .62, diffuseColor.rgb, own) * vColor.r; }').replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n totalEmissiveRadiance *= diffuseColor.rgb;'); };
    const I = new THREE.InstancedMesh(geo, m, own.length); I.castShadow = I.receiveShadow = true; I.frustumCulled = false; own.forEach((i, j) => { at[i] = [I, j]; I.setColorAt(j, C.setRGB(1, 1, 1)); }); G.add(I); all.push(I); }
  G.place = (i, x, y, z, k = 1, turn = 0) => { const s = Math.max(.001, k), h = (list[i].h ?? 1) * s, [I, j] = at[i]; box[i] = [x, y + h / 2, z, w * s / 2, h / 2]; M.compose(P.set(x, y + h / 2, z), Q.setFromAxisAngle(UP, turn), Z.set(s, h, s)); I.setMatrixAt(j, M); return G; };
  G.tint = (i, bright, colour = 1) => { const [I, j] = at[i]; I.setColorAt(j, C.setRGB(bright, bright * colour, bright)); return G; };
  G.done = () => { all.forEach(I => { I.instanceMatrix.needsUpdate = true; I.instanceColor.needsUpdate = true; }); return G; };
  /* pairs that are in the same place now */
  G.clash = () => { const out = []; if (G.parent && !G.visible) return out; for (let i = 0; i < box.length; i++) for (let j = i + 1; j < box.length; j++) { const a = box[i], b = box[j]; if (!a || !b || a[3] < .1 || b[3] < .1) continue; if (Math.abs(a[0] - b[0]) < (a[3] + b[3]) * .94 && Math.abs(a[2] - b[2]) < (a[3] + b[3]) * .94 && Math.abs(a[1] - b[1]) < (a[4] + b[4]) * .94) out.push([i, j]); } return out; };
  return watch(G);
}
/* A black slab with a name and a line of light on its front. Its top is y = 0. light(k, colour) */
export function tray(w, d, { h = .5, label = '', color = '#ffffff' } = {}) {
  const G = new THREE.Group(), body = new THREE.Mesh(new RoundedBoxGeometry(w, h, d, 5, .06), new THREE.MeshPhysicalMaterial({ color: srgb('#141418'), roughness: .42, metalness: .6, clearcoat: .3, clearcoatRoughness: .3, envMapIntensity: .55 })); body.position.y = -h / 2; body.castShadow = body.receiveShadow = true; G.add(body);
  if (label) { const t = canvasTexture(1024, 160, x => { x.fillStyle = 'rgba(255,255,255,.86)'; x.font = '500 84px UI'; x.textBaseline = 'middle'; x.fillText(label, 8, 84); }), m = new THREE.Mesh(new THREE.PlaneGeometry(2.4, .375), new THREE.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 })); m.position.set(-w / 2 + 1.45, -h * .42, d / 2 + .004); G.add(m); G.label = m; }
  const line = new THREE.Mesh(new THREE.PlaneGeometry(w - .3, .035), new THREE.MeshBasicMaterial({ color: srgb(color) })); line.position.set(0, -h + .09, d / 2 + .005); G.add(line);
  G.light = (k, c = color) => { line.material.color.copy(srgb(c)).multiplyScalar(k); if (G.label) G.label.material.opacity = .25 + .75 * clamp(k); return G; }; return G.light(1);
}
/* A thin line of light that follows something. set(head, glow, rest): head 0..1 along the points, glow of its tail, brightness of what stays */
export function trail(points, { r = .024, color = '#ffffff' } = {}) {
  const m = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points, false, 'centripetal'), 300, r, 8), new THREE.ShaderMaterial({ transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, uniforms: { p: { value: 0 }, k: { value: 0 }, f: { value: 0 }, c: { value: srgb(color) } },
    vertexShader: 'varying float u; void main(){ u = uv.x; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }', fragmentShader: 'varying float u; uniform float p, k, f; uniform vec3 c; void main(){ float d = p - u; float a = d < 0. ? smoothstep(-.012, 0., d) : exp(-d / .14); gl_FragColor = vec4(c * (a * k + f * step(u, p)), 1.); }' }));
  m.frustumCulled = false; m.set = (head, glow = 1, rest = 0) => { const u = m.material.uniforms; u.p.value = head; u.k.value = glow; u.f.value = rest; m.visible = glow + rest > .001; return m; }; return m.set(0, 0);
}
/* A way from a to b through the air, for a cube and its trail. It rises and lands almost straight, so that it does not cut through its neighbours */
export const hop = (a, b, up = 1.8) => { const d = V3(b.x - a.x, 0, b.z - a.z), side = d.clone().setLength(Math.min(.15, d.length() / 4)), high = Math.max(1.25, up * .7); return new THREE.CatmullRomCurve3([a, a.clone().add(side).setY(a.y + high), a.clone().lerp(b, .5).setY(Math.max(a.y, b.y) + Math.max(up, 1.4)), b.clone().sub(side).setY(b.y + high), b], false, 'centripetal'); };
