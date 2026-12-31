# Patterns: how the parts of a product behave

Jump to: [States](#states), [Tables](#tables), [Forms and wizards](#forms-and-wizards), [Dialogs and deletes](#dialogs-and-deletes), [Long operations](#long-operations), [Errors and refusals](#errors-and-refusals), [Status and colour](#status-and-colour), [Dashboards and charts](#dashboards-and-charts), [Numbers, dates and units](#numbers-dates-and-units), [Words](#words), [Permissions](#permissions), [Navigation and deep links](#navigation-and-deep-links), [Live refresh](#live-refresh), [Translations](#translations), [Assistants](#assistants).

## States

Every list, page and form has these. The right column names the part of shadcn/ui, for a product built on it; how to set that up is in the `ui` skill.

| State | What the person gets | With shadcn/ui |
|---|---|---|
| Loading for the first time | the shape of what comes, with the same heights | `Skeleton` in the real rows |
| Nothing here yet | what this is for, and the button that makes the first one | `Empty` with `EmptyContent` |
| Nothing matches | the filter by name, and "Clear filters" | `Empty`, other words |
| Failed, nothing to show | what failed, that nothing is lost if that is true, "Try again" | `Empty` with a warning icon |
| Failed, old rows still there | the rows stay, with a line that says since when they are old | `Alert` with `AlertAction` above them |
| Saving | the button keeps its width and cannot be pressed twice | `Button disabled` with `Spinner` |
| Saved, or deleted with a way back | one line, and "Undo" where it is possible | `toast` with an action |
| A wrong field | what is accepted, under the field | `FieldError`, `data-invalid` on `Field`, `aria-invalid` on the control |
| About to lose something | the name of the object and what goes with it | `AlertDialog` |
| Not allowed, or at a limit | the reason, next to the control | `Tooltip` on a control with `aria-disabled`; `disabled` takes the focus away and the reason with it |

## Tables

**The frame.** Title and one sentence, then one row with search and filters on the left and refresh, export, columns and the primary action on the right, then the table, then the footer with the range ("51 to 75 of 310") and the pages. The count lives in one place. An empty list replaces the whole table: column heads over nothing look like a fault.

**Filters**
- Search, filters, sort and page are in the URL, so the back button, a reload and a shared link give the same list.
- A changed filter goes back to page 1. Page 4 of a shorter list looks empty.
- Change filter, search and page in one state update. Setters that each write a snapshot of the old state undo each other, and only the last one survives.
- A default filter is visible: "14 archived orders hidden, show them". The person's own choice for the same field replaces the default.
- Counts beside filter values and in tiles cover everything the person may see, not only the current page. While somebody searches they follow the search.
- Search and filters stay in reach while a long list scrolls, and the filters stand in the order of urgency.
- "Nothing matches" names the filter and offers "Clear filters". It never offers "Create the first one".
- Free text searches everywhere a person would expect: the name, the id, the address. When it runs on the loaded page only, call it "Filter this page" or move it to the server.

**Rows**
- The name is the link to the object and looks like a link without hovering. Clicking anywhere else in the row is an extra for the mouse, never the only way in.
- Row actions sit in one menu named for its row ("Actions for web-01"), destructive ones last, after a divider. Actions that appear only on hover do not exist on a touch screen or for a keyboard.
- A menu inside a scrolling table is cut by it. Render it in the top layer, with a popover or a portal.
- A missing value is a muted dash that a screen reader hears as "No value". Never a blank, "N/A" or "null". Missing values sort last in both directions.
- Numbers align right with the same number of decimals; text aligns left, and each head follows its column.

**Bulk**
- After "select all" say what is selected: "25 on this page selected. Select all 1,284 that match". The confirmation repeats the number and the filter.
- Decide whether a selection survives paging, and show the count either way. A selection nobody can see gets deleted by surprise.
- Rows that cannot take part are counted before the start: "9 will restart, 3 are already stopped".
- Report a mixed result as it is: "9 restarted, 3 failed", with the reason per row and one button that retries only the failed ones.

**What gives way when it is narrow.** Decide the order once per table and write it down:
1. Always there: the name, the status, the row menu.
2. At 1200 the free text and the secondary dates get narrower. At 1000 hide the columns nobody sorts or decides by, and keep them on the detail page.
3. A name ends in an ellipsis. An id or a path is cut in the middle, because its end tells two apart. The full text shows on hover and on focus, through one shared mechanism.
4. Under the smallest useful width the table scrolls sideways inside its own box, with the name column fixed. The page itself never scrolls sideways.
5. On a phone a row becomes two lines: name and status, then one line of detail.

Two traps. A column width is often a share of the table and not pixels, so widening one column alone changes little: take the space from a named column. And a word broken in the middle ("Runni ng") comes from `overflow-wrap` inherited from a card: set it back to `normal` in the cells and use an ellipsis.

## Forms and wizards

**Same field, same rules, everywhere.** Create, edit, clone, settings, bulk and the import file share one definition of the options, the checks, the default and the hint. One definition in code is the only version that stays true.

**The current value**
- Fill a form from the server's answer, not from the row the person clicked: the list may be old or carry fewer fields. Until it has loaded, the fields are loading, not empty.
- A stored value the control cannot offer is common, because the API accepts more than the screen lists. Show it as an extra option ("30 minutes, set outside this form"), or say that saving will replace it. Never move it quietly to the nearest option.
- Send only what changed. Learn how the API separates "leave it" from "clear it" (missing, `null`, empty string) and give the person a visible way to clear a field.
- If somebody else saved meanwhile, say so and show both values. The last save must not win in silence.

**Defaults**
- A default comes from one place, the same one the API uses, and is visible in the field before the save.
- A suggestion that depends on another field changes with it only until the person has touched the field.
- Several answers may fill one form. Recompute when each arrives, otherwise the last one is ignored, or it overwrites what was typed.
- Never preselect the choice that costs money, deletes something or opens access.

**Checks**
- The first check comes with the submit. From then on a wrong field is checked at each keystroke, so that the message goes away the moment it is right. An error on a field somebody is typing in for the first time is noise.
- The message stands under the field, tied to it for a screen reader, and says what is accepted, with an example. On submit the first wrong field gets the focus.
- Never be stricter than the API: a value it accepts and the form refuses can then only be set elsewhere. When the API changes a rule, a version or a list of values, search the interface for its copy.
- Trim text, never a password or a key.
- Keep the submit button enabled and answer the click with what is missing. A grey button without a reason is a riddle.

**What was typed survives**: a failed save, an expired session, a step back, a click outside the dialog, a refresh in the background. Leaving with unsaved edits asks once.

**Wizards**
- Use steps only when a later step depends on an earlier one or the list of fields is long. Six fields are one form.
- Name the steps, let the person go back without loss, and check each step where the mistake is made, not at the end.
- The last step says what will happen in words, with the numbers that matter, and links back to each choice.
- An advanced section shows in its closed title that it holds non-default values. When an error is inside, it opens.

**Controls.** One kind of choice has one control on the whole product. Two to five short options are visible at once, more go into a select, and a long list gets a search. A switch acts at once and has no Save button; a checkbox belongs to a form that has one. A placeholder is an example, never the label.

## Dialogs and deletes

- Use a dialog for a short task that keeps its context: confirm, rename, edit a few fields. A thing with tabs, history or its own link is a page. Follow the kind of detail view the product already has instead of adding a drawer beside its dialogs.
- The title is the action and the object: "Delete web-01". The foot has Cancel and one filled button with the same verb. "OK", "Yes" and "Submit" say nothing.
- A dialog with fields does not close on a click outside. Escape closes it, and asks when something was typed. Focus goes in, stays in, and returns to the control that opened it.
- No dialog over a dialog. Change the content inside the same frame, with a way back.
- Enter submits a form, Ctrl or Cmd with Enter submits from a text area, and neither confirms something that cannot be undone.

**How much friction a delete gets**

| What is lost | What the screen does |
|---|---|
| Nothing, or it comes back in a moment | Do it at once and offer Undo |
| Work is interrupted | A confirmation that names what stops and for how long |
| Data is gone for good | A confirmation that lists what goes with it, and the person types the name |

- Say it in facts: "Deletes the database and its 14 backups. 3 services use it and will stop." When a count could not be read, say that too, and do not show 0.
- Say what stays: volumes, invoices, addresses that are still reserved.
- A delete that is refused names what blocks it and links there.
- "Delete" ends the thing, "Remove" takes it out of a group and leaves it alive. Keep the two words apart.

## Long operations

Anything over about ten seconds is an operation with its own state on the server. A spinner says "wait" and does not survive a reload.

- **What runs now**, in one line and in the person's words: "Copying disk 2 of 3 to web-02". Under it every step, done, running or to come, each with its duration.
- **Time that counts.** Elapsed time runs from the start the server recorded, so a reload does not begin at zero. Show an estimate only when it comes from earlier runs, and as a range.
- **A percentage only when something is measured.** A bar that waits at 99 is worse than a list of steps. Clamp it to 0 and 100.
- **What happens if I leave**, on the screen: "This continues when you close the page. You find it under Activity." Closing the dialog is not cancelling.
- **Every door shows it.** While it runs, the row, the detail page and the button that started it all show the running operation. A second start leads to it.
- **Cancel** says what is undone and what stays. If it cannot stop now, say from which step on it can.
- **Quiet for too long is a state of its own.** When a step passes its usual time, say "No progress for 12 minutes" and where to look. That is when amber is right.
- **A failure keeps the steps** and marks the one that failed, with the reason, what already changed, and whether a retry continues or starts again.
- Afterwards the last run stays as one line: result, when, how long, by whom.

## Errors and refusals

An error has up to three parts: what did not happen, in the words of the button; what to do next; and, small, the code or request id that support needs.

> Couldn't restart web-01, because a restart started 2 minutes ago has not ended. Try again after it, or open the running one.

- The place decides the form. A wrong value is shown at the field, a failed action near the button or in a notice that stays until it is closed, a failed read in the space the data would fill, with Retry. A success notice may leave by itself, an error may not.
- One failed panel does not take the page down, and an early return for one missing source must not hide panels that come from another.
- Tell these apart, because the next step differs: signed out, not allowed, not found, changed by somebody else, too many requests, refused by a rule, unreachable, broken on our side. After a timeout the result is unknown: say that, read the state again, and do not offer a blind retry.
- Pass on the reason the server gave, as a sentence. When it is technical, put your sentence first and the original behind "Details".
- Do not blame the person, joke, or say only "Something went wrong".

**A disabled control says why.** Use the first that fits:
1. The reason is permanent for this object: leave the control out.
2. The reason can change: keep the control, disabled, with the reason in one sentence and the way out ("Stop the service first").
3. The reason needs a sentence the person must read: keep the control enabled and explain on click.

Put the reason on something that takes hover and focus, such as a wrapper around the control, or use `aria-disabled` and ignore the click. Check it by hovering and tabbing in a browser: a `title` in the markup proves nothing. A helper that explains missing permission usually stays silent about a wrong state, so test both.

## Status and colour

- One function maps every raw value to a word, a tone and a glyph, for the whole product. A page that maps by itself will disagree with the next one.
- It has a branch for a value it does not know: "Unknown", neutral. The service will add values before the screen knows them.
- Colour never stands alone. A glyph or a word carries the same meaning.

| Tone | Means | Not for |
|---|---|---|
| Red | broken, or a destructive action | emphasis, a large number |
| Amber | needs a look soon: degraded, stalled, expiring | work that is running, an available update |
| Blue, or the product's info tone | in progress | links next to it that look the same |
| Green | checked and good | the primary button, "no data", "not checked" |
| Neutral | off, stopped on purpose, unknown, not applicable | a failure somebody has to see |

- A status claims only what was measured. "Healthy" needs a recent check: with an old one write "Last seen 40 minutes ago". When a check is removed from the service, its last result must leave the screen too.
- Red on a page header or a menu badge needs something a person can open and fix. A newer version is an offer: one neutral line in the section about versions, without a banner.
- When two states are true, show the one that needs action first. Never stack three chips on a name.
- The same status word on the list, the detail page, the filter and the export.

## Dashboards and charts

- Each tile answers a question somebody asks when they arrive, and leads to the list behind it with the same filter and the same count.
- Nothing wrong is one calm line, not twelve green tiles.
- A figure has a label, a unit and a period. A change says against what: "12% more than last week". Good and bad colours follow the meaning: more errors is not green.
- The question picks the chart: how it changed is a line, which is bigger is bars, how a whole is divided is a single stacked bar, how close to the limit is a meter with the limit drawn on it. No sparkline that only fills a tile.
- One series is neutral or in the accent. Several take a fixed order of series colours that are not the status colours, and the same thing keeps its colour on every chart.
- A gap in the data is a gap in the line, never zero and never bridged.
- Name the end of an axis that does not start at zero. Show the exact value and time on hover, and offer the table for those who need numbers.

## Numbers, dates and units

- Format through the platform (`Intl` or the product's one helper), with the reader's language and time zone. No hand-built separators, plurals or dates.
- Lists show relative time ("5 minutes ago") with the full time on hover and focus, and an absolute date after about a week. Logs, audit and incidents show absolute time with seconds and the zone, since people compare those.
- Relative time counts on while the page is open. A future time reads "in 3 days". A zero timestamp is a missing value, not 1970.
- Store and compare in UTC, and group by the reader's day. A range picker says which zone it means.
- Bytes have one base for the whole product: 1024 is GiB, 1000 is GB. Never write one and compute the other.
- Keep one unit inside a column. Round for reading and give the exact value on hover. 99.96% must not become 100%, and one used item of many is not 0%.
- 0, "none", "not measured" and "could not read" are four different things to show.
- A price, a quota and a limit carry their unit and period: "20 of 25 services", "12 per month".

## Words

- **Sentence case**, without exceptions for buttons, column heads or status words. Names and acronyms keep their capitals. The case is in the text, not in CSS, because `text-transform` breaks names and translations.
- **One name per thing** on every screen, in the documentation, in errors and in the API names people see. Keep a short glossary with the retired words, and let a test look for them.
- **No raw machine words**: `snake_case`, enum values, internal component names, ids in a title, `undefined`. Turning `node_not_ready` into "Node Not Ready" by code is still a raw word. Write the text.
- A button is a verb and its object: "Create service", "Save changes". It says the same before, during ("Creating service") and in the result ("Service created").
- A label stays without a full stop or a colon. Sentences keep their stop. No exclamation marks, no emoji as a sign.
- A hint is one sentence and adds something the label does not say: the consequence, the format, where the value is used. When it repeats the label, remove it.
- Nothing essential lives only in a tooltip. If a control points to a text as its description, do not hide that text behind an icon.
- An empty page says what will be here, why it is useful, and how to start.
- A link says where it leads. "Click here" and "Learn more" are the same everywhere on a page.
- Write for the person who runs the product, not for its builders: "The server did not answer for 30 seconds" rather than "Upstream timeout".

## Permissions

- A page a person may never use is not in the menu, and its direct link says who can give access. An action on a page they can see stays visible, disabled, and names the role it needs.
- While permissions load, a guarded action is disabled, not shown enabled for a moment and then taken away.
- Guard every control by itself. A wrapper that disables "its child" does nothing for two buttons inside a `span`.
- Ask for the permission the API checks for that very call. "Can write" is not the same as "can read the credentials".
- The server decides, the screen only explains. A refusal still has its own message, because a role can change while the page is open. Refresh the cached person when a session is restored, or a new role shows only after signing in again.
- Read only is a complete state: the values as text, not as grey fields, and one line that says why.

## Navigation and deep links

- The menu leads to collections, tabs lead to facets of one object. Each menu label is unique, and one thing has one page.
- Everything a colleague may point at has a URL: the object, the tab, the filter, the open operation. Open it in a fresh tab, signed out: after the sign-in it must land there and not on the home page.
- Back undoes the last step in the person's mind. A filter keystroke replaces the history entry, a tab or a page adds one.
- A link to something deleted says what it was and leads to the list.
- After a create go to the new object, after a delete to the list with its filters kept.
- A count or a warning leads to exactly what it counts. "3 failed" opens the three.
- The page title in the browser tab starts with the object: people have eight tabs open.

## Live refresh

- One change touches many caches: the list, the detail, the counts, the menu badge, the pickers, the search. Write down which reads a mutation makes old and refresh them together.
- A refresh keeps the scroll position, the selection, the open menu, the focus and the order under the pointer. New rows that would push the list down wait behind "4 new".
- It never writes into a form somebody is editing.
- Loading shows a skeleton with the outline of what will come, only when there is nothing to show yet, and only after about 200 ms. A background refresh is a small sign on the refresh button.
- When the refresh fails or the live connection drops, keep the data, say so and since when, and go on trying more slowly.
- Stop polling in a hidden tab and read again when it comes back.
- An optimistic change is for small things that can be undone. On failure it goes back visibly, with the reason. Never for a delete, money or access.
- A poll that arrives after a change can carry the old value and make a switch jump back. Ignore answers that were asked for before the change.

## Translations

- Whole sentences with named placeholders, never pieces glued together: word order and gender differ. Plurals come from the library's plural forms, since some languages have four.
- Every word a person reads goes through the catalog, also accessible names, titles in the browser tab, notices and errors made in code.
- Leave room for a third more length, and look at the longest language in buttons, tabs and column heads. No fixed width on something that holds text.
- When an English text changes its meaning, the old translation is wrong and not merely old: remove it, so it falls back until it is translated again. A dropped key goes from every language file.
- Never put a stored value, an enum or an API field through the catalog on its way back to the server.
- Use `margin-inline`, `padding-inline` and `text-align: start`, so that a right to left language costs little later. Data keeps its own direction with `dir="auto"`.

## Assistants

For a chat, a prompt box, a button that generates.

- The empty box teaches: three or four real requests as chips, in the words of a user, each one ready to send. One of them shows something people do not expect to be possible.
- Say what it can see ("Reads the orders of this shop") and let the person remove it. What is selected on the page appears as a chip in the box.
- Work shows in steps with names ("Reading 3 invoices"), not only as a pulse. The words stream in, the page does not jump, and scrolling up stops the automatic scroll.
- Stop is where Send was. What came before the stop stays, and can be continued.
- A change to real data is a proposal first: what changes, from what to what, with Apply and Discard. After Apply there is Undo, or the sentence that there is none.
- A generated thing is marked as generated until a person accepted it, and can be edited like any other.
- "I could not find that" is an answer. A refusal, a limit and a fault of the service are three different sentences.
- When use costs money or credits, the price stands beside the button before the click.
