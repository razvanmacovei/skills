/* The film runs as a page in a hidden Chrome; every finished frame comes back as raw pixels */
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath } from 'node:url'; import { chromium } from 'playwright';
export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.woff2': 'font/woff2', '.ttf': 'font/ttf', '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml', '.webp': 'image/webp' };
const serve = () => new Promise(done => { let sink; const s = http.createServer((q, r) => {
  if (q.method === 'POST') { const parts = []; q.on('data', d => parts.push(d)); q.on('end', async () => { await sink(Buffer.concat(parts)); r.end(); }); return; }
  const p = path.join(ROOT, decodeURIComponent(new URL(q.url, 'http://x').pathname)); if (!p.startsWith(ROOT + path.sep) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { r.statusCode = 404; return r.end(); }
  r.setHeader('content-type', TYPES[path.extname(p)] ?? 'application/octet-stream'); r.setHeader('cache-control', 'no-store'); fs.createReadStream(p).pipe(r); });
  s.listen(0, '127.0.0.1', () => done({ port: s.address().port, close: () => s.close(), to: f => { sink = f; } })); });
const GL = { darwin: ['--use-angle=metal'], linux: ['--use-angle=vulkan', '--enable-features=Vulkan'], win32: ['--use-angle=d3d11'] }[process.platform] ?? [];

export async function open({ scale = 1, samples = 16, style = '' } = {}) {
  const s = await serve(), b = await chromium.launch({ channel: 'chrome', headless: true, args: [...GL, '--enable-gpu', '--ignore-gpu-blocklist', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--force-color-profile=srgb'] });
  const close = async () => { await b.close(); s.close(); }, p = await b.newPage({ viewport: { width: 1920, height: 1080 } });
  p.on('console', m => { if (['error', 'warning', 'log'].includes(m.type()) && !/favicon|404/.test(m.text())) console.log('[film]', m.text().slice(0, 1500)); }); p.on('pageerror', e => console.log('[film]', String(e.stack ?? e).slice(0, 1500)));
  await p.goto('http://127.0.0.1:' + s.port + '/film/index.html?' + new URLSearchParams({ scale, samples, style })); await p.waitForFunction('window.ready || window.fail', null, { timeout: 120000 });
  const fail = await p.evaluate('window.fail'); if (fail) { await close(); throw new Error(fail); }
  return { close, w: Math.round(1920 * scale), h: Math.round(1080 * scale), film: await p.evaluate('window.FILM'), page: p,
    /* the pixels of a frame go to put(buffer) */
    async shoot(f, put, n = samples) { s.to(put); await p.evaluate(async ([f, n]) => { await fetch('/frame', { method: 'POST', body: window.shoot(f, n) }); }, [f, n]); } };
}
