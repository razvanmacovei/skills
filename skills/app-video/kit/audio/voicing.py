"""Puts the parts of a take (audio/voice/<name>.mp3 and .json) at their beats"""
import os, json, sys
from sfx import *
from grid import read
def voice(name, say):
    """say: (words, beat) or (words, beat, 'word'), in the order of the script: the part starts at the beat, or the word inside it does"""
    base = os.path.join(HERE, 'voice', name); vo = np.zeros((N, 2))
    if not os.path.exists(base + '.mp3'): sys.exit('there is no take audio/voice/%s.mp3: see audio/voice.py' % name)
    J = json.load(open(base + '.json'))['alignment']; text = ''.join(J['characters']); st = J['character_start_times_seconds']; raw = read(base + '.mp3', 1)[:, 0]
    lev = np.sqrt(np.convolve(raw ** 2, np.ones(480) / 480, 'same')) + 1e-6
    def calm(s): a, b = max(0, int((s - .14) * SR)), max(1, int((s + .10) * SR)); return a + int(np.argmin(lev[a:b])) # a cut is made where the voice is quietest near the letter
    at, p = [], 0
    for words, *_ in say:
        i = text.find(words, p)
        if i < 0: sys.exit('the take does not say "%s" at that place: the words of SAY are parts of audio/script.txt, in its order' % words)
        at.append(i); p = i + len(words)
    ends = [i + len(w[0]) for i, w in zip(at, say)]; cut = [calm(st[i]) if st[i] > .06 else 0 for i in at]; parts = []
    for k, (words, beat, *word) in enumerate(say):
        e = ends[k]
        while e < len(text) and text[e].isspace(): e += 1
        z = len(raw) if e >= len(text) else calm(st[e]); x, l = raw[cut[k]:z], lev[cut[k]:z]; q = np.flatnonzero(l > .012 * lev.max()); on, off = q[0], q[-1]; t0 = beat * BEAT
        if word: w = text.find(word[0], at[k], ends[k]); t0 -= st[w if w >= 0 else sys.exit('"%s" is not in "%s"' % (word[0], words))] - st[at[k]]
        a, b = max(0, on - int(.03 * SR)), min(len(x), off + int(.09 * SR)); y = x[a:b].copy(); r1, r2 = min(on - a, int(.012 * SR)) + 48, min(b - off, int(.08 * SR)) + 48
        y[:r1] *= np.linspace(0, 1, r1); y[-r2:] *= np.cos(np.linspace(0, np.pi / 2, r2)); parts.append((words, t0, y, (on - a) / SR, (off - on) / SR, np.sqrt((x[on:off] ** 2).mean())))
    mid = np.median([p[5] for p in parts]); busy = 0
    for words, t0, y, lead, long, r in parts: # a part that is said more quietly comes up a little
        late = busy + .05 - t0 if t0 < busy + .05 else 0; t0 += late; busy = t0 + long; j = max(0, int((t0 - lead) * SR)); n = max(0, min(len(y), N - j)); vo[j:j + n] += (y[:n] * np.clip(mid / r, .75, 1.35))[:, None]
        print('voice  beat %5.1f to %5.1f  %s%s' % (t0 / BEAT, busy / BEAT, words, '   LATE by %.2f s, the part before is still speaking' % late if late > .02 else '') + ('   RUNS OVER THE END' if busy * SR > N else ''))
    return vo
