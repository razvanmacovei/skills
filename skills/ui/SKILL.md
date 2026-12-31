---
name: ui
description: "How a product interface looks, built on shadcn/ui: components, theme, layout, spacing, type, colour, both themes, and how a screen is proven with pictures. Use when you build, restyle or polish a console, dashboard, app or settings screen, set up or theme shadcn/ui, start the look of a new product, or when a screen looks generated or feels off. For flows, states and words use the ux skill, for public pages landing."
---

# How a product looks

Quiet surfaces, clear rank, and care in the last two pixels. People work here all day: the screen gets out of the way, and one detail tells them that somebody thought about it.

The product's own tokens and components win over this text. A React product that has none is built on [shadcn/ui](https://ui.shadcn.com).

## Short list

- Take colour, size, radius, shadow and duration from tokens, by role. A missing value becomes a token, in both themes, in the same change.
- Name the nearest sibling screen and match it: same frame, same heights, same row actions, same dialogs.
- One filled button per view and per dialog, named after its outcome. Everything else has an outline or is only text.
- The accent marks the action, the selection and the focus. Red and amber are for what needs a person. Running work and an available update are neither.
- Inner radius = outer radius minus the distance between the edges. One kind of edge per surface.
- Contrast 4.5:1 for text and hints, 3:1 for icons with a meaning and the edges of fields, measured in both themes.
- Done means seen: a picture of each touched state, in both themes and at the narrow width, each one opened.

## With shadcn/ui

1. `npx skills add shadcn/ui` installs their own skill. It knows the setup, every component and its API: follow it, nothing of that is repeated here.
2. [theme.css](theme.css) is our theme for it, light and dark: its first lines say where it goes. It also repairs what the defaults miss: the edges of fields, a visible focus, contrast of small text, warning and success, targets for a finger.
3. Take their component before you write one. A new shape or tone is a variant in the component, not a class in one page.

What catches people:

- `accent` in shadcn/ui is the grey under a hovered item. The colour of the product is `primary`.
- A `ToggleGroup` lets go of its last choice when it is pressed again: ignore the empty value when it is a filter.
- A `Table` measures its columns by content, so they jump when rows load or go. Use `table-fixed` and a width per column.
- A block is a structure to begin with. Replace every invented tile and chart, or it looks like everybody's dashboard.

## Build

1. **Take a picture first.** Without one of the screen before the first edit nobody can tell what you changed from what was there.
2. **Use the shared component.** When it lacks something, extend it for everyone instead of dressing it up in one page.
3. **From the large to the small**: where things stand, what leads, how it reads, colour, the last pixels, movement. [look.md](look.md) has the numbers for each, the dark theme, icons, focus and the signs of a generated screen.
4. **Use real content**: a name of 60 characters, a missing value, a failed row, 1,284 of them. Three neat rows hide every fault.
5. A changed text also lives in stories, tests and translations. Search the old wording and move them all in one commit.
6. Something moves beyond a press, a hover or a menu? Load the `motion` skill.

## A new product

1. **Decide the character in one line** before any colour: who works here, for how long, what they look at most. A tool for a night shift and a tool for a bakery do not share a palette.
2. **Pick one accent**, from the product's own world, and set it as `--hue` in `theme.css`. The other colours follow from it. Everything else stays near neutral.
3. **Pick the frame** in look.md, "Frames": which one depends on what people do most.
4. **Build the hardest screen first**, usually the main list or the editor, with all its states. The rest of the product inherits from it.
5. **Give it one thing of its own**: the way the main object is drawn, a unit, a shape in the empty state. One is enough.
6. Write what you decided into the product's design document, one page: roles, sizes, the frame, the words, what is not done here.

## Prove it

Green tests, lint and a build do not prove a screen. They miss an icon that lies over text, a wizard that skips its first step and a button that is there twice.

1. **One story per state**, named after the state, with invented data: `Empty`, `NoMatch`, `LoadFailed`, `RefreshFailed`, `ReadOnly`, `Upgrading`. Without a story tool run the app and rewrite the API answer in the browser for that one state. Never put a shared environment into a bad state for a picture.
2. **Both themes.** Switch with the control the product or the story tool uses. A wrapper element with a dark attribute lies: inherited colours stay light, and menus and dialogs are drawn outside the wrapper. If the two files are identical, the theme did not apply.
3. **The widths.** 1440 and 1200 px with the navigation open, tables once more at 1000, phones at 390 if anybody uses the product there. Judge width only inside the full page frame.
4. **Open every picture** and write one line about what it shows. An accessibility tree cannot see overlap, and an empty state can be the loading state caught early.
5. **Use it once.** Finish the task from a fresh load with the mouse and once with the keyboard, submit with a double click, open the deep link in a new tab, and reload to see that the value stays.
6. **Name what stayed unseen**, and why.

What a test has to catch:

- A test that expects 0 or an empty list is already green while the page still loads. Wait for something only the loaded page has, then assert.
- Assert the request that was sent, not only what the screen shows. A form can show one value and send another.
- A test of a permission wrapper does not prove that the page passes it the right permission. Render the page with a person who has one and not the other, both ways round.
- Take the shape of a fixture from a real API answer and invent only the names in it.

With the overwatch plugin the agent `overwatch:screen` judges a screen with fresh eyes. Skills of others that go further: [emil-design-eng](https://github.com/emilkowalski/skills) for the craft of components, [make-interfaces-feel-better](https://github.com/jakubkrehel/make-interfaces-feel-better) for details, [unslop](https://github.com/heydamir/unslop) for a screen that is beyond polishing.
