"""The beat of a track, and how full each beat is: grid.py <file> [bpm if you know it]
Prints the tempo, the time of the first beat, and rows of 16 beats with low/middle/high in dB under the loudest. Low near 0 = the drums play."""
import sys, subprocess, json, os
import numpy as np
from scipy.signal import butter, sosfilt
SR = 48000
def read(path, channels): return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', str(channels), '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True, check=True).stdout, dtype=np.float32).astype(np.float64).reshape(-1, channels)
def attacks(m, W=480, H=48): # one value per millisecond
    win = np.hanning(W); n = (len(m) - W) // H; out = np.zeros(n); prev = None
    for a in range(0, n, 20000):
        F = np.lib.stride_tricks.sliding_window_view(m[a * H:min(len(m), (a + 20000) * H + W)], W)[::H][:20000] * win; Z = np.log1p(200 * np.abs(np.fft.rfft(F, axis=1)))[:, ::2]
        f = np.maximum(0, np.diff(np.vstack([Z[:1] if prev is None else prev, Z]), axis=0)).sum(1); prev = Z[-1:]; out[a:a + len(f)] = f[:n - a]
    out = np.maximum(0, out - np.convolve(out, np.ones(301) / 301, 'same')); return np.minimum(out, np.percentile(out, 99.5))
def grid(path, bpm=None):
    m = read(path, 1)[:, 0]; f = attacks(m); t = np.arange(len(f)) + 5.0
    def sharp(b): P = 60000 / b; h = np.bincount(((t % P) / P * 240).astype(int), weights=f, minlength=240)[:240]; h = np.convolve(np.r_[h[-6:], h, h[:6]], np.hanning(7) / 3, 'same')[6:-6]; return (h ** 2).sum() / h.sum() ** 2
    lo, hi = (bpm - .5, bpm + .5) if bpm else (88, 176); c = max(np.arange(lo, hi, .02), key=sharp); c = max(np.arange(c - .03, c + .03, .002), key=sharp)
    if abs(round(c * 2) / 2 - c) < .03: c = round(c * 2) / 2 # made with a machine: a whole or a half number
    P = 60 / c; h = np.bincount((t % (P * 1000)).astype(int), weights=f, minlength=int(P * 1000) + 1); s = np.convolve(np.r_[h[-8:], h, h[:8]], np.hanning(9) / 4, 'same')[8:-8]
    low = np.convolve(np.abs(sosfilt(butter(3, 130 / (SR / 2), output='sos'), m)), np.ones(480) / 480, 'same'); n = int(len(m) / SR / P) - 1; best = None; z = s.copy()
    for _ in range(5): # of the sharp attacks, the beat is the one that the low drum shares
        k = int(np.argmax(z)); d = np.abs((np.arange(len(z)) - k + P * 500) % (P * 1000) - P * 500); z[d < 25] = 0
        if s[k] < .1 * s.max(): break
        r = np.mean([max(0, low[a + 1700] - low[a - 480]) for a in ((np.arange(1, n - 1) * P + k / 1000) * SR).astype(int)]) * s[k] ** .5
        if best is None or r > best[0]: best = (r, k / 1000)
    first = best[1] - (P if best[1] > P * .9 else 0); full = []
    for i in range(n): q = m[max(0, int((first + i * P) * SR)):][:int(P * SR)]; S = np.abs(np.fft.rfft(q * np.hanning(len(q)))) ** 2; hz = np.fft.rfftfreq(len(q), 1 / SR); full.append([S[hz < 120].sum(), S[(hz >= 120) & (hz < 2000)].sum(), S[hz >= 2000].sum()])
    full = 10 * np.log10(np.array(full) + 1e-6); return dict(bpm=float(c), first=float(first), full=full - full.max(0))
if __name__ == '__main__':
    g = grid(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else None); near = 60 * json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'film.json'))).get('fps', 60) / g['bpm']
    print('bpm %.3f, first beat at %.3f s, %d beats' % (g['bpm'], g['first'], len(g['full']))); print('framesPerBeat for film.json: %d, which plays the track %.1f%% %s' % (round(near), abs(near / round(near) - 1) * 100, 'faster' if near > round(near) else 'slower'))
    for a in range(0, len(g['full']), 16): print('%4d' % a, ' '.join('%d/%d/%d' % tuple(e) for e in g['full'][a:a + 16]))
