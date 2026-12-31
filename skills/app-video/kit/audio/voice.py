"""The voice, from ElevenLabs. The key is read from the environment (ELEVENLABS_API_KEY) and never written anywhere.
voice.py find [female|male] [word ...]      voices of the library, with what they are good for
voice.py take <name> <voice id> [--stability .5] [--speed 1.0] [--model eleven_v3] [--seed 7]     says audio/script.txt: audio/voice/<name>.mp3 and .json
voice.py judge [name ...]                   pace, melody and damage of the takes, in numbers"""
import sys, os, json, base64, argparse, urllib.request, urllib.error, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__)); DIR = os.path.join(HERE, 'voice'); API = 'https://api.elevenlabs.io'
def ask(path, body=None):
    key = os.environ.get('ELEVENLABS_API_KEY') or sys.exit('ELEVENLABS_API_KEY is not set')
    q = urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {'xi-api-key': key, 'content-type': 'application/json'})
    try: return json.load(urllib.request.urlopen(q, timeout=180))
    except urllib.error.HTTPError as e: sys.exit('ElevenLabs says %d: %s' % (e.code, e.read()[:400].decode('utf8', 'replace')))
def script(): return '\n'.join(l.strip() for l in open(os.path.join(HERE, 'script.txt'), encoding='utf8') if l.strip())
def find(a):
    q = {'page_size': 30, 'sort': 'usage_character_count_1y', 'language': a.language}
    if a.words and a.words[0] in ('female', 'male'): q['gender'] = a.words.pop(0)
    if a.words: q['search'] = ' '.join(a.words)
    for v in ask('/v1/shared-voices?' + urllib.parse.urlencode(q))['voices']: print(v['voice_id'], '|', v['name'], '|', v.get('age'), v.get('accent'), v.get('descriptive'), v.get('use_case'), '|', (v.get('description') or '')[:140].replace('\n', ' '))
def take(a):
    if len(a.words) != 2: sys.exit('take <name> <voice id>')
    name, vid = a.words; r = ask('/v1/text-to-speech/%s/with-timestamps?output_format=mp3_44100_192' % vid, {'text': script(), 'model_id': a.model, 'seed': a.seed, 'voice_settings': {'stability': a.stability, 'similarity_boost': .8, 'style': 0, 'use_speaker_boost': True, 'speed': a.speed}})
    os.makedirs(DIR, exist_ok=True); open(os.path.join(DIR, name + '.mp3'), 'wb').write(base64.b64decode(r['audio_base64'])); json.dump({'voice': vid, 'text': script(), 'alignment': r['alignment']}, open(os.path.join(DIR, name + '.json'), 'w')); judge([name])
def judge(names):
    import numpy as np; from grid import read; SR = 48000
    for n in names or sorted(f[:-4] for f in os.listdir(DIR) if f.endswith('.mp3')):
        x = read(os.path.join(DIR, n + '.mp3'), 1)[:, 0]; J = json.load(open(os.path.join(DIR, n + '.json')))['alignment']; T = ''.join(J['characters']); st, en = J['character_start_times_seconds'], J['character_end_times_seconds']; f0 = []
        for a in range(0, len(x) - 2400, 480):
            w = x[a:a + 2400] * np.hanning(2400)
            if np.sqrt((w ** 2).mean()) < .008: continue
            F = np.fft.irfft(np.abs(np.fft.rfft(w, 4800)) ** 2); k = 114 + int(np.argmax(F[114:738])); f0 += [SR / k] if F[k] > .45 * F[0] else []
        st12 = 12 * np.log2(np.array(f0) / np.median(f0)) if f0 else np.zeros(1); st12 = st12[abs(st12) < 11]; said = i = 0
        for l in T.split('\n'): said += en[i + len(l) - 1] - st[i] if l else 0; i += len(l) + 1
        tail = np.sqrt((x[-int(.03 * SR):] ** 2).mean()); bad = (['CLIPPED'] if (abs(x) > .995).sum() > 3 else []) + (['THE LAST WORD IS CUT OFF, take it again'] if tail > .02 * abs(x).max() else [])
        print('%-14s %.1f s, %.1f words a second, pitch %.0f Hz, melody %.1f semitones %s' % (n, len(x) / SR, len(T.split()) / said, np.median(f0) if f0 else 0, st12.std(), ' '.join(bad)))
if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('do', choices=['find', 'take', 'judge']); p.add_argument('words', nargs='*')
    for k, v in [('model', 'eleven_v3'), ('language', 'en'), ('stability', .5), ('speed', 1.0), ('seed', 7)]: p.add_argument('--' + k, default=v, type=type(v))
    a = p.parse_args(); find(a) if a.do == 'find' else take(a) if a.do == 'take' else judge(a.words)
