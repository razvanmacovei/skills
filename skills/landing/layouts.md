# Arrangements for a public page

Choose by what a section has to do, not by what looks good. A page takes four or five of these. Vary them: the same centred heading over three cards, five times, is the surest sign that nobody designed the page. All sizes come from your tokens; the numbers are a start.

## Show what it is

**Text left, live figure right.** The product does something that can be drawn. The figure has a column of its own, and no line of it runs behind a word.

**The thing itself, large.** The interface or the object convinces. Text in the centre, the product below it and wider than the text, running on into the next section, so that nobody takes the first view for the whole page. Crop instead of shrinking: a third of a screen that can be read beats a whole one that cannot.

**The first step as the hero.** A field for the address, a box for the first question. For products people can try without an account.

For all three: the headline has two or three lines, set with `max-width: 16ch` or so and `text-wrap: balance`, not with a break by hand. At 1280 x 640 the headline, the sentence and the button are in the first view, and the figure shows its beginning.

## Show the change

**Before and after in one place.** The same drawing twice, with one thing changed. Better than two different pictures, because the eye finds the difference by itself. A handle the reader drags, or simply one above the other.

**A day.** A line with hours, and what happens at each: "16:00 last parcels, 18:10 the shop closes, 20:00 delivered". It explains a service better than three icons, and shows where the reader has nothing to do. On a phone the line stands upright.

**Three steps.** Only when the reader really does three things. The step that is theirs comes first and is the largest.

## Explain what they get

**Rows, text and figure in turn.** For two or three things that need a picture each. After the third nobody reads the rhythm any more.

**One large, some small.** One cell holds the figure that matters and is two or three times as large as the others. Each small one shows a working piece of the product, not an icon. With fewer than four things take rows.

**A list that opens.** Four headings on one side, one of them open with two lines, the matching figure on the other side. Four features in the space of one. It opens by press and by keyboard, never on a timer the reader cannot stop.

**Heading on the left, short text on the right**, both ending on the same line, the figure below across the whole width. Calmer than a centred block, and good before anything wide.

```css
.head { display: grid; grid-template-columns: 3fr 2fr; align-items: end; gap: 1.5rem clamp(2rem, 8vw, 7rem); }
@media (width < 48rem) { .head { grid-template-columns: 1fr; } }
```

## Prove it

**A worked example.** One real case with its numbers, as a receipt, a table or a drawing to scale: 20 parcels, what they cost, what the evening is worth. It needs no customer names and convinces people who like to check.

**Somebody who says it.** One strong quote, large, with a name, a trade and a small picture. Two or three when they say different things. No box round it.

**What went wrong.** A new or an honest product shows its limits as facts: "3 of 412 parcels came late last month". No other section is remembered as well.

**The dark block.** The page has one ground. One block with a dark ground and large corners, a little in from the edges, may hold the strongest proof. It works because there is only one. It uses the dark tokens as they are.

## Compare and price

**The way they do it today, beside yours.** Two columns, the same rows, the sums shown. Fair, or not at all. Your column needs no colour to win when the numbers do.

**Price as a calculation.** One plan: what a usual month costs, with a control for the amount. Several plans: say the difference in one line each, mark the usual one with words, and put one full table below whose head stays in sight.

## Answer and end

**Questions.** Native `<details>`, the first one open, one column of text width. A way to ask a person stands above the list and not below it.

**The end.** The promise in new words, large, with the same button and what happens after the press. Then the footer: links in columns, nothing that asks for attention.

## The page as a whole

- **Two widths and an edge.** Text at about 65ch, figures at about 75rem, and one thing per page that runs to the edge of the window. Everything else keeps to the same left line.
- **Header**: name, links, button, in three columns `1fr auto 1fr`, so that the links stay in the centre. Four links at most. On a phone: name, button, menu. If it lies over a dark section it takes the dark tokens there; an observer with a band as high as the header can tell it.
- **A colour that runs out** needs more than two stops, or a band shows where it ends. Mix in `oklab` and ease the steps.

```css
.hero { background: linear-gradient(in oklab, var(--tint), color-mix(in oklab, var(--tint) 72%, var(--ground)) 24%,
  color-mix(in oklab, var(--tint) 38%, var(--ground)) 48%, color-mix(in oklab, var(--tint) 13%, var(--ground)) 72%, var(--ground)); }
```

- **On a phone** one column, the text before the figure. A figure gets its own small version when its labels fall under 12 px. A list that scrolls sideways shows a cut card at its edge.

## The switch for anything that enters

The finished state is the plain style. Only this attribute hides something, and it goes away when the main script does not report.

```html
<script>
(function (page) {   /* in the head, before the first paint */
  var paused = false
  try { paused = localStorage.getItem('motion') === 'off' } catch (e) {}
  page.toggleAttribute('data-moves', !paused)
  addEventListener('load', function () { if (!page.hasAttribute('data-ready')) page.removeAttribute('data-moves') })
})(document.documentElement)
</script>
<style>
@media screen and (prefers-reduced-motion: no-preference) {
  [data-moves] [data-arrive]:not([data-seen]) { opacity: 0; translate: 0 1.5rem }
  [data-moves] [data-arrive][data-seen] { transition: opacity .8s, translate .8s cubic-bezier(.14, .95, .26, 1) }
}
</style>
<script type="module">
const seen = new IntersectionObserver((list) => {
  for (const e of list) if (e.intersectionRatio > .3 || e.intersectionRect.height > innerHeight / 4) { e.target.setAttribute('data-seen', ''); seen.unobserve(e.target) }
}, { threshold: [0, .1, .2, .3, .5] })
document.querySelectorAll('[data-arrive]').forEach((x) => seen.observe(x))
document.documentElement.setAttribute('data-ready', '')
</script>
```

## Three questions at the end

1. Squint at a picture of the full page: does one thing stand out per section, and is it a different kind of thing each time?
2. Cover the name. Could it be any product? Then one figure has to become more particular.
3. Take the most decorated section and remove its decoration. If nothing is lost, leave it so.
