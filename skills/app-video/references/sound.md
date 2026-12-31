# Sound

Nobody hears your mix before the owner does: you cannot listen. So measure, keep to the rules here, and say so.

## Choose a track

Free libraries with a clear licence exist (Mixkit, Pixabay, Free Music Archive, YouTube Audio Library); read the licence of the
track for the places where the film is shown, and note it in `brief.md`. Offer two or three with a link and say how
each one is built. Good for this: instrumental, 110 to 130 bpm, a calm start, a clear lift, a hit to end on.

```
.venv/bin/python audio/grid.py audio/music/track.mp3 [bpm if known]
```

prints the tempo, the `framesPerBeat` for `film.json`, and how full every beat is. Write into `film.json`:

```json
"music": { "file": "audio/music/track.mp3", "bpm": 124, "map": [[0, 4, 160], [4, 8, 28], [8, 24, 32]] }
```

A row `[a, b, s]` means: beats a to b of the film take the track from its beat s. Jump only from a bar to a bar (steps of 4),
and let the drums start where the film turns: at the first big change, and again at its strongest scene. The last row ends
the film on a hit with room to ring. Without music the kit plays a stand-in bed; no film goes out with it.

Without a track, a score written in `bed()` of `cues.py` for the cuts of this film works too, and has no licence to ask for.

## Voice

Write the sentences into `audio/script.txt`, one per line: about one and a half words for each second of the film. Key: `ELEVENLABS_API_KEY`.

```
.venv/bin/python audio/voice.py find female conversational
.venv/bin/python audio/voice.py take anna <voice id>
```

`take` prints pace, melody and damage. Take a lively and natural one: 2.1 words a second was too slow for an owner, 2.5 was right. Offer five of the kind the
owner likes. Then set `VOICE` and `SAY` in `cues.py`; `node film.mjs sound` prints the beat at which each part starts and ends.

- The word falls on the picture it names. When the voice changes, the cuts are set again.
- After a question or before a one-word answer ("Done.") leave a third of a second more than seems enough.
- Music and engines go down under words by themselves. A last word that is cut off in the take needs a new take.

## Cues

`audio/cues.py` says what is heard at which beat, with the sounds of `audio/sfx.py`. A sound belongs to something that is
seen: `boom` for a new shot, `whoosh` for what crosses the picture (its peak on the fastest moment), `tom` for what lands, one
step up for each in a row, `click` and `tick` for a screen, `riser` into the end card, `drop` when something loses power. Three
big booms with a crash are enough for a whole film.

When a scene moves in time, its cues move with it. `LEVEL` turns the music down under the name and out at the end,
`MUFFLED` puts it behind a wall for a moment in which something fails.

`node film.mjs sound` prints music and effects per four beats. The mix is set to -14.3 LUFS, which the web plays as it is.
