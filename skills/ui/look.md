# Look: the numbers

Work from the large to the small: where things stand, what leads, how it reads, colour, the last pixels. The product's tokens win over the numbers below, which are starting values for a product that has none. `theme.css` carries them for shadcn/ui; "accent" on this page is its `--primary`.

## Spacing

- One scale on a step of 4: 4, 8, 12, 16, 24, 32, 48, 64. A value off the scale is an accident, except a nudge of 1 or 2 px inside a control.
- Space inside a group is clearly smaller than space around it, about half or less. With 16 everywhere nothing belongs together.
- A heading sits closer to what it names than to what stands above it: 24 or 32 above, 8 or 12 below.
- The parent spaces its children with `gap`. A component has no outer margin of its own, or two of them add up.
- Same kind, same size: all rows of a list one height, all controls of a toolbar one height. 32 px is a good control in a dense product, 28 inside a table, 40 to 44 for a finger.
- An optional line that is missing makes one card in a row shorter. Keep the line with an honest text, or stretch the card itself and not only its body.

## Type

- Fixed sizes in `rem`, no fluid headings: a title that shrinks beside a sidebar looks like a mistake. Five or six steps carry a whole product, for example 12, 14, 16, 18, 24.
- 14 px reads well as body text in a dense console. Fields are 16 px on phones, because Safari on iOS zooms into anything smaller.
- Two weights do most of the work, regular and medium, and semibold is for titles. Build rank with size and ink before weight.
- Three inks: main, secondary, muted. More greys than that read as dirt.
- Line height about 1.5 for text and 1.2 for headings. Running text stays under 75 characters a line, a table may be wider.
- One family is enough. A mono is for things people copy or compare: ids, commands, addresses. A name is not one of them.
- Tighten letter spacing only from about 24 px up, and leave small text alone. Wide-tracked capitals over every section are decoration.

## Ink and accent

- Make the quieter inks out of the main one, by letting the surface through: about 78% for secondary text, 65% for hints, 12% for a divider, 4 to 11% for hover, tint and pressed. They then fit every surface and both themes, also a tinted one. Below 60% a hint falls under 4.5:1, so measure before you go lighter.
- Text is never pure black, a surface may be pure white.
- One accent. It marks what is selected, what has the focus, what is switched on, and the one main action. Where many things on a page can be selected at once, fill the main button with ink instead, or the accent says two things.
- Every further colour is a tone with one meaning (see the `ux` skill, status and colour). A colour that only decorates is taken out.

## Frames

The frame follows from what people do most. Take its measures from the content: the longest label, the widest row, the thing they look at.

| People mostly | Frame |
|---|---|
| go between areas all day | navigation at the side on a slightly tinted ground, as wide as its longest label with a count beside it; a hairline to the work, which has the rest of the window |
| look things up and act on them | title and main button in one row, search and filters in the next, then the table over the full width. Who goes through many in a row gets the detail beside the list, not on another page |
| watch | what is wrong stands first and is the largest thing on the page, what is fine is one quiet line that says since when |
| set something up | one column, no wider than a line of text (about 36rem). When the effect can be seen, it stands beside the settings and changes with them |
| draw, write or arrange | the work has the whole window. Tools lie along the edge the hand is nearest to, and every panel can be closed |
| go through steps once | the steps are listed, one group of questions at a time, and what was chosen stays readable at the side |
| ask an assistant | the conversation at reading width, and beside it the thing it changes, so that a person sees the effect and not only the words |

On a phone all of them are one column: the work first, the navigation behind one button or in a row that scrolls.

## Hierarchy without boxes

Reach for these in order and stop at the first that works: more space, stronger or weaker ink, size, a hairline, a different surface, a card.

- A card means "this is one thing you can pick up or act on". A page made of cards says that everything is equally important. No card inside a card.
- Blur the picture until the words are gone. The first thing you still see should be the first thing the reader needs.
- One filled button leads. Secondary actions have an outline or only text, and three filled buttons are none.
- Align to as few vertical lines as you can. A left edge that is off by 3 px is felt before it is seen.

## Edges, corners and shadows

