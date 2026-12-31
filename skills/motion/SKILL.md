---
name: motion
description: "Whether, how and how long something moves on a web page or in an app: entrances, figures that play, scenes tied to the scroll, product demos, assistant states, press and hover, gestures. Use when you add, change, judge or remove an animation or a transition, or when something moves too much or feels cheap."
---

# Motion

Two files show every technique at work, one HTML file each, no framework and no request to the network. Open them in a browser first, then copy the numbered piece you need, both its style and its script.

- [scenes.html](scenes.html), pieces A to N: a headline that arrives by words, a product shot that lands, tabs that wipe, a demo that acts out the product, a page that scrolls inside its frame, assistant states, light on an edge, flow lines, a marked phrase, growing bars, a gliding tooltip, a button that opens into a box.
- [page.html](page.html), pieces 1 to 11: a whole landing page with the safe switch, one observer, a loop with rest, a pinned scene, a living canvas, a thumb you can throw, a pause button. The numbers in brackets below point to it.

Their looks belong to invented companies: take the technique, never the colours. If the project has curves and durations of its own, use those.

## Short list

- Give every movement a reason that starts with "because the reader". Without one it goes.
- The more often it is seen, the shorter it is. What starts from the keyboard does not move.
- Write the CSS as it looks at the end. Hiding something for an entrance needs an attribute that a script sets and that goes away when the script fails.
- In a product only `opacity`, `translate`, `scale`, `rotate` and `clip-path`. One figure on a public page may use more, see "What may move". Never width, height, top, left or a shadow, never `transition: all`.
- Anything a hand can start again is a transition or a spring, not keyframes.
- A loop rests outside the window, has a pause in sight, and does not exist with reduced motion.
- Closing is shorter than opening. No ease that starts slowly where somebody waits for an answer.

## Does it move at all?

Say why, in a sentence that starts with "because the reader". These reasons count:

- sees what the product does (a parcel goes from the depot to the door)
- sees that their press arrived
- can follow a thing from one place to the next
- would otherwise lose track, since something appears or vanishes in a jump

"It looks alive", "the section would be empty" and "others do it" are not reasons. When every block fades in, reading takes longer, and whoever scrolls fast meets empty space.

## How often is it seen?

| Seen | It may |
|---|---|
| once or twice: a public page, a first run, a success that took effort | take 1 to 3 s, tell a story |
| a few times a day: dialog, drawer, message | take 200 to 300 ms |
| dozens of times a day: menu, tab, hover | take 100 to 200 ms, with hardly any travel |
| a hundred times a day, or started from the keyboard | not move |

The budget of a page: one pinned scene, one living drawing, and a few figures that play once or loop slowly.

## Which technique for what

