# For agents

This repository is a Claude Code marketplace with one plugin, and a set of skills that also work alone.

```
assets/                       the pictures of the README
skills/<name>/                each skill, once: SKILL.md and its files
plugins/overwatch/            the plugin: rules, hooks, workflows, agents, pool, console, templates
plugins/overwatch/skills/     links to ../../../skills/<name>; manage and setup are real folders, they exist only here
.claude-plugin/marketplace.json
check.py                      the checks of this repository
CHANGELOG.md                  what changed for the people who use this
.github/workflows/tests.yml   all tests, on every push to main and every pull request; then the release
```

## Somebody asks you to install this

- Everything: `claude plugin marketplace add razvanmacovei/skills`, then `claude plugin install overwatch@razvanmacovei`. In a new session `/overwatch:setup` does the rest: follow it, it says what to ask and what only the owner may do. From a clone the first command takes the path of the folder.
- One skill: `npx skills add razvanmacovei/skills --skill <name>`, or copy `skills/<name>` to `~/.claude/skills/`.
- The whole setup explained, part by part: [plugins/overwatch/README.md](plugins/overwatch/README.md).

## Rules for a change

- **One place per rule.** Before you add one, search all skills for it. Correct the old sentence instead of adding a second.
- **Short.** A SKILL.md has what is needed every time, on about two pages. The rest goes into a file beside it, with a line that says when to open it. Take something out when you put something in.
- A rule says what to do and why, in plain words. No capitals for emphasis, no "you must", no history of how the rule came to be.
- **The description decides whether a skill is loaded**: it begins with "Use", then the words people really type, then what the skill does. Claude Code cuts the list after about 75 characters when many skills are installed, so the strongest words come first. At most 250 characters.
- `## Short list` in `ui`, `ux`, `landing`, `backend` and `platform` is read by the hook and shown at the first edit of a matching file. Keep the heading, and five to ten lines.
- Skills call each other by name, "the `motion` skill", never by path and never with the prefix of the plugin: they have to work alone.
- Examples are invented: a parcel service, a workshop, a shop. No real company, person, customer or host. Nothing copied from others: link to them in [CREDITS.md](CREDITS.md).
- **Generic.** A skill knows nothing of a tracker, its tickets or the process of one team. Work is a request, a change or a task. Only the pool can be connected to a tracker, and that is a setting.
- `skills/ui/theme.css` is tried in a fresh shadcn/ui project after a change: both themes, a touch screen, contrast measured.
- Working files (`scenes.html`, `page.html`) stay one file each, without a framework and without a request to the network. After a change open them: both themes, 390 px, reduced motion, scripts off, console clean.
- A new skill: a folder in `skills/`, a link in `plugins/overwatch/skills/`, a row in the README.
- Raise `version` in `plugins/overwatch/.claude-plugin/plugin.json`, or nobody gets the update. Say in `CHANGELOG.md` what changes for the people who use it, under the same number: `check.py` compares the two, and after green tests on main GitHub makes the release from them.

## Tests

```
python3 check.py                                                    links, names, sizes, private things: a second
cd plugins/overwatch
python3 -m unittest discover -s tests -p 'test_*.py'                the hooks, dream.sh and ow link
node --test tests/workflows.test.mjs                                the workflows, the examples in work/workflows.md too
bash skills/manage/bin/run-tests.sh                                 the pool, about three minutes
(cd console && python3 -W ignore -m unittest discover -s tests)     the console, about a minute
```

Run the ones whose files you touched, and `check.py` always. GitHub runs all of them: the pool on a Mac, the rest on Linux.
