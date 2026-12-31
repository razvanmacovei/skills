#!/usr/bin/env node
/* node film.mjs            what it can do */
import fs from 'node:fs'; import path from 'node:path'; import { spawn, execFileSync } from 'node:child_process';
import { open, ROOT } from './lib/browser.mjs'; import { stills, master, mux, alike, python } from './lib/video.mjs'; import { choicePage } from './lib/choose.mjs';
const HELP = [
  'node film.mjs info                         the shots with their beats, frames and seconds',
  'node film.mjs still 4.5 8 9.2              pictures at these beats, and out/still.jpg with all of them',
  '     --cuts                                instead of beats: the first, middle and last frame of every shot',
  '     --scale .5 --samples 12               size and quality     --style floor=matte   a variant',
  '     --to dir                              keep them there, with their sheet; without it the next still replaces them',
  'node film.mjs draft                        the whole film with sound, small and quick: out/draft-1.mp4, out/draft-2.mp4 ...',
  'node film.mjs final [--4k]                 the film for others: out/<title>.mp4 or out/<title> 4K.mp4',
  '     --only sorted,end                     for draft and final: draw only these shots again (their times may not change)',
  '     --go-on                               for draft and final: finish one that was interrupted',
  'node film.mjs sound                        only the sound: out/mix.wav, with a table of how loud music and effects are',
  'node film.mjs sheet out/draft-1.mp4 0 26 .5   out/sheet.jpg, a contact sheet of a film: from beat, to beat, step',
  'node film.mjs check                        what a machine can find: cubes in one another, loudness, damaged or missing frames',
  'node film.mjs choose choose.json           the page on which the owner picks variants'].join('\n');
const [cmd, ...rest] = process.argv.slice(2), flags = {}, args = []; for (let i = 0; i < rest.length; i++) if (rest[i].startsWith('--')) flags[rest[i].slice(2)] = rest[i + 1] === undefined || rest[i + 1].startsWith('--') ? true : rest[++i]; else args.push(rest[i]);
const conf = JSON.parse(fs.readFileSync(path.join(ROOT, 'film.json'), 'utf8')), P = conf.framesPerBeat, out = (...p) => path.join(ROOT, 'out', ...p), show = f => path.relative(process.cwd(), f); fs.mkdirSync(out(), { recursive: true });
const sound = () => python('audio/mix.py').trim(), list = v => (typeof v === 'string' ? v.split(',') : undefined), frame = b => Math.max(0, Math.min(conf.beats * P - 1, Math.round(+b * P)));