| Aim | Technique | Values |
|---|---|---|
| A headline arrives, once per page (A) | words or halves of the line, each with a small blur and a short way | 600 ms each, 60 ms apart, all in under 900 ms |
| The product shot lands (B) | perspective, tilted back, comes up from below | 800 ms, `arrive`, once |
| One of several shots is chosen (C) | the new one is uncovered with `clip-path` from the side it comes from, the old one steps back; a thin light runs on the edge | 700 to 900 ms on a public page; in a product, and from the keyboard, at once |
| The product at work (D) | a scene of real interface parts in `em`, a pointer, one choice, one result, then rest | a round of 6 to 9 s, a third of it at rest |
| A page longer than its frame (E) | the picture moves inside the frame while the pointer or the focus is on it | 6 to 8 s down, about 1 s back |
| Something thinks, writes, delivers (F) | dots that switch in steps, a shine over the word, words that stream, a tint where the result will be | dots 1.5 s a round, words 250 ms each |
| The one button that matters (G) | light that runs along its edge | 4 to 6 s a round, one per page, never beside another effect |
| Things flow from here to there (H) | a dash or a dot on the path of an SVG | 2 to 3 s, several out of step |
| The phrase that carries the promise (I) | a frame is drawn around it after the words stand | 500 ms, once |
| Numbers and bars grow (J) | `scale` from the base line, tied to the scroll or once when seen | 700 ms, 50 ms apart |
| A row of names passes (K) | a doubled track that moves by half its width | 30 to 60 s, stops under the pointer and the focus |
| One hint for a whole toolbar (L) | a single tooltip that glides to the next button | first after 400 ms, then 180 ms a move |
| A button becomes the box it opens (M) | the box is uncovered from the outline of the button | 260 ms open, 160 ms close |
| Something took effort and worked (N) | a few pieces fly out of the button, once | 900 ms, real successes only |
| An entrance [2] | hidden state under an attribute, one observer, a transition | 28 px upwards in 900 ms, `arrive`, one time only |
| A figure shows a change [3] | one-shot keyframes with a beginning and no end: they run into the resting style | 300 ms pause, then 1 to 3 s |
| A figure repeats a story [4] | endless keyframes in percent of the round, one round for all its parts | a round of about 10 s, still for a third of it or more |
| The page shows how far the reader is; an edge fades where a list goes on [5] | `animation-timeline: scroll()` inside `@supports` | linear, no time of its own |
| A sequence that the scroll drives [6] | a tall section, a sticky stage, a step number on the section, transitions between steps | 200 to 250svh, three to five steps, 400 to 700 ms each; only in a window of at least 56em by 44em |
| A living drawing [10] | one canvas; each line has a home position | it sways by about 5 px, one sway takes over 10 s |
| A press answers [7] | `scale: .97` | 100 to 160 ms, `settle` |
| Hover [7] | the next shade, an arrow that shifts by .25em, behind `(hover: hover) and (pointer: fine)` | 160 ms |
| One page to the next [8] | View Transitions: the header keeps its place, the rest fades | out in 120 ms, in over 300 ms |
| A thing the hand moves [9] | 1:1 while the finger is down, a spring with the speed of the hand after it | settles in about 400 ms, small overshoot |
| Something can be started again before it ended | a transition or a spring, never keyframes | goes on from where it is |

What makes each of these work, and where it goes wrong, is in [techniques.md](techniques.md): open it at the technique you picked, before you write it.

## Curves

| Name | Value | For |
|---|---|---|
| `settle` | `cubic-bezier(.22, .9, .3, 1)` | whatever arrives or answers: press, menu, small entrance |
| `arrive` | `cubic-bezier(.14, .95, .26, 1)` | one large thing that arrives |
| `cross` | `cubic-bezier(.72, 0, .2, 1)` | what goes from one place on the screen to another |
| `ease` | built in | a change of colour or opacity in place |
| `linear` | built in | a constant loop, a timeline driven by the scroll, a hold that shows time |
| spring | stiffness 246, damping 26 at mass 1, about .4 s | what the hand lets go |

A curve that starts slowly has no place where somebody waits for an answer: the slow part falls on the moment they look. Nothing grows from size zero: begin at .95 with opacity 0.

## What may move

- **Always cheap**: `opacity`, `translate`, `scale`, `rotate`.
- **Fine for a figure, measured on a phone**: `clip-path`, `stroke-dashoffset`, a mask, a blur under 20 px.
- **Never**: width, height, margin, padding, `top`, `left`, a shadow. List the properties of a transition, never `all`. A box that grows is uncovered with `clip-path`; a shadow that grows is a second layer whose opacity changes.
- A line in an SVG that stretches with the window, or that has `vector-effect: non-scaling-stroke`, measures its dashes in other units than its path. Uncover it with `clip-path`.
- On hover move something inside the element, not the element: at its edge it would leave the pointer and flicker.

## Making it cheap

