# Look

## What to ask with pictures

An owner cannot answer "which style?", and answers "which of these four?" in a minute. Draw real frames of this film, not
mood pictures: the main object in up to five materials, the window of the product, how much of the room is lit, how a
change or a movement is shown. Keep the camera, the words and the moment the same within a section, so that only the
question differs.

In `scenes.js` read `style.cubes` and the like from `shots.js`, with your pick as the default, then:

```
node film.mjs still 9 --style cubes=glass --to choose/glass
```

`choose.json` is described at the top of `lib/choose.mjs`. Words of the page in another language go into `labels`.

## Things belong to the world

The most frequent correction: objects that look pasted in. Before a scene is shown, each of them has

- **the light of the place**: its colour and direction on the edges, a shadow or a glow where it stands near something bright;
- **a true size** beside its neighbours and in the room. A bottle is not as big as a planet, and too big is the usual fault;
- **a reason to move**: it falls faster as it comes closer, turns with what carries it, stretches, disappears behind an edge;
- **an identity**: a colour, a form and an invented name on it. No grey stand-ins, and no two alike in a crowd.

When somebody takes, brings or changes a thing, it happens in one shot without a cut, with the same thing before and after. All scenes
share one place and one light, the plain screens in the middle too, or the film falls into pieces.

A real thing (a black hole, a planet, a cloud) is built from reference pictures, side by side with them. What still looks fake after two
tries is replaced by something else: clouds became a planet at sunrise.

Pages and templates are drawn from the real ones: their layout, sections and full texts, each one different. The one that is picked
is the richest. Grey bars instead of text look like a mock-up. Photos that code cannot draw may come from an image model, made from
a frame of your own object as reference, with the owner's key.

## What looks expensive

- **One light, one subject.** Light the thing that acts and let the rest nearly disappear. On black, a soft reflection in the
  floor and a shadow under each object keep things from floating.
- **A pointer is an arrow,** without a name on it.
- **Few colours.** Black, white, the brand, and the colours the objects bring with them. Full colours: pale ones look cheap
  on black. Two strong colours that touch mix into a third when they move fast; put a calmer one between them.
- **Things are made of something.** Rounded edges, a lighter top, a face with an icon. Logos and icons, not letters.
- **Screens as black glass**, without a border, drawn in the words of the real product, with invented data that adds up.
  If 14 are paid and 2 are open, the total says 16.
- **Headlines on one line** through the whole film (`headline` does it), and nothing readable behind them (`shade`). The upper
  quarter of the picture belongs to them: what acts or flies stays below y 260 of the overlay (`onScreen` tells you where
  a point is).
- **The camera never stops and never shakes.** One `flight` per shot. Things that arrive use `settle`, things that travel
  use `soft`; only a logo or a chip may bounce.
- **A line of light** along the way makes a movement readable. It fades when the thing lands.
- The end is quiet: everything out, the logo in, then nothing moves except one light over the logo.
