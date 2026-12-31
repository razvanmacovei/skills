/* Draws one frame at a time. A frame is the average of many samples: each looks at a slightly different moment,
   pixel offset, lens position and light direction. That gives motion blur, smooth edges, depth of field and soft
   shadows at once, and the same frame number always gives the same picture. */
import * as THREE from 'three';
export { THREE };
export const VW = 1920, VH = 1080; // overlay units; the output size comes from the scale

/* ---------- numbers and curves ---------- */
export const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const lerp = (a, b, k) => a + (b - a) * k;
export const span = (v, a, b) => clamp((v - a) / (b - a)); // where v is between a and b, 0..1
export const hash = n => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453123; return s - Math.floor(s); }; // the only source of chance
export const srgb = hex => new THREE.Color().setStyle(hex);
export const V3 = (x, y, z) => new THREE.Vector3(x, y, z);
export const E = {
  out2: x => 1 - (1 - x) ** 2, out3: x => 1 - (1 - x) ** 3, out4: x => 1 - (1 - x) ** 4,
  expo: x => (x >= 1 ? 1 : 1 - 2 ** (-10 * x)), // things that arrive
  in3: x => x ** 3, inExpo: x => (x <= 0 ? 0 : 2 ** (10 * x - 10)), // things that leave
  io3: x => (x < .5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2),
  io5: x => (x < .5 ? 16 * x ** 5 : 1 - (-2 * x + 2) ** 5 / 2),
  smooth: x => x * x * (3 - 2 * x),
  back: x => 1 + 2.35 * (x - 1) ** 3 + 1.35 * (x - 1) ** 2, // a small overshoot, for ticks and chips
};
export const soft = x => { x = clamp(x); return Math.min(1, x * x * x * (10 - 15 * x + 6 * x * x)); }; // things that travel from one place to another
export const settle = x => E.expo(clamp(x));
/* damped spring from 0 to 1: w = speed, z = damping */
export const spring = (t, w = 16, z = .62) => { if (t <= 0) return 0; const d = w * Math.sqrt(1 - z * z); return 1 - Math.exp(-z * w * t) * (Math.cos(d * t) + (z * w / d) * Math.sin(d * t)); };

const halton = (i, b) => { let f = 1, r = 0; i++; while (i > 0) { f /= b; r += f * (i % b); i = Math.floor(i / b); } return r; };
const tent = u => (u < .5 ? Math.sqrt(2 * u) - 1 : 1 - Math.sqrt(2 - 2 * u)) * .85; // a little wider than a pixel

const VERT = 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }';
const pass = (frag, uniforms, extra = {}) => new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: 'varying vec2 vUv;\n' + frag, uniforms, depthTest: false, depthWrite: false, ...extra });