- CSS before script, and transitions before keyframes. A script that draws each frame competes with loading and rendering, and loses at the start of the page, when the hero plays.
- One observer for everything that arrives, plays or repeats [2] to [4], (B) to (K). It pauses each loop that is off screen.
- An inherited custom property that changes on a parent makes the browser restyle all its descendants. Write the value on the element that moves, and in React to the element, not to state.
- `will-change` only after you saw a problem that it cures, and only on the element that moves.
- A motion library only for what CSS cannot do: shared layouts, exits of removed components, chained gestures.
- Fill mode `backwards` rather than `both`: an animation that keeps its last frame wins over every later hover and press style.

## Less, for those who ask for less

- Reduced motion takes away movement, not information: no travel, no loop, no pinned scene, no living canvas. A short fade of 150 ms may stay. Ask the setting when it is needed, not once at the start: it can change while the page is open.
- The switch before the first paint [1] sets the attributes under which anything may hide, move or pin. It takes them away again when the main script has not reported by the time the page has loaded.
- The pause button [11] names what a press does ("Pause motion", "Play motion"), keeps its width, and is absent when motion is reduced, because nothing is left to pause. Play brings back the loops, never an entrance that is over: two attributes, one for each.

## Which effect may stand beside which

- One strong effect per view. The light on the edge, the landing shot and the marked phrase are each the strongest thing in their view, so they never share one.
- Things that decorate are slow (a round of 4 s and more), small (a few pixels), and out of step with each other. Give them different lengths, or a negative delay.
- Text that has to be read does not move while it is read. Paragraphs, card grids and headings below the first one get no entrance.
- The first headline is the one text that may arrive (A), when nothing else in that view is strong. Without scripts the words are simply there. With scripts they wait for their turn, so the first one starts at once and the last one stands within 900 ms.

## In a product interface

People come to work, every day. How long a press, a menu, a dialog or a notice takes is in the `ui` skill (look.md, "Press, hover and small motion"): 100 to 300 ms, all of them. Beyond that:

| | Public page | Product |
|---|---|---|
| Longest motion | 3 s for a story | a sheet that fills a phone, 500 ms; longer only for a first run or a success that took effort |
| Entrance when the screen opens | one figure | none |
| Loop | with rest, with a pause button | only a sign that work goes on |
| Scroll linked motion | yes | only edge fades and sticky shadows |
| Page to page | cross-fade | none, or under 150 ms |
| Several things at once | 60 ms apart | together |

- A menu, a popover and a tooltip grow from what opened them: set `transform-origin`. A dialog in the middle grows from its middle.
- What closes goes back the way it came.
- Data does not move for style. A number or a bar moves when its value has changed, never because the page was loaded or refreshed.
- What leaves a list gives up its space at once, so that the rest closes the gap while it fades.

## Judging it

1. Slow it to a tenth in the Animations panel of the browser. Look for: a stop in the middle of a way, parts that should touch and do not, a wrong origin, two states visible over each other, a jump in the last frame.
2. Take pictures at a few moments in between and look at them. A claim such as "the parcel stays on the line" can be measured: compare the two positions at each moment.
3. Full speed, three times. By the third time it must not be in the way.
4. Interrupt it: press twice, scroll back halfway, reverse a drag, switch the theme, resize across the limit of the pinned scene.
5. On a phone in the hand. A desktop hides both bad gestures and lost frames.

## When there is too much of it

Take away in this order, and show the result after each step:

1. **Fewer things.** Remove whole motions, the ones with the weakest "because" first. A thing removed takes its hidden state, its observer and its timers with it, or it stays invisible.
2. **Shorter ways.** Half the distance, half the number of lines.
3. **Slower and more rest.** A longer round with the same movement in it.

Do not answer with a softer curve: nobody calls a curve too much. "Too complicated" is about the drawing, not about its motion: take out shapes.

## Skills of others that go further

[animate, review-animations, animation-performance](https://github.com/emilkowalski/skills) by Emil Kowalski, where the idea of "how often is it seen" comes from: a second opinion on whether something should move, springs, dropped frames. `npx skills add emilkowalski/skills`.
