---
name: ux
description: "How a product behaves: flows, states, forms, tables, dialogs, errors, permissions and the words on a screen. Use when you plan, build or judge a screen or a flow in an app, console, dashboard, admin or settings page, when people get lost in one, or when you write interface text. For how it looks use the ui skill."
---

# How a product behaves

A person comes to a screen in the middle of a task. The screen is good when any way in leads to a finished task, whatever state the data happens to have, and when nothing it says along the way is untrue. Being familiar is a quality here: a control that works like the same control one page further needs no explanation.

The product's own contract wins over this text: its design document, its shared components, its words. Where that document and the code differ, the code wins and the document is corrected in the same change.

## Short list

- A request that failed must not look like an empty list, a 0 or a green status, so handle the error before the fallback value (`data ?? []`). When only a refresh fails, the old rows stay, with a line that says so.
- "Nothing here yet" and "nothing matches these filters" are two states with two ways out: create the first one, or clear the filters.
- One field is often set in five places: create, edit, clone, settings, bulk. Search its name, and give all of them the same choices, checks, default and access rule.
- A form opens with the stored value and sends what it shows. A failed save or a click outside keeps what was typed.
- A disabled control says why, to a mouse and to a keyboard. A delete names the object and what disappears with it.
- A saved change shows everywhere at once: list, detail, totals, badges, the selects of other forms.
- No raw API word, id or exception text where a person reads. An error says what failed and what to do next.

## Before you build

1. **Find the nearest sibling**, the existing page that does the most similar job, and name it in your plan. Take its layout, its shared parts and its words. A new list looks like the best existing list, not like a new idea.
2. **Walk the task once on paper**: where the person comes from, what they know at that moment, each step, what they have at the end, how they correct it a week later. Count the decisions. Each one the system could take by itself is a step to remove.
3. **Map every place where the fact lives.** The fact is what your change is about: a value, a state, a total, an option, a right. Search the code for it under all its names: the API path, the cache key, the property, the translation key, the page address, the call that writes it. Begin with a search that must find something, because a wrong folder also returns nothing. Every hit is changed, or ruled out with a reason.
   - Where people read it: lists and their filters, the detail page, dashboard tiles, menu badges, the selects of other forms, search results, the activity log, exports.
   - Where it gets its value: the create flow, editing, the row menu, bulk changes, settings, a default nobody sees, an import, a direct API call.
4. **List the states** the fact can be in, as far as your change reaches them:

| Kind | States |
|---|---|
| Reading | loading, failed with nothing on screen, failed with old rows on screen, empty, nothing matches |
| Amount | one, a full page, a full page plus one, thousands, a name of 60 characters, a missing optional value |
| Life | creating, changing, deleting, degraded, stuck, finished, a value this version of the screen does not know |
| Person | may do it, may only read, may not see it, at a limit, somebody else changed it meanwhile |

5. **Decide what goes away.** Adding is the last resort: first try to remove, then to merge, to move, to reword. A column nobody decides by and a setting the system can work out are removed, not explained. Before you remove something search who uses it, and before you add something check that it is not already there and that the API really carries it.
6. **One door per action.** Two buttons for one job mean two sets of checks, and they drift apart. Put the new implementation behind the button that exists.

When the shape is open, show the owner two versions with the real words and every state in one HTML file. That is cheaper than building one version twice.

## While you build

Read the part of [patterns.md](patterns.md) that fits: tables, forms and wizards, dialogs and deletes, long operations, errors and refusals, status and colour, dashboards, numbers and dates, words, permissions, navigation, live refresh, translations, assistants.

## Judge a screen or a flow

For "is this good?" and "people get lost here". Use it before you read its code, from a fresh load, with one real task.

1. Say after five seconds what the page is for and what to do next. If you cannot, that is the first finding.
2. Finish the task, then undo it. Note each stop: a word you had to guess, a choice you could not judge, a grey button without a reason, a page you had to leave to look something up.
3. Break it: no data, too much data, no rights, a request that fails, a double click, the back button, a reload half way.
4. Compare it with the strongest similar screen in the same product.
5. Report at most ten rows, worst first: the place, what happens to the person, the change. Cut beats merge, merge beats move, move beats reword, and adding comes last. A matter of taste is not a finding.

## Make a rule last

Nobody building the next page has read this chat. When the owner corrects you, or you decide something the next screen has to follow, land three things in one change:

1. **The code**: the shared component or the token that does it, and every place that did it differently.
2. **The contract**: one line in the product's design document, with the reason.
3. **A fence test**, if the breach is visible in the source. It scans the source for the pattern and pins the count of old cases. The count only goes down. Break the rule once on purpose and see the test fail. Leave this out when the breach needs eyes, and add the question to the list a reviewer reads.

How it looks, and how a screen is proven with pictures: the `ui` skill. Tests for behaviour are there too.