const run = {
  async info() { const b = await open({ scale: .1, samples: 1 }), F = b.film; await b.close(); console.log(F.title + ': ' + F.total + ' frames, ' + (F.total / F.fps).toFixed(1) + ' s, a beat is ' + (P / F.fps).toFixed(3) + ' s'); for (const s of F.shots) console.log([s.name.padEnd(14), ('beat ' + s.from + ' to ' + s.to).padEnd(18), ('frame ' + s.first + ' to ' + (s.end - 1)).padEnd(22), ((s.end - s.first) / F.fps).toFixed(2) + ' s'].join('')); },
  async still() { let want = args.map(frame); if (flags.cuts) { const b = await open({ scale: .1, samples: 1 }); await b.close(); want = b.film.shots.flatMap(s => [s.first, (s.first + s.end) >> 1, s.end - 1]); } if (!want.length) throw new Error('which beats? for example: node film.mjs still 4.5 8'); const to = flags.to ? path.resolve(flags.to) : null, files = await stills([...new Set(want)], { scale: +(flags.scale ?? .5), samples: +(flags.samples ?? 12), style: typeof flags.style === 'string' ? flags.style : '', dir: to ?? out('still') }), n = files.length; console.log(show(python('lib/sheet.py', to ? path.join(to, 'sheet.jpg') : out('still.jpg'), n > 8 ? 3 : n > 1 ? 2 : 1, n > 8 ? 640 : 960, P, '-', ...files).trim())); },
  async sound() { console.log(sound()); },
  async draft() { console.log(sound()); const n = 1 + Math.max(0, ...fs.readdirSync(out()).map(f => +(/^draft-(\d+)\.mp4$/.exec(f)?.[1] ?? 0))), m = await master(out('draft'), { ...conf.draft, jobs: conf.jobs, only: list(flags.only), goOn: flags['go-on'] }); console.log(show(mux(m, out('draft-' + n + '.mp4'), { crf: 20, preset: 'medium' }))); },
  async final() { const big = !!flags['4k']; if (process.platform === 'darwin') { if (/Battery Power/.test(execFileSync('pmset', ['-g', 'batt'], { encoding: 'utf8' }))) console.log('This laptop runs on its battery: plug it in, a final takes long.'); spawn('caffeinate', ['-i', '-w', String(process.pid)], { stdio: 'ignore' }).unref(); }
    console.log(sound()); const m = await master(out(big ? 'master-4k' : 'master'), { scale: big ? 2 : 1, samples: conf.final.samples, jobs: conf.jobs, only: list(flags.only), goOn: flags['go-on'] }); console.log(show(mux(m, out(conf.title + (big ? ' 4K' : '') + '.mp4'), big ? { crf: 16, preset: 'medium' } : { crf: 14, preset: 'slow' }))); },
  async sheet() { const [v, a = 0, b = conf.beats, step = 1] = args; if (!v) throw new Error('which film?'); const L = new Set(); for (let x = +a; x < +b - 1e-6; x += +step) L.add(frame(x)); console.log(show(python('lib/sheet.py', out('sheet.jpg'), L.size > 24 ? 6 : 4, L.size > 24 ? 316 : 480, P, path.resolve(v), ...L).trim())); },
  async check() { let bad = 0; const say = (ok, s) => { console.log((ok ? 'ok    ' : 'LOOK  ') + s); if (!ok) bad++; }, b = await open({ scale: .1, samples: 1 }), F = b.film;
    const crowds = await b.page.evaluate('window.CROWDS'); for (const s of F.shots) { if (!crowds[s.name]) { console.log('-     ' + s.name + ': no blocks in it, nothing to compare'); continue; } const hits = await b.page.evaluate(([a, z]) => { const L = []; for (let f = a; f < z; f++) { const c = window.clashes(f); if (c.length) L.push([f, c[0]]); } return L; }, [s.first, s.end]); say(!hits.length, s.name + ': ' + (hits.length ? 'cubes ' + hits[0][1].join(' and ') + ' are in one place at frame ' + hits[0][0] + ', ' + hits.length + ' frames like that in all' : 'no cubes in one another')); } await b.close();
    const films = [[conf.title + '.mp4', 'master', 1], [conf.title + ' 4K.mp4', 'master-4k', 2]].filter(([f]) => fs.existsSync(out(f))); if (!films.length) console.log('There is no final yet; the rest of this check is for a final.');
    for (const [f, dir, scale] of films) { const l = python('audio/mix.py', '--measure', out(f)).trim(); say(/-1[345]\.\d LUFS, peak -[1-9]/.test(l), f + ': ' + l);
      const at = [...new Set(F.shots.flatMap(s => [s.first, (s.first + s.end) >> 1, s.end - 1]))].sort((a, b) => a - b), alone = await stills(at, { scale, samples: conf.final.samples, dir: out('alone') }), pieces = fs.readdirSync(out(dir)).filter(p => p.endsWith('.mkv')); let worst = [99, 0];
      at.forEach((n, i) => { const p = pieces.find(p => { const [a, z] = p.split(/[-.]/).map(Number); return n >= a && n < z; }), one = out('one.png'); execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', out(dir, p), '-vf', "select='eq(n," + (n - parseInt(p, 10)) + ")',scale=in_color_matrix=bt709:in_range=tv,format=rgb24", '-frames:v', '1', one]); const v = alike(one, alone[i])[0]; if (v < worst[0]) worst = [v, n]; }); say(worst[0] > 40, f + ': ' + at.length + ' frames drawn again alone, ' + (worst[0] === 99 ? 'all the same as in the film' : 'frame ' + worst[1] + ' is the least like the film, ' + worst[0].toFixed(1) + ' dB')); }
    if (films.length === 2) { const [v, n] = alike(out(films[1][0]), out(films[0][0]), '960:540'); say(v > 34, 'every frame of 4K against Full HD: the least alike is ' + n + ' with ' + v.toFixed(1) + ' dB'); }
    console.log(bad ? bad + ' to look at' : 'Nothing found. The pictures still have to be looked at, and the sound listened to by a person.'); process.exitCode = bad ? 1 : 0; },
  async choose() { console.log(show(choicePage(path.resolve(args[0] ?? 'choose.json')))); },
};
if (!run[cmd]) { console.log(HELP); process.exit(cmd ? 2 : 0); }
try { await run[cmd](); } catch (e) { console.error(String(e.stderr || e.message).trim()); process.exit(1); }
