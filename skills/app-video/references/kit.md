# Kit

`film/scenes.js` is a working film of thirteen seconds; read it first, it uses nearly everything. A comment above each function
says what it takes.

| File | What you get |
| --- | --- |
| `shots.js` | `shot(name, from, to, make, { fast })` one scene · `screenShot(name, from, to, { panel, text, state, scale })` a scene with only the product · `headline(text, { size, place })`, then `line.play(now, from, to)` · `overlay(...)` the flat layer · `shade()`, `halo(w)` darkness behind words · `style` the variants of `--style` · `BEAT` seconds in a beat |
| `stage.js` | `stage(renderer, {...})` light and floor, then `st.world(camera, { dof, focus, expo })` · `camera(fov)`, `flight(keys)` · `blocks(list, kinds)` a crowd of cubes with `place`, `tint`, `done` · `tray(w, d, { label, color })` · `hop(a, b, up)` a way through the air, `trail(points, { color })` its light · `onScreen(point, camera)` · `canvasTexture(w, h, draw)` |
| `ui.js` | `new Panel(w, h, draw, { sharp })` a drawn window, `panel.paint(state)` · the ink in `draw`: `glass text icon chip button tick bar line rect pointer` · `tag(text, { dot, icon })` a label for the picture · `C` the colours |
| `type.js` | `type(text, {...})` a line with movable letters, `fit` the same but never too wide · `mark(product.logo, height, colours)` the logo |
| `audio/voice.py` | finds voices, says the script, measures the takes |
| `engine.js` | `settle` arrives, `soft` travels, `spring` bounces, `E` more curves · `span(v, a, b)` where v is between a and b · `lerp clamp hash srgb V3` |

`at(now)` returns `{ world, overlay, bg, bloom, threshold, vignette, fade }`, all optional: `bloom` is the glow of bright colours
(0 for a screen, .1 to .3 for a scene), `fade` 0..1 takes the whole picture to black.

## Rules that are not in the code

- `at(now)` is asked many times per frame for moments in between, in any order, by several browsers at once. Everything
  follows from `now`: no counters, no `Math.random`, no state kept from the frame before. Chance comes from `hash(n)`.
- Draw canvases in `paint(now)`, once per frame. Drawing one in `at` makes a render ten times slower.
- What an object is and where it stands belongs in one table that all scenes read (`ORDERS`, `heap`, `home` in the demo).
  Otherwise the viewer sees things jump at a cut.
- `check` finds two blocks in one place in every frame. It does the same for a crowd of your own that has a `clash()` and
  went through `watch` of `shots.js`; copy the few lines from `blocks`.
- What should not show in the floor goes into `st.hidden`: labels, and trails that would draw a second line.
- A material that you change with `onBeforeCompile`: look at a still at once, a typing error there gives a black object.
- Mark quick moments with `fast` in `shot`, they get twice the samples. Copies of a letter side by side mean too few.
- Numbers in `still`, `sheet` and `cues.py` are beats of the film; `now.b` counts from the start of the shot.

## Time and size

Say a time only after the first tenth is printed: a heavy scene (a shader like a black hole) takes several times as long as the rest. A film of 42 s with
such a scene took 6 minutes as a draft, 25 in Full HD, 100 in 4K. On a laptop with a good graphics chip a draft of 30 s takes about 3 minutes, Full HD 8, 4K 25. The laptop has to be plugged
in and stay open. `--go-on` finishes a final that was interrupted. `jobs` in `film.json` is how many browsers draw at once;
three is right for most machines. 4K is for big screens and YouTube, Full HD is enough for a site, chat and social media.
The master in `out/` takes about 70 MB per second of Full HD and 250 MB of 4K. Keep it as long as somebody may still wish
for a change.

The kit was built and tried on macOS. On Linux and Windows the flags for the graphics chip in `lib/browser.mjs` are
untested; if a still is black or very slow, look there first.

## Your own world

Cubes are one possible world, chosen because a crowd of equal things shows sorting, moving, failing and growing. Another
product may need cards, a map, a phone, a road. Build it from three.js in its own file beside `stage.js`, with instanced meshes for
crowds, and keep `stage`, `flight`, `headline` and `Panel`.

A headline font other than Manrope: see the top of `film/type.js`. A font has a licence too.