export class Engine {
  constructor(canvas, { scale = 1, samples = 16, fps = 60 } = {}) {
    this.w = Math.round(VW * scale); this.h = Math.round(VH * scale); this.scale = scale; this.samples = samples; this.fps = fps;
    const r = this.r = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
    r.setPixelRatio(1); r.setSize(this.w, this.h, false); r.autoClear = false;
    r.outputColorSpace = THREE.LinearSRGBColorSpace; r.toneMapping = THREE.NoToneMapping;
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFShadowMap; r.shadowMap.autoUpdate = false; r.localClippingEnabled = true;
    const gl = r.getContext(); gl.getExtension('EXT_color_buffer_float'); gl.getExtension('EXT_float_blend');
    const target = (type, depth) => new THREE.WebGLRenderTarget(this.w, this.h, { type, format: THREE.RGBAFormat, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: depth, stencilBuffer: depth, generateMipmaps: false });
    this.sub = target(THREE.HalfFloatType, true); this.comp = target(THREE.HalfFloatType, true);
    this.acc = target(THREE.FloatType, false); this.acc.texture.minFilter = this.acc.texture.magFilter = THREE.NearestFilter;
    this.out = new THREE.WebGLRenderTarget(this.w, this.h, { type: THREE.UnsignedByteType, format: THREE.RGBAFormat, depthBuffer: false });
    this.blur = [0, 1].map(() => new THREE.WebGLRenderTarget(Math.round(this.w / 4), Math.round(this.h / 4), { type: THREE.HalfFloatType, depthBuffer: false }));
    this.ortho = new THREE.OrthographicCamera(-VW / 2, VW / 2, VH / 2, -VH / 2, -4000, 4000);
    this.flat = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)); this.quad.frustumCulled = false; this.quadScene = new THREE.Scene(); this.quadScene.add(this.quad);
    /* only the highlights are bent: a colour under .7 stays exactly the colour you gave, so the brand colour is the brand colour */
    this.mTone = pass('uniform sampler2D t; uniform float k; void main(){ vec3 c = max(texture2D(t, vUv).rgb, 0.) * k; vec3 s = .7 + .3 * tanh((c - .7) / .3); gl_FragColor = vec4(mix(c, s, step(.7, c)), 1.); }', { t: { value: null }, k: { value: 1 } });
    this.mAdd = pass('uniform sampler2D t; uniform float k; void main(){ gl_FragColor = vec4(texture2D(t, vUv).rgb * k, k); }', { t: { value: null }, k: { value: 1 } }, { blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendEquation: THREE.AddEquation, transparent: true });
    /* glow comes from bright colours, hardly from white: letters stay sharp */
    this.mBright = pass('uniform sampler2D t; uniform float th; void main(){ vec3 c = texture2D(t, vUv).rgb; float l = max(c.r, max(c.g, c.b)); float sat = l - min(c.r, min(c.g, c.b)); gl_FragColor = vec4(c * smoothstep(th, th + .5, l) * mix(.05, 1., smoothstep(.1, .5, sat)), 1.); }', { t: { value: null }, th: { value: .35 } });
    this.mBlur = pass('uniform sampler2D t; uniform vec2 d; void main(){ vec3 s = vec3(0.); float w = 0.; for (int i = -12; i <= 12; i++) { float f = float(i); float g = exp(-f * f / 50.); s += texture2D(t, vUv + d * f).rgb * g; w += g; } gl_FragColor = vec4(s / w, 1.); }', { t: { value: null }, d: { value: new THREE.Vector2() } });
    this.mFinal = pass([
      'uniform sampler2D t, b; uniform float bloom, vig, grain, seed, fade; uniform vec2 res;',
      'float h(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33 + seed); return fract((q.x + q.y) * q.z); }',
      'vec3 enc(vec3 c){ return mix(c * 12.92, 1.055 * pow(max(c, 1e-5), vec3(1. / 2.4)) - .055, step(.0031308, c)); }',
      'void main(){ vec3 c = texture2D(t, vUv).rgb + texture2D(b, vUv).rgb * bloom;',
      '  vec2 q = (vUv - .5) * vec2(res.x / res.y, 1.); c *= 1. - vig * smoothstep(.45, 1.15, length(q)); c = enc(clamp(c * fade, 0., 1.));',
      '  vec2 px = floor(vUv * res); float n = h(px) + h(px + 71.7) - 1.; c += n * (grain + 1. / 255.) * smoothstep(.004, .03, max(c.r, max(c.g, c.b)));', // a breath of grain against bands in dark gradients
      '  gl_FragColor = vec4(clamp(c, 0., 1.), 1.); }'].join('\n'), { t: { value: null }, b: { value: null }, bloom: { value: .3 }, vig: { value: 0 }, grain: { value: .004 }, seed: { value: 0 }, fade: { value: 1 }, res: { value: new THREE.Vector2(this.w, this.h) } });
    this.mCopy = pass('uniform sampler2D t; void main(){ gl_FragColor = texture2D(t, vUv); }', { t: { value: null } });
    this.buf = new Uint8Array(this.w * this.h * 4);
  }
  full(mat, target) { this.quad.material = mat; this.r.setRenderTarget(target); this.r.render(this.quadScene, this.flat); }

  /* film.before(f): once per frame, for canvases. film.at(f): what is seen at the moment f, a frame number with a fraction.
     It returns { world, overlay, bg, bloom, threshold, vignette, fade }; world comes from stage.world(camera) */
  frame(film, f, samples = this.samples, shutter = .5) {
    const r = this.r, N = samples; let S;
    r.setRenderTarget(this.acc); r.setClearColor(0, 0); r.clear(true, false, false); film.before(f);
    for (let i = 0; i < N; i++) {
      const h = halton, ox = tent(h(i, 3)), oy = tent(h(i, 5)); S = film.at(f + h(i, 2) * shutter); const bg = S.bg ?? 0x000000;
      if (S.world) this.world(S.world, bg, { i, N, ox, oy }); else { r.setRenderTarget(this.comp); r.setClearColor(bg, 1); r.clear(); }
      if (S.overlay) { const c = this.ortho; c.setViewOffset(this.w, this.h, ox, oy, this.w, this.h); c.updateProjectionMatrix(); r.setRenderTarget(this.comp); r.clearDepth(); r.render(S.overlay, c); }
      this.mAdd.uniforms.t.value = this.comp.texture; this.mAdd.uniforms.k.value = 1 / N; this.full(this.mAdd, this.acc);
    }
    const [a, b] = this.blur; this.mBright.uniforms.t.value = this.acc.texture; this.mBright.uniforms.th.value = S.threshold ?? .35; this.full(this.mBright, a);
    for (let k = 0; k < 3; k++) { const s = (1 + k * 1.6) * this.w / 1920, u = this.mBlur.uniforms; u.t.value = a.texture; u.d.value.set(s / a.width, 0); this.full(this.mBlur, b); u.t.value = b.texture; u.d.value.set(0, s / a.height); this.full(this.mBlur, a); }
    const u = this.mFinal.uniforms; u.t.value = this.acc.texture; u.b.value = a.texture; u.bloom.value = S.bloom ?? .2; u.vig.value = S.vignette ?? 0; u.fade.value = S.fade ?? 1; u.seed.value = (f % 97) * 1.37;
    this.full(this.mFinal, this.out); this.mCopy.uniforms.t.value = this.out.texture; this.full(this.mCopy, null);
  }
  world({ scene, camera, stage, dof = 0, focus, expo = 1 }, bg, { i, N, ox, oy }) {
    const r = this.r, h = halton; let saved;
    stage?.light(h(i, 7), h(i, 11), h(i, 19), h(i, 23));
    if (dof && focus) { // the camera moves inside its lens and keeps looking at the plane of focus
      saved = [camera.position.clone(), camera.quaternion.clone(), camera.up.clone()];
      const q = camera.quaternion, right = V3(1, 0, 0).applyQuaternion(q), up = V3(0, 1, 0).applyQuaternion(q), fwd = V3(0, 0, -1).applyQuaternion(q);
      const at = camera.position.clone().addScaledVector(fwd, focus.clone().sub(camera.position).dot(fwd)), a = h(i, 13) * Math.PI * 2, d = Math.sqrt(h(i, 17)) * dof;
      camera.position.addScaledVector(right, Math.cos(a) * d).addScaledVector(up, Math.sin(a) * d); camera.up.copy(up); camera.lookAt(at);
    }
    camera.setViewOffset(this.w, this.h, ox, oy, this.w, this.h); camera.updateMatrixWorld(); r.shadowMap.needsUpdate = true;
    stage?.mirror?.(r, camera, [h(i, 29) - .5, h(i, 31) - .5]);
    r.setRenderTarget(this.sub); r.setClearColor(bg, 1); r.clear(); r.render(scene, camera);
    if (saved) { camera.position.copy(saved[0]); camera.quaternion.copy(saved[1]); camera.up.copy(saved[2]); }
    this.mTone.uniforms.t.value = this.sub.texture; this.mTone.uniforms.k.value = expo; r.setRenderTarget(this.comp); r.clear(); this.full(this.mTone, this.comp);
  }
  pixels() { this.r.readRenderTargetPixels(this.out, 0, 0, this.w, this.h, this.buf); return this.buf; }
}