- **Nested corners share a centre**: inner radius = outer radius minus the distance between the edges, and never less than nothing: a dialog of 16 with a padding of 10 holds a field of 6. Far apart they no longer relate, so choose freely.
- A bigger surface may have a bigger radius: control 6 to 8, card 10 to 12, dialog 12 to 16. A full pill is for chips, switches and small round icons.
- **One kind of edge per surface**: a hairline, or a soft shadow, or a step in surface colour. A border together with a wide soft shadow is the best known sign of a generated card. Two exceptions: a contact shadow so faint that you only notice it when it is gone (under 5%, less than 12 px wide), and what floats, a menu or a dialog, which needs its hairline or its edge is lost in the dark theme.
- Dividers are quiet and may miss 3:1. The edge of a field or a checkbox is how people find it, so it needs 3:1 against its surroundings.
- A shadow is two or three faint layers, a tight one for contact and a wider one for height, in neutral. It means "this floats": menus, dialogs, notices, something being dragged. Rows and panels do not float.
- An edge drawn as a shadow ring is cut off by `overflow: hidden` on the parent and disappears in the forced colours mode of Windows. A transparent border next to it comes back there.
- A picture or an avatar gets a 1 px inset outline of black or white at about 10%, so that a white photo does not melt into a white page.

## Optical alignment

- The eye centres weight, not boxes. A play triangle moves a little to the right, and a button takes about 2 px less padding on the side with the icon.
- Align an icon with the middle of the small letters beside it, not with the line box. In text of several lines it belongs to the first line.
- Repair a crooked icon once, in its own drawing, not with a margin in each place that uses it.
- Text of different sizes in one row stands on one baseline (`align-items: baseline`), not on one centre.
- Decide by the picture at 200%. The computed style will tell you that it is centred.

## Dark theme

Dark is a second design with the same roles, not the light one inverted.

- **Height is lightness.** The page is the darkest, a card one step lighter, a menu or a dialog one more. Shadows hardly show, so a floating surface needs its step or a light hairline.
- **Pure black under the page hurts**: the steps above it have nowhere to start, and scrolled text smears on OLED screens. Begin around `oklch(17%)` to `oklch(20%)`, about `#101214`. Black is right behind a terminal or a video.
- **Pure white hurts as running text on dark**: it glares, and strokes look heavier. `oklch(92%)` to `oklch(95%)` is the main ink. In the light theme a white card on a slightly grey page is fine.
- One colour needs several steps: one for text, one for a fill with its label, one for a dot or a line, one for a tint. The step that reads as text on white usually fails on a dark card. Lower the saturation of large fills.
- The label on a coloured button is chosen per theme. White on a lightened accent often fails.
- Contrast in both themes: 4.5:1 for text, placeholder and hint included; 3:1 for text from 24 px (or 18.7 px bold), for icons that carry meaning, and for the edges of controls. Measure against the real surface: a tint, a hovered row, a selected row.
- Set `color-scheme` too. Without it scrollbars, date pickers and autofill stay light.
- Set the theme before the first paint, or every load flashes.
- What does not read CSS variables needs its own switch: canvas, chart libraries, the code editor, embedded pages, logos with dark letters. Redraw them when the theme changes.

**Compare the themes in pairs.** Same story, same data, same width, two pictures side by side. Go through them in this order: surfaces (can you still tell card from page?), secondary and muted text, field edges, disabled against enabled, hover and selected rows, every status tint, focus, charts, logos and pictures. Most breaks sit in states a resting page does not show, so take the pair for an open menu, an open dialog and an error as well.

## Icons

- One set, one stroke, one size per place: 16 px beside text, 20 on a phone. The icon takes the ink of its text.
- Give icons a box of fixed width, so that the labels of a menu start on one line.
- An icon earns its place when people find the thing faster with it: navigation, status, a known action. One in every card title is wallpaper.
- An icon alone only where its meaning is common (close, search, refresh, copy, more), always with an accessible name and a tooltip. Next to a label it is hidden from a screen reader.
- One icon, one meaning. The same bin for "delete" and "clear" costs somebody their data.

## Focus and hit areas

```css
:where(a, button, input, select, textarea, summary, [tabindex]):focus-visible {
  outline: 2px solid var(--ring);
  outline-offset: 2px;
}
```

- The ring has 3:1 against both the control and what is behind it. Not red: on a field that reads as an error.
- A parent with `overflow: hidden` cuts the ring. There, put it inside with a negative offset.
- A sticky header may not cover what has the focus: give what scrolls under it a `scroll-margin-top`.
- The target is at least 24 by 24 px with a mouse and about 44 with a finger. Enlarge a small icon with padding or an invisible `::before`, and let no two targets overlap. The label of a checkbox belongs to its target.
- Selected, hovered and focused must differ, also when all three meet in one row.

