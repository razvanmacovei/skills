<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.png">
    <img alt="skills: for coding agents, from an idea to the proof that it works. The road: judge, build, review, pull request, prove, close." src="assets/banner-light.png" width="100%">
  </picture>
</p>

# Skills for changes you can prove

Coding agents are quick to say "done". These are the skills I use so that the word means something: the change was judged first, somebody else read it, and it was seen working where it runs. The rest covers what I build most: product screens, public pages, services and the platform below them.

They are short, plain Markdown. Each one works alone, and several bring working files to copy from. Take one, change it, make it yours.

## The road, step by step

The six steps of the picture. A small fix passes through them in minutes, a risky change stops at each one. You need not know them by heart: say what you want, "the export button does nothing" or "add a dark theme", and the skill [`work`](skills/work/SKILL.md) takes the agent along.

### 1. Judge

**Is it still a problem, and what is really wrong?** The agent reads the current code and checks that the problem still exists, that nobody has solved it already, where the cause is and where else the same mistake sits. A cause that hides is hunted with a method, not with guesses. Is it only an idea so far, the agent makes it a clear request first: for whom, what stays out, how you will see that it works.

*You:* answer the questions only you can decide. Each comes with a recommendation.

### 2. Build

**One change, in a place of its own.** The agent works on a new branch in a separate folder, so your files stay as they are. For a defect it first writes a test that fails, then makes the smallest change that repairs the cause.

*You:* nothing.

### 3. Review

**Somebody else looks for what is missing.** The agent reads its own change from top to bottom. When it is large or risky, a second agent that has not seen the conversation reads it too: which case was forgotten, what does it break, does it do everything you asked for?

*You:* nothing, unless a finding needs your decision.

### 4. Pull request

**The change is ready to be accepted.** A pull request is the proposal to take a change into the main version, and merging accepts it. The text says what changes, for whom, how it was checked and what was not. When an automatic check is red, the agent finds out why. It does not skip the test.

*You:* merge it, or say once who may.

### 5. Release and prove

**Merged is not live, and live is not working.** Once the new version is put where people use it, the agent asks the running service which version it has, then tries everything you asked for, the way a user would. The skill [`proof`](skills/proof/SKILL.md) holds the method. About ten minutes later it looks again, and when something is wrong it goes back or repairs it, as agreed with you before. In production it only looks, unless you say yes to a command.

*You:* say where it runs, and read the result: pass, fail, blocked (it could not be reached) or not testable (no try can show it), each with what was seen.

### 6. Close

**Only what was seen counts as done.** The agent writes down what was tried, where and on which version, and what stayed unchecked. Then it clears its folder away. A mistake made twice becomes a test or a rule.

*You:* say that it is finished.

## Install

**One skill, for any agent:**

```bash
npx skills add razvanmacovei/skills --skill proof
```

Leave out `--skill proof` to choose from a list. Add `-g` for all your projects.

**Everything, as a Claude Code plugin:**

```bash
claude plugin marketplace add razvanmacovei/skills
claude plugin install overwatch@razvanmacovei
```

