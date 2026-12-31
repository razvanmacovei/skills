/* Frames to files, files to films */
import fs from 'node:fs'; import path from 'node:path'; import { spawn, execFileSync } from 'node:child_process'; import { open, ROOT } from './browser.mjs';
const BT709 = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709'], at = (...p) => path.join(ROOT, ...p);
const raw = (w, h, fps) => ['-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', w + 'x' + h, '-r', String(fps), '-i', '-'];
const ended = p => new Promise((ok, no) => p.on('close', c => (c ? no(new Error('ffmpeg ended with ' + c)) : ok())));
export const python = (...a) => execFileSync(at('.venv/bin/python'), a.map(String), { cwd: ROOT, encoding: 'utf8', maxBuffer: 1 << 26, stdio: ['ignore', 'pipe', 'pipe'] });

export async function stills(frames, { scale = .5, samples = 12, style = '', dir }) {
  fs.mkdirSync(dir, { recursive: true }); for (const f of fs.readdirSync(dir)) if (/^\d{5}\.png$/.test(f)) fs.rmSync(path.join(dir, f)); // only our own pictures of last time
  const b = await open({ scale, samples, style }), out = [];
  for (const f of frames) { const file = path.join(dir, String(f).padStart(5, '0') + '.png'); out.push(file);
    await b.shoot(f, async px => { const p = spawn('ffmpeg', [...raw(b.w, b.h, 60), '-vf', 'vflip', '-frames:v', '1', '-pix_fmt', 'rgb24', file], { stdio: ['pipe', 'ignore', 'pipe'] }), e = ended(p); let said = ''; p.stderr.on('data', d => { said += d; }); p.stdin.end(px); await e.catch(x => { throw new Error(x.message + ': ' + said); }); }); }
  await b.close(); return out;
}

/* A master is a folder of short lossless pieces. only: draw these shots again and keep the rest. goOn: finish one that was interrupted */
const STEP = 48;
export async function master(dir, { scale, samples, jobs, only, goOn }) {
  fs.mkdirSync(dir, { recursive: true }); const first = await open({ scale: .1, samples: 1 }), film = first.film; await first.close();
  const meta = path.join(dir, 'film.json'), now = JSON.stringify({ film, scale, samples }), pieces = film.shots.flatMap(s => { const L = []; for (let a = s.first; a < s.end; a += STEP) L.push({ shot: s.name, a, b: Math.min(s.end, a + STEP) }); return L; }), file = p => path.join(dir, String(p.a).padStart(6, '0') + '-' + String(p.b).padStart(6, '0') + '.mkv');
  if (only) for (const n of only) if (!film.shots.some(s => s.name === n)) throw new Error('no shot "' + n + '"; there are ' + film.shots.map(s => s.name).join(', '));
  if ((only || goOn) && (!fs.existsSync(meta) || fs.readFileSync(meta, 'utf8') !== now)) throw new Error('the times of the shots or the quality changed since ' + path.relative(ROOT, dir) + ' was drawn: draw all of it');
  for (const f of fs.readdirSync(dir)) if (/^\d{6}-\d{6}\.mkv/.test(f)) { const p = pieces.find(p => path.basename(file(p)) === f); if (!p || (!only && !goOn) || only?.includes(p.shot)) fs.rmSync(path.join(dir, f)); }
  fs.writeFileSync(meta, now); const todo = pieces.filter(p => !fs.existsSync(file(p))), count = todo.reduce((n, p) => n + p.b - p.a, 0), t0 = Date.now(); let done = 0, told = 0;
  await Promise.all(Array.from({ length: Math.min(jobs, todo.length) }, async () => { const b = await open({ scale, samples });
    for (let p; (p = todo.shift());) { const part = file(p) + '.part', ff = spawn('ffmpeg', [...raw(b.w, b.h, film.fps), '-vf', 'vflip,scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv444p10le', '-c:v', 'ffv1', '-level', '3', '-g', '1', '-slices', '12', ...BT709, '-color_range', 'tv', '-f', 'matroska', part], { stdio: ['pipe', 'inherit', 'inherit'] }), e = ended(ff);
      for (let f = p.a; f < p.b; f++) { await b.shoot(f, px => new Promise(r => (ff.stdin.write(px) ? r() : ff.stdin.once('drain', r)))); done++; if (done / count >= told + .1) { told = Math.floor(done / count * 10) / 10; const s = (Date.now() - t0) / 1000; console.log(Math.round(told * 100) + '%, ' + Math.round(s) + ' s, about ' + Math.round(s / done * (count - done)) + ' s to go'); } }
      ff.stdin.end(); await e; fs.renameSync(part, file(p)); } // a piece has its name only when it is whole
    await b.close(); }));
  return { film, files: pieces.map(file) };
}

export function mux({ film, files }, out, { crf, preset }) {
  const list = path.join(path.dirname(files[0]), 'list.txt'), sound = at('out/mix.wav'); fs.writeFileSync(list, files.map(f => "file '" + f.replaceAll("'", "'\\''") + "'").join('\n')); fs.mkdirSync(path.dirname(out), { recursive: true });
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', list, '-i', sound, '-map', '0:v', '-map', '1:a', '-vf', 'setpts=N/(' + film.fps + '*TB),setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv', '-r', String(film.fps), '-af', 'apad', '-c:v', 'libx264', '-preset', preset, '-crf', String(crf), '-profile:v', 'high', '-pix_fmt', 'yuv420p', ...BT709, '-c:a', 'aac', '-b:a', '320k', '-movflags', '+faststart', '-shortest', out], { stdio: 'inherit' });
  const n = +execFileSync('ffprobe', ['-v', 'error', '-count_packets', '-select_streams', 'v', '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', out], { encoding: 'utf8' }); if (n !== film.total) throw new Error(out + ' has ' + n + ' frames, not ' + film.total); return out;
}
/* how alike two pictures or films are, in dB: 99 is the same, over 40 hardly to be seen, under 34 something is really different. Returns [worst, frame] */
export function alike(a, b, scale) {
  const size = scale ? 'scale=' + scale + ':flags=area,' : '', log = at('out/alike.log'); execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', a, '-i', b, '-filter_complex', '[0:v]' + size + 'format=yuv444p10le[x];[1:v]' + size + 'format=yuv444p10le[y];[x][y]psnr=stats_file=alike.log', '-an', '-f', 'null', '-'], { cwd: at('out') });
  let worst = [99, 0]; for (const l of fs.readFileSync(log, 'utf8').split('\n')) { const v = /n:(\d+).*psnr_y:([\d.]+)/.exec(l); if (v && +v[2] < worst[0]) worst = [+v[2], +v[1] - 1]; } fs.rmSync(log); return worst;
}