## Numbers and text

- `font-variant-numeric: tabular-nums` for columns, counters, timers and everything that changes while you look. One unit has the same number of decimals all the way down. Not for versions, phone numbers or running text. Look at the font once: some draw a wide 1.
- `text-wrap: balance` for headings, where browsers only do it for a few lines. `text-wrap: pretty` for short paragraphs and hints. Neither for long text.
- An ellipsis inside flex or grid works only when every flex or grid item around the text has `min-width: 0`.
- Break an id or an address with `overflow-wrap: anywhere` in a detail field, and never in a table cell.
- Keep the number and its unit together with a non-breaking space.
- Test with a name of 60 characters without a space, one of two letters, and a 12 digit number.

## Press, hover and small motion

People see these things a hundred times a day. Motion here answers a hand or shows where something came from.

| What | How long | How |
|---|---|---|
| Press | 100 to 150 ms | `scale: .97`, or one step darker; not on a row or a wide button |
| Hover | 100 to 150 ms | one step in colour; a table row quieter than a button |
| Tooltip | 120 to 150 ms | after a pause of about 400 ms; the next one beside it at once |
| Menu, select, popover | 150 to 200 ms | from the edge it is attached to, `.96` to 1 with opacity |
| Dialog | 200 to 250 ms | from its centre, the same small step |
| Notice, open and close a section | 200 to 300 ms | in from its edge; the notice leaves faster than it came |

- Curve: fast at the start and slow at the end, for example `cubic-bezier(.22, .9, .3, 1)`. Something that moves from one place on the screen to another is slow at both ends. Never slow at the start only: it feels like lag.
- Closing takes about two thirds of the time of opening, or none.
- Use a transition for what can be reversed halfway, and a keyframe for what runs once. Nothing starts from `scale(0)`.
- Name the properties. `transition: all` also animates the theme switch and the layout.
- A menu placed by a library sits there through an inline `transform`. A keyframe that writes `transform` throws it into the corner: animate `scale`, `translate` and `opacity`, or an inner element.
- Code does not wait for the end of an animation to remove or save something. In a hidden tab the end may never come.
- Hover effects go inside `@media (hover: hover)`, otherwise they stick after a tap.

**Nothing moves** when it was started from the keyboard, when rows are sorted, filtered or refreshed, when the page paints for the first time, when a polled number changes, or when a card is only looked at. A card that lifts on hover promises a click. A pulse is allowed on one thing per screen, and only while it is really live.

With reduced motion the state still changes, but nothing travels or scales: a short fade, or nothing.

For everything beyond this table (a figure that plays, something tied to the scroll, a sequence, a drawing that lives) load the `motion` skill.

## What gives a generated interface away

| You see | Do instead |
|---|---|
| Violet to blue gradients, coloured glows, blurred blobs, gradient text | neutral surfaces, one accent with a job: selection, focus, perhaps the filled button |
| A grid of equal cards: icon, title, a vague line | a list or a table, or one large thing with small ones beside it |
| Four tiles on top with big numbers nobody asked for | the two figures people decide by, each leading to its list |
| A thick coloured stripe down the left side of a card or a notice | a tint, or a glyph with a word |
| Everything a pill, or a radius of 24 and more | radius by size, see above |
| Emoji as icons, a sparkle on everything automatic | one line set, or no icon |
| Small wide-tracked capitals over each section | a heading in sentence case, or nothing |
| A greeting where the title should be | the name of the page |
| A sentence under each heading that repeats it | delete it |
| Badges for "New", "Beta" and "Pro" everywhere | none, or one quiet word where it changes a decision |
| Every block fades up when the page loads | the page is simply there |
| A chart in six bright colours, each tile with a sparkline | one neutral series, the accent on the one that matters |
| Everything fits, nothing is missing | the data of a bad day: a name of 60 characters, a gap, a failure, four digits of rows |
| A control invented for a common job | the control people already know |

Taking these away leaves a clean page that could belong to any product. What makes it yours is the subject: its real objects, its words, and one detail that only this product needs, such as the unit it counts in or the shape of its main list. Spend the care there and keep the rest quiet.

The list of signs owes much to [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky, the part on corners and optical alignment to [make-interfaces-feel-better](https://github.com/jakubkrehel/make-interfaces-feel-better) by Jakub Krehel. Both go further.