Then type `/overwatch:setup` in a new session. You get all the skills, and [overwatch](#overwatch-the-whole-way-of-working) on top.

Pick one of the two. With both, every skill is there twice.

Then say what you want in your own words: "is it live?", "make a landing page for this app". The skill that fits loads by itself.

## What they are for

### "It says done, but it is not live"

Green tests show that the code does what its author thought of. They do not say which commit is running, or whether the thing works for a user.

[`work`](skills/work/SKILL.md) is the road above. [`proof`](skills/proof/SKILL.md) is the step most people skip: it doubts every pass before it believes one.

| It looks like a pass | What it may be |
| --- | --- |
| exit code 0 | the code of the last command in a pipe |
| the job is green | it was skipped, or it tests something else |
| it works on the page | the cache, an old tab, your own rights as an administrator |

### "The page looks like everybody else's"

Ask for a landing page and you get the usual one: a gradient, three equal cards, a headline any competitor could use.

[`copy`](skills/copy/SKILL.md) settles what the page promises before anybody draws it. [`landing`](skills/landing/SKILL.md) gives it a direction and an order. [`motion`](skills/motion/SKILL.md) decides what moves and why, with 25 working pieces to copy.

And when the product deserves a film, [`app-video`](skills/app-video/SKILL.md) makes one from code.

### "The screen breaks as soon as the data is missing"

A failed request that looks like an empty list. A form that forgets what you typed. A total that is right on one page and old on the next.

[`ux`](skills/ux/SKILL.md) goes through the states, forms, tables and errors of a screen. [`ui`](skills/ui/SKILL.md) makes it look right on [shadcn/ui](https://ui.shadcn.com), with a theme for both light and dark.

### "It passed the tests and broke in production"

Two requests at once, an old client, a second replica, a migration that locks the table.

[`backend`](skills/backend/SKILL.md) and [`platform`](skills/platform/SKILL.md) hold the rules that no linter finds. Each has a file of traps, sorted by symptom, for the moment when nothing makes sense.

## All skills

All of them load by themselves when they fit, except `dream`, which you type.

**Ship and prove**

- **[work](skills/work/SKILL.md)**: the road of a change: judge, build, review, pull request, prove, close.
- **[proof](skills/proof/SKILL.md)**: is it live, and does it work, on a server or on a phone? A check that would look different if it did not.

**Screens and pages**

- **[ui](skills/ui/SKILL.md)**: how a product looks: components, theme, spacing, type.
- **[ux](skills/ux/SKILL.md)**: how a product behaves: states, forms, tables, errors, words.
- **[landing](skills/landing/SKILL.md)**: public pages: direction, layout, figures that play, proof.
- **[copy](skills/copy/SKILL.md)**: the words: the promise, headlines, claims, prices, doubts.
- **[motion](skills/motion/SKILL.md)**: what moves, how and how long. Download [scenes.html](skills/motion/scenes.html) or [page.html](skills/motion/page.html) and open it to see the pieces.
- **[app-video](skills/app-video/SKILL.md)**: a film of your app, 16:9, up to 4K, cut to music. Needs Node, Python, ffmpeg and Chrome, and an ElevenLabs key if you want a voice. Tried on macOS only.

**Services and delivery**

- **[backend](skills/backend/SKILL.md)**: services, jobs, contracts, databases, migrations.
- **[platform](skills/platform/SKILL.md)**: delivery, CI, Kubernetes, environments, production.

**Claude Code itself** (no use in other agents)

- **[tune](skills/tune/SKILL.md)**: finds what only costs context, and turns it off after your yes.
- **[dream](skills/dream/SKILL.md)**: type `/dream`, or `/overwatch:dream` with the plugin. It tidies the memory notes of a project, as a proposal.

## overwatch: the whole way of working

The skills say how. The plugin does it with several agents at once:

```
look ──► ship ──► green ──► merge, deploy ──► prove
          └ a fresh review inside
```

- **Five workflows** judge requests, build up to twelve changes, review them, bring red checks back to green, and prove the result. You say "build these three" or "can this merge?", and the session picks one.
- **Two reviewers** that change nothing: one reads the code, one walks the screens in a browser.
- **Hooks** bring the rules to every session and refuse a few commands that cannot be undone.
- **A pool**, if you want it: a manager that keeps background sessions busy with your list, and a local console where you answer their questions.

The plugin needs macOS or Linux with `python3`. The pool needs a Mac. On Windows use WSL, or take the skills with `npx`.

How the parts fit, and how to remove them again: [plugins/overwatch](plugins/overwatch/README.md).

## Update

- **Plugin, by itself**: type `/plugin` in Claude Code, open **Marketplaces**, choose `razvanmacovei` and turn on auto-update. It is off until you do.
- **Plugin, by hand**: `claude plugin update overwatch@razvanmacovei`
- **Copied skills**: `npx skills update`. They never update by themselves.

Every version since 1.2.5 is a [release](https://github.com/razvanmacovei/skills/releases) that says what changed. To hear of new ones, choose **Watch**, **Custom**, **Releases** on GitHub. The whole list is in [CHANGELOG.md](CHANGELOG.md).

## Thanks

These skills stand on the work of other people, Matt Pocock, Emil Kowalski and shadcn among them. [CREDITS.md](CREDITS.md) says what comes from whom, and which of their skills are worth having beside these.

To change something here, start with [AGENTS.md](AGENTS.md). MIT, see [LICENSE](LICENSE). The fonts and sounds in `app-video` keep their own licences.
