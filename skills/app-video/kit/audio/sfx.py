"""Sounds. Each function returns a stereo array at 48 kHz; v is its loudness. Everything is made here or comes from samples/ (CC0)"""
import os, json
import numpy as np, soundfile as sf
from scipy.signal import butter, sosfilt, sosfiltfilt, resample_poly

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
FILM = json.load(open(os.path.join(ROOT, 'film.json')))
SR = 48000; BEAT = FILM['framesPerBeat'] / FILM.get('fps', 60); N = int(round(FILM['beats'] * BEAT * SR))
rng = np.random.default_rng(7)
_loaded = {}

def sample(name):
    if name not in _loaded: x, _ = sf.read(os.path.join(HERE, 'samples', name + '.flac'), dtype='float64', always_2d=True); _loaded[name] = x / np.abs(x).max()
    return _loaded[name].copy()
def stereo(m, pan=0.0): a = (pan + 1) * np.pi / 4; return np.stack([m * np.cos(a), m * np.sin(a)], 1) * 1.414
def cut(x, d, fade=.05):
    n = min(len(x), int(d * SR)); x = x[:n].copy(); m = min(n, int(fade * SR)); x[n - m:] *= np.linspace(1, 0, m)[:, None] ** 1.5; return x
def pitch(x, semi): r = 2 ** (semi / 12); t = np.arange(0, len(x) - 1, r); i = t.astype(int); f = (t - i)[:, None]; return x[i] * (1 - f) + x[i + 1] * f
def band(x, kind, hz, order=2): return sosfilt(butter(order, np.array(hz) / (SR / 2), kind, output='sos'), x, axis=0)
def hertz(note): return 440 * 2 ** ((note - 69) / 12) # midi note
def mixed(*parts):
    n = max(len(x) for x, _ in parts); y = np.zeros((n, 2))
    for x, g in parts: y[:len(x)] += x * g
    return y

class Track:
    """What is heard, placed on the beats of the film"""
    def __init__(s): s.x = np.zeros((N, 2))
    def add(s, x, beat, pan=0.0):
        i = int(round(beat * BEAT * SR)); x = x[max(0, -i):]; i = max(0, i); n = min(len(x), N - i)
        if n > 0: s.x[i:i + n] += x[:n] * np.array([min(1, 1 - pan), min(1, 1 + pan)])

# ---------- hits: for things that land, and for a new shot ----------
_turn = 0
def clap(v=1.0):
    global _turn; _turn += 1; a, b = 1 + _turn % 4, 1 + (_turn + 1) % 4; return mixed((cut(sample('clap-%d' % a), .4, .2), .6), (np.vstack([np.zeros((420, 2)), cut(sample('clap-%d' % b), .4, .2)]), .4)) * v
