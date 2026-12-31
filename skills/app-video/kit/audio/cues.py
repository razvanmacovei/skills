"""What is heard in this film, in beats. This is the demo; replace it together with film/scenes.js.
fx: hits and air, perc: things that land, ui: clicks and ticks on a screen. A sound belongs to something that is seen"""
from sfx import *

# how loud the music is, in dB, at these beats; and where it sinks behind a wall, for a moment in which something fails
LEVEL = [(0, -4), (3.9, -4), (4, -3), (20.9, -3), (21, 0), (24, -1), (26, -40)]
MUFFLED = []
VOICE = None # the name of a take in audio/voice, and what it says when: (words, beat) or (words, beat, the word in it that falls on the beat)
SAY = [("Bramblo.", 21), ("Every order in its place.", 22.5)]
DRUMS = (4, 21) # only for the stand-in bed: from the first scene to the end card

def cues(fx, perc, ui):
    # the name
    fx.add(boom(.5, 1.3), 0); fx.add(whoosh(.5, .9, 240, 5200, .3), 1.5 - .45 / BEAT); fx.add(boom(.9, 1.6, .28), 1.5)
    # the orders fall, one here, one there
    fx.add(whoosh(.45, .8, 300, 4200, .26, -.4), 3.3); fx.add(boom(.6, 1.0), 4)
    for i in range(9): perc.add(tom([0, 3, 5, 7, 10][i * 3 % 5] - 5, .6, .16), 4.35 + i * .11, pan=((i * 5) % 9 - 4) / 6)
    # every order that lands is one step up
    fx.add(whoosh(2.0, .5, 180, 2600, .26, .8), 8)
    for i in range(18): n = 8.15 + i * .155; fx.add(whoosh(.4, .6, 400, 3200, .16, .6), n); perc.add(tom([-2, 0, 3, 5, 7, 10, 12][i % 7] + (5 if i > 8 else 0), .8, .18), n + 1.24, pan=[-.2, .3, .6][i % 3]); ui.add(tick(1500 + 70 * i, .2), n + 1.26)
    fx.add(boom(.9, 1.3, .22), 12)
    # the screen: up, press, four labels
    fx.add(whoosh(.45, .8, 300, 4600, .28, .3), 13.3); ui.add(click(1.0), 15.7); fx.add(boom(.5, .8, 0, .05), 15.9)
    for i in range(4): ui.add(tick(1900 + 220 * i, .6), 15.92 + i * .18, pan=.4)
    # one word, one hit
    for i in range(3): fx.add(boom(.8, .8, 0, .5), 18 + i)
    fx.add(riser(2 * BEAT, .25), 19)
    fx.add(boom(1.1, 1.8, .5), 21); ui.add(tick(2300, .2), 21.8)

def bed(music):
    """Stands in while there is no music, so that a draft has a pulse. A film that goes out gets a real track: see film.json"""
    chords = [(45, 57, 60, 64), (41, 57, 60, 65), (48, 55, 60, 64), (43, 55, 59, 62)]; end = FILM['beats']
    for b in range(0, end, 4):
        root, *up = chords[b // 4 % 4]; music.add(pad(up, 4.3 * BEAT, .30), b)
        for k in range(8):
            at = b + k * .5
            if DRUMS[0] <= at < DRUMS[1]: music.add(pluck(up[k % 3] + 12, .16, .16), at, pan=-.3 + .6 * (k % 2)); music.add(hat(.10 if k % 2 else .05), at)
        for k in range(4):
            if DRUMS[0] <= b + k < DRUMS[1]: music.add(kick(.55), b + k); music.add(bass(root - 12, .42, .30), b + k + .5)
