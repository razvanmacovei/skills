"""The sound of the film: music, effects, one loudness. Writes out/mix.wav; mix.py --measure <file> only measures"""
import sys, re, subprocess, os
from fractions import Fraction
import numpy as np, soundfile as sf
from scipy.ndimage import minimum_filter1d
def measure(path): s = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr; s = s[s.rindex('Summary'):]; return float(re.search(r'I:\s+(-?[\d.]+)', s)[1]), float(re.search(r'Peak:\s+(-?[\d.]+)', s)[1])
if sys.argv[1:2] == ['--measure']: print('%.1f LUFS, peak %.1f dB' % measure(sys.argv[2])); sys.exit()
from sfx import *
from pedalboard import Pedalboard, Reverb, Compressor, HighpassFilter, HighShelfFilter, PeakFilter
from grid import grid, read
import cues as C
TARGET = -14.3 # what the web plays without turning it down
db = lambda v: 10 ** (np.asarray(v) / 20); t = np.arange(N) / SR / BEAT
def run(x, *fx): return Pedalboard(list(fx))(x.T.astype(np.float32), SR).T.astype(np.float64)
def loud(x): p = os.path.join(ROOT, 'out', '.part%d.wav' % os.getpid()); sf.write(p, x, SR, subtype='FLOAT'); v = measure(p); os.remove(p); return v
def limit(x, ceil=db(-1.7), L=240): # looks ahead 5 ms and measures between the samples
    pk = np.abs(resample_poly(x, 4, 1, axis=0)).max(1).reshape(-1, 4).max(1); g = minimum_filter1d(np.minimum(1, ceil / (pk + 1e-9)), 2 * L + 1); w = np.hanning(2 * L + 1); return x * np.minimum(np.convolve(np.pad(g, L, mode='edge'), w / w.sum(), 'valid'), 1)[:, None]

os.makedirs(os.path.join(ROOT, 'out'), exist_ok=True); M = FILM.get('music'); music = np.zeros((N + SR, 2)); note = ''
if M:
    path = os.path.join(ROOT, M['file']); g = grid(path, M.get('bpm')); r = 60 / BEAT / g['bpm'] # the track is played a little faster or slower, so that its beats are whole frames
    if abs(r - 1) > .03: sys.exit('the track has %.1f bpm and the film %.1f: set framesPerBeat to %d' % (g['bpm'], 60 / BEAT, round(60 * FILM.get('fps', 60) / g['bpm'])))
    q = Fraction(r).limit_denominator(4000); x = resample_poly(read(path, 2), q.denominator, q.numerator, axis=0); first = g['first'] / r; F = int(.012 * SR); lead = int(.006 * SR)
    for a, b, s in M.get('map') or [[0, FILM['beats'], 0]]: # beats a to b of the film take the track from its beat s
        i = int((first + s * BEAT) * SR) - lead; n = int(round((b - a) * BEAT * SR)); j = int(round(a * BEAT * SR)) - lead; seg = np.zeros((n + F, 2)); i0 = max(0, i); part = x[i0:i + n + F]; seg[i0 - i:i0 - i + len(part)] = part
        w = np.ones(n + F); w[:F] = np.sin(np.linspace(0, np.pi / 2, F)); w[-F:] = np.cos(np.linspace(0, np.pi / 2, F)); k = max(0, -j); music[j + k:j + n + F] += (seg * w[:, None])[k:]
    note = '%s, %.1f bpm, played %+.1f%%' % (os.path.basename(path), g['bpm'], (r - 1) * 100)
else: T = Track(); C.bed(T); music[:N] = T.x; note = 'no music in film.json: the stand-in bed'
music = music[:N]; fx, perc, ui = Track(), Track(), Track(); C.cues(fx, perc, ui)

m = music.copy(); wall = band(m, 'lowpass', 320, 3) * db(-3)
for a, b in C.MUFFLED: k = np.interp(t, [a, a + .06, b - .04, b], [0, 1, 1, 0])[:, None]; m = m * (1 - k) + wall * k
m *= db(np.interp(t, *zip(*C.LEVEL)))[:, None]
hit = np.maximum(sosfiltfilt(butter(1, 8 / (SR / 2), output='sos'), np.abs(fx.x).max(1)), 0); m *= db(-15.5 - loud(music)[0]) * (1 - .3 * np.clip(hit / .8, 0, 1))[:, None] # the music steps back for a hit
f = run(fx.x, HighpassFilter(32)) * db(-5.5) + run(perc.x, HighpassFilter(80), HighShelfFilter(4500, 3), Compressor(-16, 2.5, 6, 80)) * db(-3.5) + run(ui.x, HighpassFilter(200)) * db(-5)
f += (run(fx.x, HighpassFilter(220), Reverb(room_size=.7, damping=.45, wet_level=1, dry_level=0, width=1)) * .3 + run(perc.x, HighpassFilter(250), Reverb(room_size=.35, damping=.5, wet_level=1, dry_level=0, width=1)) * .22 + run(ui.x, HighpassFilter(250), Reverb(room_size=.4, damping=.5, wet_level=1, dry_level=0, width=1)) * .25) * db(-8)
vs = 0
if getattr(C, 'VOICE', None):
    from voicing import voice
    v = voice(C.VOICE, C.SAY)
    if v.any(): # it is always at the same level, and music and effects make room for it
        vs = run(v, HighpassFilter(75), PeakFilter(260, -2, .9), PeakFilter(3600, 1.5, .8), Compressor(-22, 2.6, 6, 120), HighShelfFilter(9000, 1.5)); room = run(vs, HighpassFilter(300), Reverb(room_size=.42, damping=.6, wet_level=1, dry_level=0, width=1)) * db(-17); vs = (vs + room) * db(-13.9 - loud(vs)[0])
        duck = db(-6.5 * np.clip(1.6 * sosfiltfilt(butter(1, 2.2 / (SR / 2), output='sos'), (np.abs(vs).max(1) > .02).astype(float)), 0, 1))[:, None]; m = m * duck; f = f * duck
mix = m + f + vs; gain = TARGET - loud(mix)[0]
for _ in range(6):
    y = mix * db(gain); y = limit(np.where(np.abs(y) < .6, y, np.sign(y) * (.6 + .4 * np.tanh((np.abs(y) - .6) / .4)))); l = loud(y)
    if abs(l[0] - TARGET) < .15: break
    gain += TARGET - l[0]
e = int(.4 * SR); y[-e:] *= np.linspace(1, 0, e)[:, None] ** 1.5; out = os.path.join(ROOT, 'out', 'mix.wav'); sf.write(out, y, SR, subtype='PCM_24')
rms = lambda v, a, b: 20 * np.log10(np.sqrt((v[int(a * BEAT * SR):int(b * BEAT * SR)] ** 2).mean()) + 1e-6)
print('%s; %.1f LUFS, peak %.1f dB' % (note, *l)); print('beats: music/effects in dB. Effects more than 4 over the music shout, more than 10 under it are not heard')
print('  '.join('%d-%d: %.0f/%.0f' % (a, min(a + 4, FILM['beats']), rms(m * db(gain), a, a + 4), rms(f * db(gain), a, a + 4)) for a in range(0, FILM['beats'], 4)))
