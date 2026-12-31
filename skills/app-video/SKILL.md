---
name: app-video
description: "Make a video of an app or a product from code: 3D graphics, big type and drawn screens cut to music, with or without a voice, in Full HD or 4K. Use for a launch film, a feature demo, a teaser, a product tour or an ad, in 16:9, and to change a video made this way."
---

# App video

A film of about 10 to 60 seconds about an app or a product: a launch, one feature, a tour, an ad. With a voice or without. The picture is always 16:9: no vertical ads and no App Store
previews for a phone, so say that before you start when somebody asks for one. Every frame is drawn by code (three.js in a hidden Chrome, ffmpeg), so
one scene can change in minutes, down to a single word. You write `film/product.js`, `film/scenes.js` and
`audio/cues.py`; the kit draws, mixes, checks and exports.

**Story first.** The picture is cheap and a wrong story is not: it costs every draft made on it. A viewer who knows the
product must find nothing false in it.

The owner decides three times: the story, the look, the draft. Everything between is yours. When the owner leaves these to
you as well ("you decide"), go on without asking: write down what you chose and why in `brief.md`, skip the page of step 3,
and stop at a draft; only a final still needs their word. Answer in the owner's language; the words on the screen are in the
language of the audience.

## Start

```
mkdir -p <film> && cp -R <this skill>/kit/. <film>/ && bash <film>/setup.sh
```

`<film>` is a new folder outside the skill. It ends by listing the shots of the demo. `node film.mjs` prints every command. For a film that exists already, go to the
step that the change touches: a word or a colour goes to 5, another order or another claim goes back to 2.

## 1. Brief

Find out what you can from the product itself, then ask once, in one message, only for what is missing: what is launched
and when, who watches and where it is shown, how long, with a voice or not, what must be in it, what may not be shown, name, logo as svg,
colours, a film they like. Give a default for each question. A voice is made by ElevenLabs: it needs a key
(`ELEVENLABS_API_KEY`) and uses paid credits, so ask for both now. Without a key the film has no voice. Write the answers to `brief.md` in the film folder.

Done when every item has an answer or the word "yours".

## 2. Story

Read [references/story.md](references/story.md). Follow one customer through the product in its code, its docs, its screens
and its public page, and write `facts.md`: every thing the film may say or show, each with where you saw it. Then write
`story.md`, one row per shot: beats, words on the screen, what is seen, which facts it stands on.

Show the owner the rows as a short list. Do not draw anything yet.

Done when every word, number and event in `story.md` points to a fact, and the owner said yes to the story.

## 3. Look

Read [references/look.md](references/look.md). Build the one or two scenes that carry the film first: the opening,
and the one in which the product does its work. They get the corrections, so they get the time. Then draw each open question in
two to five ways with `--style`, and give the owner a page to pick from: `node film.mjs choose choose.json`. Mark the one
you would take.

Done when the picks are in `brief.md`.

## 4. Music and voice

Read [references/sound.md](references/sound.md). The track and the voice come before the timing, because the cuts
fall on beats and on words. A voice is picked by ear: five takes of the real script, of the kind the owner likes, on the page of `choose.mjs`, with your pick.

No track yet does not hold up a draft: leave `music` at null, set `framesPerBeat` to 30, and set `DRUMS` in `cues.py`.

Done when `film.json` holds the track, `framesPerBeat` and the map, or the owner knows that the track is still open, and
`story.md` has the beats of every shot.

## 5. Draft

Read [references/kit.md](references/kit.md), write the scenes and the cues, and work with `still` until each scene is right:
`still --cuts` shows the first, the middle and the last frame of every shot. Then `node film.mjs draft`,
`check`, and `sheet` over the whole film. Look at every sheet yourself before the owner sees anything, with the list in
[references/checks.md](references/checks.md).

Hand over the draft as a file where the owner looks for files, with what changed, the seconds to look at, and what you are not
sure of. Name what you would still improve yourself. A correction holds for every scene it fits, and for all later drafts: keep the list in
`brief.md`. Repeat until the owner says it is right. **Only drafts
until then**: a final of a film that still changes is thrown away.

Done when the owner said yes to a draft that they watched.

## 6. Final

Let somebody who did not make it look before the long render: a fresh agent that gets what
[references/checks.md](references/checks.md) lists under "The other eyes", and reports only what is broken or false. Repair, then
`node film.mjs final`, `check`, and `--4k` when a big screen or YouTube needs it. After that a wish for one scene is
`--only <shot>`, for both sizes.

Full HD first, hand it over, then 4K. Do not touch `film/` while one runs: a browser that starts later reads the changed files.
A render that was stopped goes on with `--go-on`.

Done when `check` finds nothing and you have looked at a sheet of the final itself.

## 7. Hand over

One file per size, with a short name, where the owner looks for it; old drafts go away once the owner has the final. Say
what they still have to do, from the end of [references/checks.md](references/checks.md): listen to it, the licence of the
music, the logos of others, the date before which it stays private.
