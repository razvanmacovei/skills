# Techniques, one by one

Letters point to [scenes.html](scenes.html), numbers in brackets to [page.html](page.html). Which one to take, and for how long, is in [SKILL.md](SKILL.md).

## An arrival
- Move the box or its content, never both.
- A group enters as one gesture. Lead with what matters most and give it the longest way; the rest follows at steps of 50 to 80 ms with less travel, and decoration only fades. All have started within 300 ms.
- Nothing that takes the focus stands inside a figure that waits hidden: Tab would land on something invisible.
- Count a figure as seen when a third of it is in the window, or when it fills a third of the window. A share of the figure alone never happens for a figure higher than a low window.

## A demo that acts out the product
- Tell one sentence: "somebody drops a receipt, and the form fills itself". Who acts, what they touch, what changes. One choice, one result.
- Build it from the product's own parts, words and colours, with every size in `em`: one number then makes it larger or smaller as a whole, and a new version of the product changes one file.
- The pointer moves first, rests a moment, presses (it gets a little smaller), and only then the thing answers. A result without a cause explains nothing.
- The chosen thing reacts, the others step back. The result stays long enough to be read, about a third of the round.
- One clock for the whole scene, all parts in percent of it, or they drift apart.
- Beside it stands the sentence it shows. The scene itself is hidden from a screen reader, or has a label that tells the story.

## A figure that shows a change
- Parts that move together share keyframe percentages and curves, or they drift apart. The starter keeps a parcel at the tip of its line over two corners this way.
- At a corner the speed must not drop: end the curve of the first leg and begin the curve of the last one at the speed of the straight part between them.

## A loop
- It begins and ends on the resting picture, and moves back to the start while it is invisible. Then nothing jumps when it starts, repeats, pauses or plays again.
- Percentages of an element that is as wide as its track are percentages of the way, at every width.

## Linked to the scroll
- `animation-timeline` stands after the `animation` shorthand, which resets it. Look at the built CSS too: a minifier that merges the two breaks it silently.
- Some engines want a duration that is not zero: write `1ms`.
- `view()` and `scroll()` take the nearest scrolling ancestor, and `overflow: hidden` makes one. Use `overflow: clip`.
- Without support the part is simply there, or absent when it only decorates.

## A pinned scene
- No scroll handler is needed for steps. Invisible marks in the section and an observer whose area ends at the middle of the window give the step. Let that area reach far above the window: with a narrow one, a reader who jumps past the scene comes back to its first step.
- When a value must follow the hand continuously, use a named view timeline. A script that writes progress sleeps when the scene is far away or the value stands still, and writes to the element that moves.
- The stage is as high as the window minus the header. If its content does not fit into the lowest window that pins it, it is too much for one scene.
- The scene stays when the visitor presses pause: it only moves with the hand, and unpinning it would shorten the page in the middle of reading.

## A living canvas
- Cap the pixel ratio at 2. Stop the frames when it is out of view or nothing changes, and draw a single still picture when motion is reduced or paused. It is `aria-hidden`, absent on a phone, and carries no information.
- Colours: read them resolved, from `color` or `accent-color` of the canvas. A custom property with `light-dark()` comes back as text. Read them again when the theme changes.

## Page to page
- Both pages opt in and share one origin. A file opened from the disk shows nothing: test on a local server.
- A `view-transition-name` occurs once per page, or the whole transition is skipped.

## Springs, gestures, interruption
- While the finger is down there is no easing and no delay: the thing is the finger. Take the offset of the grip into account, or it jumps by it at the first move.
- After the release a spring takes over with the speed of the hand. A quick flick counts as much as a long way: decide on place plus speed times about .12 s. Held still for 80 ms before the release means no throw.
- Past the end it gives way by a quarter of the way. A hard stop feels broken.
- It can be caught in flight, and a second press turns it round from where it is.
- `touch-action` leaves the other axis to the scroll. Pointer capture starts with the first real movement, so that a plain press stays a click.
- There is a real control underneath, radio buttons for example, and with the keyboard the thumb is there at once.
- Overshoot belongs to something the hand has thrown. A panel that a button opens has none.
