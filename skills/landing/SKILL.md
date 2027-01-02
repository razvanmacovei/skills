---
name: landing
description: "Use to design, build or judge a landing, product, pricing or sign-in page, or when one looks like everybody else's: direction, order, layout, figures, proof."
---

# Public pages

Visitors arrive without knowing the product, and most never come back. Such a page can afford a slower pace, one large figure and a look of its own. A screen that somebody works in all day follows the `ui` skill instead.

If the site has a guide or a design system, that wins over this text.

- [layouts.md](layouts.md): arrangements for the header, the hero and each kind of section. Open it before you lay out a page.
- The `copy` skill: before you write, shorten or move a sentence that visitors read.
- The `motion` skill: before anything moves. Its `page.html` is a complete landing page in plain HTML to start from. Its look belongs to an invented company: take the technique, never the colours.

Those two are not here? `npx skills add razvanmacovei/skills --skill copy --skill motion`, or go on with this text: it has the rules that must hold.

## Short list

- Give every movement a reason that starts with "because the reader". Without one it goes. Text, headings and card grids get no entrance. The one exception is the first headline, in under 900 ms, on a page where nothing else is strong at the top.
- Write the CSS of a figure as it looks at the end. Hiding it for an entrance needs an attribute, set by a small script in the head and removed again if the main script fails: layouts.md has both halves.
- Check that end state four ways: motion reduced, motion paused, printed, scripts off. Only the pause leaves a pinned scene pinned.
- An animation that runs on its own past five seconds rests while out of view and gets a pause button in sight. Store the choice, and keep the layout still when it is pressed.
- One filled button per view, and the same next step on the whole page.
- Readers believe drawings. Compare the parts, their number and their direction with the real product, and reuse one drawing for one thing across the site.
- Text of the owner is moved, never rewritten, unless they ask for new text. Customers, quotes and figures are never invented.
- A full-page screenshot misleads: whatever has not entered yet is blank in it. Go down view by view with a picture of each.
- Include a low window, 1280 x 640. Pinned scenes must release there.

## Before any code

1. **The reader, the promise, the next step.** Write one sentence for each. What the product promises is chosen before any layout: write three descriptions that really differ, recommend one. The next step becomes the filled button. A second way is a plain link, and only when some readers really need it first.
2. **A page the owner admires.** Write down what it *does*, not how it looks: where the eye goes first, how sections differ, what moves and why. Rebuild that with your own subject, colours and words. Copied looks, texts and pictures belong to somebody else.
3. **A picture nobody else could use.** Ask what the product does that can be seen: a parcel that goes from the depot to the door, a bill that shrinks, a queue that empties. Draw that, with the fewest shapes that still show it. If it would suit a competitor unchanged, look further.
4. **A choice of two for the main picture.** Put both into a single HTML file, at their final size and place, beside the final text. Say in one line what each one claims. When the owner likes an idea but not its weight, offer the same idea in two or three densities, not a new idea.
5. **The choice is final.** Build what the owner picked. A better idea that comes later is a sentence in your report. When the owner leaves the choice to you, or nobody can answer, take your recommendation, write down what you chose and why, and go on.

## The order of a page

Sections follow the questions of a reader. This is the order; the `copy` skill says how to write them, [layouts.md](layouts.md) how to arrange them. Leave out a section whose question nobody asks, and never fill one with an invented answer.

| Section | The question it answers | What it shows |
|---|---|---|
| Top | What is it, is it for me, what do I do? | headline, one sentence, the button, the one picture; one real line of proof when there is one |
| The change | What is different afterwards? | the figure: before, the change, after |
| How it works | Is it hard for me? | three steps, the reader's own step named first |
| What I get | What exactly? | one idea per section, each with its proof beside it |
| Proof | Does it work for people like me? | real names, real numbers, a source. A new product says openly that it is new and shows what it has, or leaves the section out |
| Limits | Is it not for me? | what it does not do, where it does not work |
| Price | What does it cost, all in? | the total for a usual case, what is included, what is not |
| Questions | What could go wrong? | the three to six doubts people really have, how to stop among them |
| End | What now? | the same button, and what happens after the press |

- **Product page**: the same order without the general introduction. The first picture is the product at work.
- **Pricing page**: prices first, no headline above them that sells. Unit, tax, currency and billing period stand beside the number. A switch between monthly and yearly names what is charged today.
- **Sign-in page**: the form is usable before any drawing loads, and stays put when the drawing arrives. The drawing has an area of its own, small and slow. Password managers need `autocomplete="username"` and `"current-password"`. An error says what to do and keeps the name that was typed.

## Look