def low(note=31, d=.45, v=1.0): n = int(d * 3 * SR); t = np.arange(n) / SR; f = hertz(note) * (1 + 1.2 * np.exp(-t / .05)); return stereo(np.tanh(1.7 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.minimum(1, t / .001) * np.exp(-t / d)) * v
def boom(v=1.0, d=1.1, crash=0.0, top=.3, note=31):
    """The big one: a low note, a drum, a little clap. crash .3 for the reveal and the end card"""
    parts = [(low(note, d * .42), .7), (cut(sample('low-drum'), d, d * .7), .5), (clap(), top)]
    if crash: parts.append((band(cut(sample('crash'), d + .5, d * .9), 'highpass', 1200), crash))
    return mixed(*parts) * v
def tom(semi=0, v=1.0, d=.3): return cut(pitch(sample('tom'), semi), d, d * .6) * v # one thing lands; go up a scale for a row of them
def kick(v=1.0): return mixed((cut(sample('kick'), .3, .12), .8), (low(33, .09), .6)) * v
def hat(v=1.0): global _turn; _turn += 1; return band(cut(sample('hat-%d' % (1 + _turn % 2)), .11, .06), 'highpass', 3500) * v
def drop(d=.6, v=1.0): n = int(d * SR); t = np.arange(n) / SR; f = 420 * np.exp(-t / .16) + 34; return stereo(np.tanh(1.6 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.minimum(1, t / .003) * (1 - t / d) ** 1.4) * v # something loses its power

# ---------- small: for things on a screen ----------
def tick(hz=2400, v=1.0): n = int(.03 * SR); t = np.arange(n) / SR; return stereo(np.sin(2 * np.pi * hz * t) * np.exp(-t / .004) + .4 * rng.standard_normal(n) * np.exp(-t / .0015)) * v
def click(v=1.0):
    n = int(.12 * SR); t = np.arange(n) / SR; x = np.sin(2 * np.pi * 180 * t) * np.exp(-t / .012) * .9 + rng.standard_normal(n) * np.exp(-t / .0012) * .5; k = int(.055 * SR)
    x[k:] += (np.sin(2 * np.pi * 420 * t) * np.exp(-t / .008) * .45 + rng.standard_normal(n) * np.exp(-t / .001) * .3)[:n - k]; return stereo(x) * v

# ---------- air: for things that move ----------
def whoosh(d=.5, peak=.7, low_hz=300, high_hz=5000, v=1.0, width=.8):
    """Air from left to right. peak: where in its length it is loudest. A negative width goes from right to left"""
    n = int(d * SR); t = np.linspace(0, 1, n); x = rng.standard_normal((n, 2)); y = np.zeros_like(x); S = 64; hop = n // S + 1; win = np.hanning(hop * 2)[:, None]
    hz = low_hz * (high_hz / low_hz) ** (np.sin(np.pi * np.clip(t / (2 * peak), 0, 1)) if peak < .9 else t)
    for i in range(-1, S):
        a = i * hop; i0, i1 = max(a, 0), min(a + hop * 2, n)
        if i1 - i0 < 32: continue
        f = hz[min(n - 1, max(0, (i0 + i1) // 2))]; y[i0:i1] += band(x[i0:i1], 'bandpass', [max(40, f * .6), min(20000, f * 1.7)]) * win[i0 - a:i1 - a]
    e = np.where(t < peak, (t / peak) ** 2.4, ((1 - t) / (1 - peak + 1e-9)) ** 1.6); p = np.linspace(-width, width, n); y *= e[:, None] * np.stack([np.clip(1 - p, 0, 1), np.clip(1 + p, 0, 1)], 1); return y / (np.abs(y).max() + 1e-9) * v
def riser(d, v=1.0): n = int(d * SR); t = np.linspace(0, 1, n); tone = sum(np.sin(2 * np.pi * np.cumsum(hertz(m) * 2 ** t) / SR) for m in (53, 60, 65)) / 3; return (whoosh(d, .985, 240, 9000, 1, 0) * .7 + stereo(tone * t ** 3 * .22)) * v # ends on the beat where it is meant to: add(riser(4 * BEAT), beat - 4)

# ---------- notes: for the bed ----------
def pluck(note, d=.22, v=1.0): n = int(d * 4 * SR); t = np.arange(n) / SR; f = hertz(note); return stereo(np.sin(2 * np.pi * f * t + np.sin(4 * np.pi * f * t) * np.exp(-t / .05) * 1.5) * np.minimum(1, t / .003) * np.exp(-t / d)) * v
def bass(note, d, v=1.0): n = int(d * SR); t = np.arange(n) / SR; p = 2 * np.pi * np.cumsum(hertz(note) * (1 + .9 * np.exp(-t / .014))) / SR; e = np.minimum(1, t / .004) * np.exp(-t / (d * .9)); r = int(.03 * SR); e[-r:] *= np.linspace(1, 0, r); return stereo((np.tanh(2.4 * np.sin(p)) * .72 + .16 * np.sin(2 * p)) * e) * v
def pad(notes, d, v=1.0, attack=.5, release=.5, bright=1100):
    n = int(d * SR); t = np.arange(n) / SR; x = np.zeros((n, 2))
    for m in notes:
        for det, pan in ((-.07, -.8), (.05, .8), (0, 0)): f = hertz(m + det) * (1 + .0016 * np.sin(2 * np.pi * (.23 + .1 * det) * t + m)); x += stereo(2 * ((np.cumsum(f) / SR + rng.random()) % 1) - 1, pan) / len(notes) / 3
    return band(x, 'lowpass', bright, 3) * (np.minimum(1, t / attack) * np.minimum(1, (d - t) / release))[:, None] * v * 2.2