- Colours, type and radii come from the tokens of the product, as roles (surface, ink, second ink, accent). Without a design system write six to eight roles first, each for light and dark, and use nothing else. Borrow a technique from a site you admire, and leave its look there.
- No design system? Take the look from the subject, not from other landing pages: the material, the place, the time of day, the tools of the people who use it. One colour of that world as the accent, a ground that suits it, and one typeface with a character for headings beside a quiet one for text. Write down in one line why each fits.
- One bright thing per window: the figure or the button. The rest is quiet.
- A headline can end in a quieter colour, as long as that part keeps 4.5:1. Small text over a heading has to add a fact.
- Type sizes are fluid: `clamp()` with `rem`. All sections share a single gap that also depends on the height, such as `clamp(4rem, min(9vw, 14svh), 7.5rem)`: otherwise a low window is all gap.
- The signs of a page nobody designed: gradient text, a glow behind the hero, blobs, an emoji as an icon, a card inside a card, three equal cards with an icon each, small wide capitals above every heading, a badge that says "new". Replace each with the thing it stands in for: a fact, a figure, or empty space.

## Live figures

- Build a figure out of HTML and SVG, with the colours, type and labels that the product has. A screenshot blurs, ages and ignores the dark theme.
- Size everything in a scene in `em`, and it grows and shrinks as one piece. An SVG that spans 800 units shows text at half size on a phone: put its labels outside, in HTML.
- Show the product itself once, at the size at which people use it. A drawing that stands for it does not replace it.
- The hero is not the only strong view: when two views in a row have neither a figure nor proof, shorten them or join them.
- A figure tells one thing: before, the change, after. Never let two of them play in the same view.
- One symbol per thing (`<symbol>` and `<use>`), so the parcel in the hero is the parcel in the receipt.
- No line runs behind a word. A drawing gets a column or a band of its own: that also keeps contrast something you can measure.
- On a phone the figure often begins below the fold. Start it when a third of it is in the window, or when it fills a third of the window. Otherwise it plays unseen, or never.
- Names and addresses in a figure are invented and reserved for examples: `example.com`, `192.0.2.10`, "Order 1042". Never those of a customer.
- A figure that repeats its text is `aria-hidden`. Any other is `role="img"` with a label that tells the story, not the shapes.

## What always holds

- **Scripts**: the page can be read, and its links and forms work, without them. Test with scripts blocked, and once with an error thrown at the start of the main script.
- **Speed**: the Core Web Vitals in the field, at the 75th percentile: LCP 2.5 s, INP 200 ms, CLS 0.1. The headline is painted first, without waiting for a script or a font. Reserve the space of every image and figure.
- **Sticky header**: give the targets in `main` a `scroll-margin-top`. The usual `scroll-padding-top` on `html` can shift the page when a link in the header takes the focus. A sticky part inside an ancestor with `overflow: hidden` does not stick: use `overflow: clip`.
- **The scroll belongs to the reader**: leave its speed alone, never snap to sections, never move text against it.
- **Keyboard**: Tab goes through everything in reading order, the focus is visible and never under the header, and a box that scrolls sideways can be focused.
- **Contrast** 4.5:1 for text, 3:1 for large text and for the edge of a control, measured on every surface in both themes. A step that is not active is a second ink, not half the opacity.
- **Touch**: 44 px for a finger. What can be dragged can also be pressed.
- **Print**: browsers drop backgrounds, so a line that matters is a border. Side-scrolling lists wrap, closed answers open.
- Fonts and scripts come from the site's own address, or lie in the file itself. One `h1`.
- Two ways that are equal, such as two app stores, are one action: same size, side by side. That does not break the rule of one filled button.

## Proof

1. Widths from a phone to a large desktop (390, 768, 1280, 1920) and the low window. Both themes.
2. Go down in steps a little shorter than the window, let each movement finish, take a picture at each stop and open every picture. Then once back up: a scene must also run backwards. Then jump past the scene with a link and scroll up into it.
3. Once each: reduced motion, paused and reloaded, scripts blocked, keyboard only, print preview.
4. Play every movement slowly: the `motion` skill says what to look for.
5. Chrome, Safari and Firefox, and one real phone in the hand. An engine you could not open is named as not checked.
6. The console stays clean. Follow all links and anchors. Submit each form on a preview, never on the live site.
7. Read the head of the deployed page with `curl`, since no picture shows it: one title, one description, `canonical` and `og:url` on the real domain, `og:image` as a full address that answers 200, an icon, structured data that parses, and no `noindex` left over from the preview.
8. Hand over the address, a list of what moves and why, and the ideas you dropped.

Then let fresh eyes walk it: an agent that has not seen the code and gets only the address and the questions of the table above.

## By other people

They are not part of this repository: read them where they live. [unslop](https://github.com/heydamir/unslop) finds what looks generated, [impeccable](https://github.com/pbakaus/impeccable) critiques and polishes a page. Their taste never overrules the direction the owner chose.
